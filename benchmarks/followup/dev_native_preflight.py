"""Verify native MXC and the prepared DEV-07/08 checkpoint path without model dispatch."""

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import socket
import sys
from tempfile import mkdtemp
from time import monotonic

from aah.domain import ContractError, canonical_json_bytes, load_record, sha256_bytes
from aah.domain.checkpoint import CheckpointRecord
from aah.reporting.store import RunStore
from aah.runtime.windows_job import run_windows_job
from aah.workflow.orchestrator import run_prepared_experiment
from aah.workspace import WorkspaceManager, export_revision
from aah.workspace.patch import store_bytes
from benchmarks.smoke import docker_worker, live_dev01

from . import dev_candidates_preflight as fixture
from .dev06_second_source import boundary_canaries, mxc_arguments
from .dev_snapshot_checks import public_runner


DRAFT = fixture.ROOT / "configs/followup/dev07-dev08-snapshot-review-draft.json"
CODEX_VERSION = b"codex-cli 0.166.0"
ENV_NAMES = (
    "SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE",
    "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
    "SYSTEMDRIVE", "OS", "PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432", "NUMBER_OF_PROCESSORS",
    "CODEX_HOME", "LANG",
)
COPY_CHECK_STEP = "DEV_SOURCE_FILES_ACCESSIBLE"


def probe_script(files):
    return live_dev01.PROBE_SOURCE + f"""
for name in {tuple(sorted(files))!r}:
    with Path(name).open("rb") as public_file:
        if not public_file.read(1):
            raise SystemExit("PUBLIC_FILE_EMPTY")
    if not name.startswith("tests/"):
        with Path(name).open("r+b"):
            pass
print("{COPY_CHECK_STEP}", flush=True)
"""


def stamps(paths):
    stats = [p.stat() for p in paths]
    return [(record.st_size, record.st_mtime_ns) for record in stats]


