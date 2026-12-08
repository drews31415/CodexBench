"""Probe the DEV-06 shell sandbox without dispatching a model turn."""

import argparse
from dataclasses import replace
from datetime import datetime, timezone
import os
from pathlib import Path
import socket
import sys
from tempfile import mkdtemp
from time import monotonic
from uuid import uuid4

from aah.domain import (Condition, FixedRequirements, RepositoryRef, RunRequest, SessionMode, canonical_json_bytes,
                        load_record, resolve_condition, sha256_bytes)
from aah.domain.checkpoint import CheckpointRecord
from aah.reporting.store import RunStore
from aah.runtime.probe import _find_codex
from aah.runtime.windows_job import run_windows_job
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run_prepared_experiment
from aah.workspace import WorkspaceManager, export_revision
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import read_tree
from benchmarks.smoke import docker_worker, live_dev01, s1

from .dev06_checks import TASK, load_public_source, public_runner


FILES = ("temperature.py", "unit_factors.py", "tests/test_unit_names.py")
PASS = "DEV06_PUBLIC_FILES_OK"
PROBE = live_dev01.PROBE_SOURCE + r'''
for name in ("temperature.py", "unit_factors.py", "tests/test_unit_names.py"):
    with Path(name).open("rb") as source:
        if not source.read(1):
            raise SystemExit("DEV06_PUBLIC_FILE_EMPTY")
for name in ("temperature.py", "unit_factors.py"):
    with Path(name).open("r+b"):
        pass
print("DEV06_PUBLIC_FILES_OK", flush=True)
'''


def _checkpoint_dry_run(request, manager, handle, store, proposed, identity, *, source_v2):
    runtime = s1.SyntheticAdapter(store.root.parent)
    config = replace(s1.CONFIG, session_mode=SessionMode.NEW_SESSION)
    limits = Limits(**{key: proposed[key] for key in (
        "wall_ms", "max_turns", "max_recoveries", "max_transitions", "cleanup_reserve_ms")})
    check = public_runner(identity=identity, source_v2=source_v2, draft_sha256=request.config_hash)
    result = run_prepared_experiment(request, runtime=runtime, config=config, manager=manager, handle=handle,
                                     store=store, limits=limits, check=check,
                                     supplement_cap=proposed["supplement_cap"], baseline_checks=True,
                                     capture_checkpoint=True)
    if (result.artifact_status != "complete" or result.public_check_status != "FAIL"
            or result.recoveries_reserved or [turn.kind for turn in runtime.requests] != ["INITIAL"]):
        raise ValueError(f"Prepared B source did not stop at its checkpoint: {result.stop_reason} {result.warnings}")
    path = store.root / "checkpoint.json"
    raw = path.read_bytes()
    checkpoint = load_record(CheckpointRecord, raw)
    if checkpoint.trigger_ids[0] != "T1" or checkpoint.source_run_id != request.run_id:
        raise ValueError("Prepared B source captured an unexpected checkpoint")
    return {"kind": "SYNTHETIC_PREPARED_CHECKPOINT", "checkpoint_id": checkpoint.checkpoint_id,
            "checkpoint_sha256": sha256_bytes(raw), "snapshot_id": checkpoint.snapshot.snapshot_id,
            "trigger": checkpoint.trigger_ids[0], "turns_used": result.turns_used,
            "recoveries_reserved": result.recoveries_reserved}


