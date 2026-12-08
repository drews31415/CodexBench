"""Prepare and dispatch the remaining scheduled second-round Dev source slots."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import sys
from time import monotonic
from uuid import UUID

from aah.domain import Condition, ContractError, canonical_json_bytes, load_record, resolve_condition, sha256_bytes
from aah.domain.checkpoint import CheckpointRecord
from aah.reporting.store import RunStore
from aah.runtime.windows_job import run_windows_job
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run_prepared_experiment
from aah.workspace import WorkspaceManager, export_revision
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, read_regular
from benchmarks.smoke import docker_worker, live_dev01, s4

from . import dev01_live_source, dev02_live_source, dev03_live_source, remaining_dev_live_source
from .dev03_live_source import synthetic_dispatch
from .dev06_second_source import DRAFT, FIRST_ROUND, PROFILE, ROOT, boundary_canaries, mxc_arguments, pin, record


CLAIM = "second-source-claim.json"
FIRST = {"DEV-01": dev01_live_source, "DEV-02": dev02_live_source, "DEV-03": dev03_live_source}
TASKS = (*FIRST, "DEV-04", "DEV-05")


def short(task):
    return f"dev{task[-2:]}"


def output(task):
    return ROOT / "results" / f"followup-{short(task)}-source-2"


def approval_path(task):
    return ROOT / "configs/followup" / f"{short(task)}-second-source-authorization.json"


def schedule():
    draft = record(DRAFT)
    first = [slot for slot in draft["source_slots"] if slot["repetition"] == 1]
    second = [slot for slot in draft["source_slots"] if slot["repetition"] == 2]
    if ([slot["task_id"] for slot in second] != ["DEV-06", *TASKS] or len(first) != 6
            or not draft["checkpoint_contract"]["second_source_slot_only_if_no_eligible_checkpoint_on_first"]):
        raise ContractError("The pinned Dev round-two schedule changed")
    first_refs, allowed = [], set()
    for slot in first:
        task = slot["task_id"]
        path = FIRST_ROUND / f"{short(task)}-v2-b-source-outcome.json"
        observed = record(path)
        if (observed["task_id"], observed["condition"], observed["observed_source_slots"], observed["source_launch_attempts"]) != (task, "B", 1, 1):
            raise ContractError("The approved first-round source evidence is incomplete")
        if observed["eligible_checkpoints"] == 0:
            allowed.add(task)
        first_refs.append(pin(path))
    return first_refs, [slot for slot in second if slot["task_id"] in allowed]


def inputs(task):
    if task in FIRST:
        adapter = FIRST[task]
        request, limits, prior = adapter.inputs()
        public = adapter.source
    else:
        adapter = remaining_dev_live_source
        request, limits, prior = adapter.inputs(task)
        public = adapter.public
    first_refs, ordered = schedule()
    slots = [slot for slot in ordered if slot["task_id"] == task]
    if len(slots) != 1 or request.task_id != task or request.policies != resolve_condition(Condition.B):
        raise ContractError(f"{task} has no eligible second-round B source in the draft")
    slot = slots[0]
    source_approval_path = FIRST[task].APPROVAL if task in FIRST else remaining_dev_live_source.approval_path(task)
    original = record(source_approval_path)
    if ((original["slot_id"], original["status"], original["curator_manifest_sha256"], original["public_mapping"])
            != (prior["slot_id"], "AUTHORIZED", prior["curator_manifest_sha256"], prior["public_mapping"])):
        raise ContractError(f"{task} does not have a matching reviewed first-round source")
    plan = {**prior, "slot": slot, "slot_id": slot["slot_id"], "draft": pin(DRAFT), "first_round": first_refs,
            "original_public_approval": pin(source_approval_path), "runtime_profile": PROFILE,
            "launcher": pin(Path(__file__)), "source_profile": pin(Path(public.__file__)),
            "secure_boundary": pin(ROOT / "benchmarks/followup/windows_curator.py"),
            "legacy_curator_boundary": pin(ROOT / "benchmarks/followup/dev06_second_source.py")}
    return request, limits, plan, public, adapter


def authorize(task, plan):
    path = approval_path(task)
    if not path.is_file():
        raise ContractError(f"{task} needs a separate second-source model execution approval")
    approval = record(path)
    if ( (approval["schema_version"], approval["kind"], approval["status"], approval["slot_id"], approval["task_id"])
            != ("1.0", "DEV_SECOND_SOURCE_AUTHORIZATION", "AUTHORIZED", plan["slot_id"], task)
            or any(approval[key] != plan[key] for key in ("scope", "curator_manifest_sha256", "public_mapping", "runtime_profile"))
            or approval["plan_sha256"] != sha256_bytes(canonical_json_bytes(plan)) or not approval["authorization_evidence"]):
        raise ContractError(f"{task} second-source scope differs from its approved plan")
    run_id = str(UUID(approval["preflight_run_id"]))
    path = output(task) / "preflight" / run_id / "operator.json"
    result = record(path)
    if (approval["preflight"] != pin(path) or result["plan"] != plan or result["run_id"] != run_id
            or (result["status"], result["launch_attempts"], result["synthetic_dispatches"])
            != ("MODEL_FREE_VERIFIED_AWAITING_APPROVAL", 0, 1)):
        raise ContractError(f"{task} second-source preflight is missing or stale")
    for earlier in schedule()[1]:
        earlier_task = earlier["task_id"]
        if earlier_task == task:
            break
        outcome = FIRST_ROUND / f"{short(earlier_task)}-second-source-outcome.json"
        if not outcome.is_file() or (record(outcome)["slot_id"], record(outcome)["observed_source_slots"]) != (earlier["slot_id"], 1):
            raise ContractError(f"The scheduled {earlier_task} second source must be recorded first")


def native_source(store, work, request, operator, experiment):
    exe = live_dev01._find_codex()
    if exe is None or os.name != "nt":
        raise ContractError("Native Windows MXC is required")
    python = Path(sys.executable).resolve()
    credentials = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve()
    if credentials == Path(credentials.anchor) or not credentials.is_dir():
        raise ContractError("Expected the local Codex session store")
    names = ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE", "HOMEPATH",
             "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "SYSTEMDRIVE", "OS",
             "PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432", "NUMBER_OF_PROCESSORS", "CODEX_HOME", "LANG")
    env = {name: os.environ[name] for name in names if name in os.environ}
    base = request.repository.source_path
    original = export_revision(base)
    outside = work / "host-probe-canary.txt"
    outside.write_bytes(b"synthetic")
    protected = (outside, *boundary_canaries())
    identity = tuple(read_regular(path)[0] for path in protected)
    quiet = True
    manager = WorkspaceManager(base, work, store.root / "artifacts", quiescence_check=lambda _: quiet)
    handle = manager.prepare(request)

    def job(args, seconds=12, *, message=None):
        nonlocal quiet
        quiet = False
        deadline = monotonic() + seconds
        result = run_windows_job((str(exe), *args), cwd=handle.root, env=env, deadline=deadline,
                                 cleanup_deadline=deadline + live_dev01.CLEANUP_SECONDS,
                                 stdin_data=message, output_limit=1024 * 1024)
        quiet = result.remaining_process_count == 0
        return result

    def unchanged():
        return quiet and export_revision(base) == original and tuple(read_regular(path)[0] for path in protected) == identity

    try:
        version = job(("--version",))
        if (version.status, version.exit_code, version.stdout.strip(), quiet) != ("EXITED", 0, b"codex-cli 0.166.0", True):
            raise ContractError("The native Codex CLI or Windows job differs from the reviewed runtime")
        config, sandbox = mxc_arguments(handle.root, credentials, python)
        script = handle.root / "aah-source-mxc-probe.py"
        script.write_text(live_dev01.PROBE_SOURCE, encoding="ascii")
        try:
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(1)
                probe = job((*sandbox, str(python), "-I", "-S", "-B", str(script),
                             str(listener.getsockname()[1]), *map(str, protected)))
        finally:
            if quiet:
                script.unlink(missing_ok=True)
        operator["mxc_preflight"] = live_dev01._preflight_result(probe)
        if (not operator["mxc_preflight"]["passed"] or not unchanged()
                or export_revision(handle.root) != original):
            raise ContractError("The second-source MXC boundary or clean public baseline did not verify")
        login = job(("login", "status"))
        if not quiet or login.status != "EXITED" or login.exit_code != 0 or b"logged in using chatgpt" not in (login.stdout + login.stderr).lower():
            raise ContractError("The approved ChatGPT login is unavailable")
        operator.update(auth="chatgpt", codex_version="0.166.0", docker=docker_worker.identity())

        def dispatch(message, seconds, *, persist, session_id):
            if session_id is not None or not quiet or seconds <= 0 or operator["launch_attempts"]:
                raise ContractError("A second source permits one fresh native dispatch")
            operator["launch_attempts"] += 1
            return job(live_dev01._turn_command(config, persist=persist), min(seconds, live_dev01.TURN_SECONDS), message=message)

        experiment(manager, handle, dispatch, unchanged)
        if not unchanged():
            raise ContractError("Isolation or process cleanup was not confirmed after the source")
    finally:
        if quiet:
            operator["workspace_cleanup_confirmed"] = manager.cleanup(handle).confirmed
            outside.unlink(missing_ok=True)
        else:
            operator["workspace_cleanup_confirmed"] = False


def run_source(task, *, dry_run):
    request, proposed, plan, public, adapter = inputs(task)
    if not dry_run:
        authorize(task, plan)
    root = output(task)
    store = RunStore(root / ("preflight" if dry_run else "runs") / request.run_id, request.run_id)
    claim = checked_path((store.root if dry_run else root) / CLAIM, allow_missing=True)
    if claim.exists():
        raise ContractError(f"{task} second source is already reserved")
    plan_hash = sha256_bytes(canonical_json_bytes(plan))
    operator = {"schema_version": "1.0", "run_id": request.run_id, "plan": plan, "plan_sha256": plan_hash,
                "launch_attempts": 0, "synthetic_dispatches": 0, "dry_run": dry_run, "status": "BLOCKED"}
    limits = Limits(**{key: proposed[key] for key in ("wall_ms", "max_turns", "max_recoveries", "max_transitions", "cleanup_reserve_ms")})

    def prepared(manager, handle, dispatch, unchanged):
        check = public.pilot_runner(request)
        baseline = set()

        def observed_baseline(snapshot, check_id, artifact_root, **kwargs):
            observed = check(snapshot, check_id, artifact_root, **kwargs)
            if kwargs["turn_id"] is None:
                expected = "FAIL" if check_id == plan["public_mapping"]["check_id"] else "PASS"
                if (observed.status, observed.source_class) != (expected, "TRUSTED_RUNNER"):
                    raise ContractError(f"{task} baseline differs from the reviewed public task")
                baseline.add(check_id)
            return observed

        def reserve(message, seconds, *, persist, session_id):
            if session_id is not None or not persist or not unchanged() or baseline != set(request.fixed.approved_check_ids):
                raise ContractError(f"{task} requires a fresh session and the reviewed public baseline")
            with claim.open("xb") as file:
                file.write(canonical_json_bytes({"schema_version": "1.0", "slot_id": plan["slot_id"], "run_id": request.run_id,
                                                "plan_sha256": plan_hash, "message_sha256": sha256_bytes(message),
                                                "synthetic": dry_run, "reserved_at": datetime.now(timezone.utc).isoformat()}))
            if dry_run:
                operator["synthetic_dispatches"] += 1
                return synthetic_dispatch()
            return dispatch(message, seconds, persist=persist, session_id=session_id)

        config = s4.LIVE_CONFIG
        runtime = adapter.SourceRuntime(request, handle, store.root, config, reserve, live_dev01._event_summary, live_dev01.EVENT_TYPES, unchanged)
        result = run_prepared_experiment(request, runtime=runtime, config=config, manager=manager, handle=handle,
                                         store=store, limits=limits, check=observed_baseline, baseline_checks=True,
                                         supplement_cap=proposed["supplement_cap"], capture_checkpoint=True)
        operator.update(stop_reason=result.stop_reason, public_check_status=result.public_check_status,
                        artifact_status=result.artifact_status, turns_used=result.turns_used, recoveries_reserved=result.recoveries_reserved)
        path = store.root / "checkpoint.json"
        if path.is_file() and result.artifact_status == "complete":
            raw = read_regular(path)[0]
            checkpoint = load_record(CheckpointRecord, raw)
            operator.update(checkpoint_sha256=sha256_bytes(raw), trigger=checkpoint.trigger_ids[0])
            try:
                location = public.public_entry_point(store, checkpoint) if task in FIRST else public.public_entry_point(task, store, checkpoint)
            except (ValueError, SyntaxError) as error:
                operator["mapping_unavailable"] = type(error).__name__
            else:
                fields = ("check_id", "test_id", "check_definition_hash", "path", "symbol", "file_sha256")
                operator["mapping_observation"] = location
                operator["target_mapping_matches"] = all(location[key] == plan["public_mapping"][key] for key in fields)

    try:
        with s4.work_directory() as work:
            native_source(store, work, request, operator, prepared)
            if any(work.iterdir()) or not operator.get("workspace_cleanup_confirmed"):
                raise ContractError("Second-source workspace cleanup was not confirmed")
        if dry_run:
            if (operator["launch_attempts"], operator["synthetic_dispatches"], operator.get("trigger"),
                    operator.get("target_mapping_matches"), operator["artifact_status"]) != (0, 1, "T1", True, "complete"):
                raise ContractError("The second-source preflight did not reproduce its public T1 fixture")
            operator["status"] = "MODEL_FREE_VERIFIED_AWAITING_APPROVAL"
        elif operator["launch_attempts"] == 1 and operator["artifact_status"] == "complete":
            operator["target_checkpoint_eligible"] = bool(operator.get("target_mapping_matches") and operator.get("trigger") in {"T1", "T2", "T3"})
            operator["status"] = "SOURCE_RECORDED"
    finally:
        store_bytes(store.root, "operator.json", canonical_json_bytes(operator))
    return store.root / "operator.json"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=TASKS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    path = run_source(args.task, dry_run=args.dry_run)
    status = record(path)["status"]
    print(status, path)
    raise SystemExit(0 if status != "BLOCKED" else 1)
