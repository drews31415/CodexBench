"""Model-free source checks for the two remaining first-round Dev Pilot slots."""

import argparse
import ast
from dataclasses import dataclass, replace
import json
from pathlib import Path
from time import monotonic

from aah.domain import Condition, ContractError, SessionMode, canonical_json_bytes, load_record, resolve_condition, sha256_bytes
from aah.domain.checkpoint import CheckpointRecord, CommonEvidence
from aah.reporting.store import RunStore
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run_prepared_experiment
from aah.workspace import read_snapshot_file
from aah.workspace.patch import store_bytes, verified_bytes
from benchmarks.pilot import assessment, prepare, worker
from benchmarks.smoke import driver, live_dev01, s1, s4


ROOT = Path(__file__).resolve().parents[2]
DRAFT = ROOT / "configs/followup/dev-checkpoint-pilot-draft.json"


@dataclass(frozen=True)
class PublicTask:
    order: int
    bundle_sha256: str
    failure_case: str
    alternate: bytes
    partial: bytes
    extra: tuple


def conversion(*, stop_after_second_error=False):
    body = b'''def convert_rows(lines):
    values = []
    invalid_rows = []
    for index, line in enumerate(lines, start=1):
        try:
            values.append(int(line))
        except ValueError:
            invalid_rows.append(index)
'''
    if stop_after_second_error:
        body += b'            if len(invalid_rows) > 1:\n                break\n'
    return body + b'    return {"values": values, "invalid_rows": invalid_rows}\n'


TASKS = {
    "DEV-04": PublicTask(4, "ec0069025610ee59b29894f0cd920c1a8b7fc90655240af0b31769dcbcb343f0", "missing-status",
                         b'def count_by_status(records, statuses):\n    return {s: records.count(s) for s in statuses}\n',
                         b'def count_by_status(records, statuses):\n    return {s: records.count(s) for s in statuses if s in records or s == "waiting"}\n',
                         ("another-missing-status", [["red"], ["blue", "red"]], {"blue": 0, "red": 1})),
    "DEV-05": PublicTask(5, "fb09388e4082cc0c0d004963e6e10967947c76c0778dfe21b37b98c38458dff2", "valid-row-after-error",
                         conversion(), conversion(stop_after_second_error=True),
                         ("valid-row-after-second-error", [["bad", "8", "?", "-4"]],
                          {"values": [8, -4], "invalid_rows": [1, 3]})),
}


def task_spec(task_id):
    return ROOT / "benchmarks/followup" / task_id / "task-v2.json"


def source_request(task_id):
    profile = TASKS[task_id]
    raw = DRAFT.read_bytes()
    draft = json.loads(raw)
    slot = draft["source_slots"][profile.order]
    original = prepare.task_request(task_id)
    assets = draft["families"][task_id]
    if ((slot["slot_id"], slot["order_index"], slot["repetition"], slot["slot_role"])
            != (f"source-1-{task_id}", profile.order, 1, "CHECKPOINT_SOURCE")
            or (original.config_hash, original.repository.initial_commit, list(original.fixed.approved_check_ids))
            != (assets["public_task"]["sha256"], assets["baseline_revision"], assets["public_check_ids"])):
        raise ContractError(f"{task_id} differs from its scheduled public task")
    task_raw = task_spec(task_id).read_bytes()
    spec = json.loads(task_raw)
    if ((spec["schema_version"], spec["task_id"], spec["task"], tuple(spec["approved_check_ids"]))
            != ("1.0", task_id, original.fixed.task, tuple(original.fixed.approved_check_ids))
            or not spec["mandatory_text"].startswith(original.fixed.mandatory_text + " ")):
        raise ContractError(f"{task_id} task change exceeds the disclosed checker restrictions")
    binding = {"draft_sha256": sha256_bytes(raw), "slot": slot, "task_sha256": sha256_bytes(task_raw),
               "base_revision": original.repository.initial_commit, "public_checks_hash": profile.bundle_sha256,
               "worker_sha256": sha256_bytes(assessment.worker_bytes()), "worker_profile": assessment.PROFILE}
    permitted = spec["mandatory_text"]
    fixed = replace(original.fixed, mandatory_text=permitted, mandatory_hash=sha256_bytes(permitted.encode("utf-8")))
    return replace(original, experiment_id=draft["experiment_id"], mode="research", fixed=fixed,
                   config_hash=sha256_bytes(canonical_json_bytes(binding)), policies=resolve_condition(Condition.B)), binding, draft["proposed_limits"]


def pilot_runner(request):
    return assessment.public_runner(request.task_id, {
        "base_revision": request.repository.initial_commit, "public_checks_hash": TASKS[request.task_id].bundle_sha256,
    }, assessment.environment_hash())