def _run(output, *, checkpoint_dry_run=False, source_v2=False, prepared_source=None,
         mxc_arguments=None, extra_protected_paths=()):
    if prepared_source is not None and (checkpoint_dry_run or not source_v2):
        raise ValueError("The prepared live callback is scoped to the v2 source")
    if os.name != "nt":
        raise ValueError("DEV-06 preflight requires Windows MXC")
    exe = _find_codex()
    if exe is None:
        raise ValueError("Codex CLI unavailable")
    names = ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE",
             "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
             "SYSTEMDRIVE", "OS", "PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432", "NUMBER_OF_PROCESSORS",
             "CODEX_HOME", "LANG")
    env = {name: os.environ[name] for name in names if name in os.environ}
    credentials = Path(env.get("CODEX_HOME", Path.home() / ".codex")).resolve()
    if credentials == Path(credentials.anchor) or not credentials.is_dir():
        raise ValueError("Expected the local Codex configuration directory")
    python = Path(sys.executable).resolve()
    public = load_public_source(source_v2=source_v2)
    task = public.task
    source = TASK / "base"
    base = public.revision
    public_files, _ = read_tree(source)
    if set(public_files) != set(FILES):
        raise ValueError("DEV-06 public files differ from the draft")
    text = task["mandatory_text"]
    fixed = FixedRequirements(task["task"], text, sha256_bytes(text.encode()), "public-copy-only",
                             ("DEV-06-P-FUNC", "DEV-06-P-REG"))
    request = RunRequest(str(uuid4()), "DEV-06", public.experiment_id, RepositoryRef("DEV-06", source, base),
                         fixed, resolve_condition(Condition.B), public.draft_sha256, "research")
    work = Path(mkdtemp(prefix="aah-dev06-native-preflight-"))
    target = output / request.run_id
    store = RunStore(target, request.run_id) if checkpoint_dry_run or prepared_source is not None else None
    quiet = True
    manager = WorkspaceManager(source, work / "copies", target / "artifacts", quiescence_check=lambda _: quiet)
    handle = manager.prepare(request)
    report = {"schema_version": "1.0", "kind": "DEV06_NATIVE_PREFLIGHT" if prepared_source is None else "DEV06_LIVE_SOURCE",
              "model_calls": 0,
              "launch_attempts": 0, "task_id": request.task_id, "draft_sha256": request.config_hash,
              "public_task_sha256": public.task_sha256,
              "workspace_snapshot_id": manager.snapshot(handle).snapshot_id,
              "created_at": datetime.now(timezone.utc).isoformat(), "status": "BLOCKED"}

    def job(args, seconds=12, *, stdin_data=None):
        nonlocal quiet
        quiet = False
        deadline = monotonic() + seconds
        result = run_windows_job((str(exe), *args), cwd=handle.root, env=env, deadline=deadline,
                                 cleanup_deadline=deadline + live_dev01.CLEANUP_SECONDS, output_limit=1024 * 1024,
                                 stdin_data=stdin_data)
        quiet = result.remaining_process_count == 0
        return result

    canary = b"synthetic preflight canary"
    outside = work / "outside-copy.txt"
    outside.write_bytes(canary)
    canary_ref = "preflight-protected.txt"
    store_bytes(target, canary_ref, canary)
    route = handle.root / "aah-dev06-mxc-probe.py"
    try:
        version = job(("--version",))
        if not quiet or version.status != "EXITED" or version.exit_code != 0 or version.stdout.strip() != b"codex-cli 0.166.0":
            raise ValueError("Expected Codex CLI 0.166.0 and confirmed process cleanup")
        report["codex_version"] = "0.166.0"
        config, sandbox = (mxc_arguments(handle.root, credentials, python) if mxc_arguments is not None else
                           (live_dev01._configuration(handle.root, credentials, python),
                            live_dev01._sandbox_command(handle.root, credentials, python)))
        route.write_text(PROBE, encoding="ascii")
        try:
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(1)
                probe = job((*sandbox,
                             str(python), "-I", "-S", "-B", str(route), str(listener.getsockname()[1]),
                             str(outside), str(target / canary_ref), *(str(source / name) for name in FILES),
                             *map(str, extra_protected_paths)))
        finally:
            if quiet:
                route.unlink(missing_ok=True)
        report["sandbox"] = live_dev01._preflight_result(probe)
        report["public_files_accessible"] = PASS.encode() in probe.stdout.splitlines()
        if not quiet or not report["sandbox"]["passed"] or not report["public_files_accessible"]:
            raise ValueError("DEV-06 MXC file or process probe failed")
        login = job(("login", "status"))
        if not quiet or login.status != "EXITED" or login.exit_code != 0 or b"logged in using chatgpt" not in (login.stdout + login.stderr).lower():
            raise ValueError("ChatGPT login or process cleanup could not be verified")
        if (outside.read_bytes() != canary or (target / canary_ref).read_bytes() != canary
                or read_tree(handle.root)[0] != public_files or export_revision(source) != base):
            raise ValueError("DEV-06 preflight changed protected or public files")
        report.update(status="PREFLIGHT_PASS", auth="chatgpt", docker=docker_worker.identity())
        if checkpoint_dry_run:
            report["checkpoint_dry_run"] = _checkpoint_dry_run(request, manager, handle, store, public.limits,
                                                                   report["docker"], source_v2=source_v2)
        elif prepared_source is not None:
            def dispatch(message, seconds, *, persist, session_id):
                if session_id is not None or not quiet or seconds <= 0 or report["launch_attempts"]:
                    raise ValueError("DEV-06 source allows one fresh model dispatch")
                report["launch_attempts"] += 1
                report["model_calls"] = None
                return job(live_dev01._turn_command(config, persist=persist),
                           min(seconds, public.limits["native_turn_ms"] / 1000), stdin_data=message)

            def unchanged():
                return (quiet and export_revision(source) == base and outside.read_bytes() == canary
                        and (target / canary_ref).read_bytes() == canary)

            result = prepared_source(request, manager, handle, store, public, report["docker"], dispatch, unchanged)
            report.update(status="SOURCE_REPORT_RECORDED", stop_reason=result.stop_reason.value,
                          public_check_status=result.public_check_status.value, artifact_status=result.artifact_status,
                          turns_used=result.turns_used, checkpoint_captured=(target / "checkpoint.json").is_file())
            if not unchanged():
                raise ValueError("DEV-06 source isolation was not confirmed after dispatch")
    except (OSError, ValueError) as error:
        report.update(status="BLOCKED", reason=str(error))
    finally:
        report["workspace_cleanup_confirmed"] = False
        if quiet:
            report["workspace_cleanup_confirmed"] = manager.cleanup(handle).confirmed
            outside.unlink(missing_ok=True)
            (work / "copies").rmdir()
            work.rmdir()
        if not report["workspace_cleanup_confirmed"]:
            report["status"] = "BLOCKED"
        report_name = ("operator.json" if prepared_source is not None else
                       "preflight.json" if checkpoint_dry_run else "report.json")
        store_bytes(target, report_name, canonical_json_bytes(report))
    return report, target / report_name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--checkpoint-dry-run", action="store_true",
                        help="exercise the prepared B source with a synthetic turn after preflight")
    parser.add_argument("--source-v2", action="store_true", help="use the revised DEV-06 public task draft")
    args = parser.parse_args()
    report, path = _run(args.output_dir.absolute(), checkpoint_dry_run=args.checkpoint_dry_run,
                        source_v2=args.source_v2)
    print(report["status"], path)
    return 0 if report["status"] == "PREFLIGHT_PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