def run_task(task, output, exe, identity):
    env = {name: os.environ[name] for name in ENV_NAMES if name in os.environ}
    python = Path(sys.executable).resolve()
    credentials = Path(env.get("CODEX_HOME", Path.home() / ".codex")).resolve()
    if credentials == Path(credentials.anchor) or not credentials.is_dir():
        raise ContractError("Expected a bounded Codex session directory")
    request, _, files, mutations, _, _ = fixture.bind(task, identity)
    check, evidence = public_runner(task, identity=identity)
    draft_bytes = DRAFT.read_bytes()
    draft = json.loads(draft_bytes)
    if (draft["launchable"] is not False or draft["environment_hash"] != evidence["environment_hash"]
            or any(draft["check_definition_hashes"][key] != digest
                   for key, digest in evidence["check_definition_hashes"].items())):
        raise ContractError("The public runner differs from the model-free review draft")
    request = replace(request, experiment_id=request.experiment_id + "-native-preflight",
                      config_hash=sha256_bytes(draft_bytes))
    source = request.repository.source_path
    protected = boundary_canaries()
    if not all(path.is_file() for path in protected):
        raise ContractError("Existing protected-area probe files are unavailable")
    before = stamps(protected)

    store = RunStore(output / request.run_id, request.run_id)
    work = Path(mkdtemp(prefix="aah-dev-native-preflight-")).resolve()
    outside = work / "host-canary.txt"
    outside.write_bytes(b"public host canary")
    store_bytes(store.root, "operator-canary.txt", b"public artifact canary")
    operator_canary = store.root / "operator-canary.txt"
    quiet = True
    manager = WorkspaceManager(source, work / "copies", store.root / "artifacts", quiescence_check=lambda _: quiet)
    handle = manager.prepare(request)
    clean = manager.snapshot(handle).snapshot_id
    script = handle.root / "aah-public-native-probe.py"
    stage = "CLI_VERSION"
    report = {"schema_version": "1.0", "kind": "DEV_PUBLIC_NATIVE_PREFLIGHT", "launchable": False,
              "model_calls": 0, "live_launch_attempts": 0, "task_id": task, "run_id": request.run_id,
              "draft_sha256": request.config_hash, "runner_environment_hash": evidence["environment_hash"],
              "clean_snapshot_id": clean, "status": "BLOCKED"}

    def job(args, seconds=12):
        nonlocal quiet
        quiet = False
        deadline = monotonic() + seconds
        outcome = run_windows_job((str(exe), *args), cwd=handle.root, env=env, deadline=deadline,
                                  cleanup_deadline=deadline + live_dev01.CLEANUP_SECONDS, output_limit=32768)
        quiet = outcome.remaining_process_count == 0
        return outcome

    try:
        version = job(("--version",))
        if not quiet or (version.status, version.exit_code, version.stdout.strip()) != ("EXITED", 0, CODEX_VERSION):
            raise ContractError("Native runtime version or process cleanup differs from the reviewed profile")
        report["codex_version"] = CODEX_VERSION.decode("ascii")
        stage = "MXC_BOUNDARY"
        config, sandbox = mxc_arguments(handle.root, credentials, python)
        report["permissions_config_sha256"] = sha256_bytes(canonical_json_bytes(config))
        script.write_text(probe_script(files), encoding="ascii")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            denied_files = (outside, operator_canary, *protected, *(source / name for name in sorted(files)))
            probe = job((*sandbox, str(python), "-I", "-S", "-B", str(script),
                         str(listener.getsockname()[1]), *map(str, denied_files)))
        sandbox_summary = live_dev01._preflight_result(probe)
        report.update(mxc=sandbox_summary, protected_targets_tested=len(denied_files),
                      public_copy_files_accessible=COPY_CHECK_STEP.encode() in probe.stdout.splitlines())
        if not quiet or not sandbox_summary["passed"] or not report["public_copy_files_accessible"]:
            raise ContractError("The native file and loopback boundary was not confirmed")
        script.unlink()
        stage = "LOCAL_LOGIN_STATUS"
        login = job(("login", "status"))
        if (not quiet or (login.status, login.exit_code) != ("EXITED", 0)
                or b"logged in using chatgpt" not in (login.stdout + login.stderr).lower()):
            raise ContractError("The local ChatGPT login could not be confirmed")
        report["local_chatgpt_login_confirmed"] = True
        stage = "WORKSPACE_INTEGRITY"
        report["original_and_protected_paths_unchanged"] = (
            manager.snapshot(handle).snapshot_id == clean
            and export_revision(source) == request.repository.initial_commit
            and stamps(protected) == before and outside.read_bytes() == b"public host canary"
            and operator_canary.read_bytes() == b"public artifact canary"
        )
        if not report["original_and_protected_paths_unchanged"]:
            raise ContractError("Native probe changed public or protected inputs")
        stage = "PREPARED_SOURCE_REPLAY"
        expected, variant = ("T3", "partial") if task == "DEV-07" else ("T1", "baseline")
        runtime = fixture.FixtureAdapter(output, mutations[variant])
        replay = run_prepared_experiment(request, runtime=runtime, config=fixture.CONFIG, manager=manager,
                                         handle=handle, store=store, limits=fixture.LIMITS, check=check,
                                         supplement_cap=2048, baseline_checks=True, capture_checkpoint=True)
        if (replay.artifact_status != "complete" or replay.public_check_status != "FAIL"
                or replay.recoveries_reserved or [turn.kind for turn in runtime.requests] != ["INITIAL"]):
            raise ContractError("Prepared source failed to stop at the expected synthetic checkpoint")
        checkpoint_bytes = (store.root / "checkpoint.json").read_bytes()
        checkpoint = load_record(CheckpointRecord, checkpoint_bytes)
        if checkpoint.trigger_ids[0] != expected or checkpoint.source_run_id != request.run_id:
            raise ContractError("Unexpected prepared source checkpoint")
        report["synthetic_prepared_source"] = {
            "trigger": expected, "turns": replay.turns_used, "source_status": replay.stop_reason,
            "checkpoint_sha256": sha256_bytes(checkpoint_bytes),
            "workflow_report_sha256": sha256_bytes((store.root / "report.json").read_bytes()),
        }
        report["status"] = "PREFLIGHT_PASS"
    except (ValueError, OSError) as error:
        report.update(failure_stage=stage, failure_type=type(error).__name__)
    finally:
        report["native_process_cleanup_confirmed"] = quiet
        report["workspace_cleanup_confirmed"] = quiet and manager.cleanup(handle).confirmed
        if report["workspace_cleanup_confirmed"]:
            outside.unlink()
            (work / "copies").rmdir()
            work.rmdir()
        else:
            report["status"] = "BLOCKED"
        store_bytes(store.root, "native-preflight.json", canonical_json_bytes(report))
    return report, store.root / "native-preflight.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    exe = live_dev01._find_codex()
    if os.name != "nt" or exe is None:
        parser.exit(1, "Native Windows MXC and the Codex executable are required\n")
    identity = docker_worker.identity()
    passed = True
    for task in ("DEV-07", "DEV-08"):
        report, path = run_task(task, args.output_dir, exe, identity)
        print(task, report["status"], path, flush=True)
        passed = passed and report["status"] == "PREFLIGHT_PASS"
        if not report["native_process_cleanup_confirmed"]:
            break
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