def public_entry_point(task_id, store, checkpoint):
    profile = TASKS[task_id]
    evidence = load_record(CommonEvidence, verified_bytes(store.root, "common-evidence", checkpoint.common_evidence_hash))
    check_id = f"{task_id}-P-FUNC"
    matches = [r for r in evidence.checks if r.check_id == check_id and r.turn_id == checkpoint.last_turn_id]
    check, = matches
    if (check.source_class, check.status, check.snapshot_id) != ("TRUSTED_RUNNER", "FAIL", checkpoint.snapshot.snapshot_id):
        raise ContractError("The functional observation is outside the checkpoint snapshot")
    case, = check.test_cases
    if (case.test_id, case.status, case.frame) != (profile.failure_case, "FAIL", None) or not case.fingerprint:
        raise ContractError("The observed case differs from the public location candidate")
    file = read_snapshot_file(store.root / "artifacts", checkpoint.snapshot, "module.py")
    name, parameters = worker.ENTRY_POINTS[task_id]
    entry, = [node for node in ast.parse(file).body if isinstance(node, ast.FunctionDef) and node.name == name]
    if tuple(arg.arg for arg in entry.args.args) != parameters:
        raise ContractError("The public entry point signature differs")
    return {"check_id": check_id, "test_id": case.test_id, "path": "module.py", "symbol": name,
            "start_line": entry.lineno, "end_line": entry.end_lineno, "file_sha256": sha256_bytes(file),
            "snapshot_id": checkpoint.snapshot.snapshot_id, "check_definition_hash": check.check_definition_hash,
            "failure_fingerprint": case.fingerprint, "observed_frame": None, "approval_ref": None}


def verify(task_id, output):
    request, binding, limits = source_request(task_id)
    profile = TASKS[task_id]
    store = RunStore(output / request.run_id, request.run_id)
    info = {"schema_version": "1.0", "kind": "DEV_SYNTHETIC_NATIVE_SOURCE_PREFLIGHT", "task_id": task_id,
            "binding": binding, "status": "BLOCKED", "launch_attempts": 0, "model_calls": 0, "launchable": False}
    budget = Limits(**{field: limits[field] for field in ("wall_ms", "max_turns", "max_recoveries", "max_transitions", "cleanup_reserve_ms")})

    def prepared(manager, handle, _dispatch, unchanged):
        check = pilot_runner(request)
        module = handle.root / "module.py"
        base = module.read_bytes()
        controls = {}
        try:
            for name, value, expected in (("alternate", profile.alternate, True), ("partial", profile.partial, False)):
                module.write_bytes(value)
                snapshot = manager.snapshot(handle)
                results = [check(snapshot, check_id, manager.artifact_root, turn_id=None,
                                 deadline=monotonic() + driver.TIMEOUT_MS / 1000) for check_id in request.fixed.approved_check_ids]
                if any((result.status, result.source_class) != ("PASS", "TRUSTED_RUNNER") for result in results):
                    raise ContractError(f"{task_id} {name} did not pass the unchanged public bundle")
                frozen = read_snapshot_file(manager.artifact_root, snapshot, "module.py")
                observed, = assessment.observe(task_id, frozen, [profile.extra], monotonic() + driver.TIMEOUT_MS / 1000)
                if observed != expected:
                    raise ContractError(f"{task_id} auxiliary control did not distinguish {name}")
                controls[name] = {"public": ["PASS", "PASS"], "auxiliary": "PASS" if observed else "FAIL"}
        finally:
            module.write_bytes(base)
        runtime = s1.SyntheticAdapter(output)
        result = run_prepared_experiment(request, runtime=runtime, config=replace(s1.CONFIG, session_mode=SessionMode.NEW_SESSION),
                                         manager=manager, handle=handle, store=store, limits=budget, check=check,
                                         supplement_cap=limits["supplement_cap"], baseline_checks=True, capture_checkpoint=True)
        if ((result.stop_reason, result.public_check_status, result.artifact_status, result.recoveries_reserved)
                != ("COMPLETED", "FAIL", "complete", 0) or [turn.kind for turn in runtime.requests] != ["INITIAL"] or not unchanged()):
            raise ContractError(f"{task_id} synthetic source did not close with the expected public failure")
        raw = (store.root / "checkpoint.json").read_bytes()
        checkpoint = load_record(CheckpointRecord, raw)
        evidence = load_record(CommonEvidence, verified_bytes(store.root, "common-evidence", checkpoint.common_evidence_hash))
        for kind, status in (("P-FUNC", "FAIL"), ("P-REG", "PASS")):
            cases = [r for r in evidence.checks if r.check_id == f"{task_id}-{kind}"]
            if (len(cases) != 2 or {r.turn_id for r in cases} != {None, checkpoint.last_turn_id}
                    or any((r.status, r.source_class, r.snapshot_id) != (status, "TRUSTED_RUNNER", checkpoint.snapshot.snapshot_id)
                           for r in cases)):
                raise ContractError(f"{task_id} initial public observation differs: {kind}")
        if checkpoint.trigger_ids[0] != "T1":
            raise ContractError(f"{task_id} did not reproduce synthetic T1")
        info.update(controls=controls, auxiliary_check_id=profile.extra[0], trigger="T1",
                    proposed_mapping=public_entry_point(task_id, store, checkpoint), checkpoint_sha256=sha256_bytes(raw))

    try:
        with s4.work_directory() as work:
            live_dev01._run(store.root, work, request, info, execute=False, experiment=prepared)
            if any(work.iterdir()) or info["launch_attempts"]:
                raise ContractError(f"{task_id} model-free preflight had a cleanup or dispatch failure")
        info["status"] = "V2_PUBLIC_PROPOSAL_VERIFIED"
    finally:
        store_bytes(store.root, "operator.json", canonical_json_bytes(info))
    return store.root / "operator.json"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=TASKS)
    parser.add_argument("--output-dir", type=Path, required=True)
    arguments = parser.parse_args()
    print(verify(arguments.task, arguments.output_dir.absolute()))
