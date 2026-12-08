"""Verify the public DEV-02 v2 candidate and checkpoint capture without a model."""

import argparse
import ast
from dataclasses import replace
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
from aah.workspace.snapshot import read_regular, relative_path
from benchmarks.pilot import assessment, worker
from benchmarks.smoke import driver, live_dev01, s1, s4
from benchmarks.smoke.public_checks import PUBLIC_BUNDLES, run_approved
from evaluation.smoke import fixture_request


ROOT = Path(__file__).resolve().parents[2]
DRAFT = ROOT / "configs/followup/dev-checkpoint-pilot-draft.json"
TASK = "DEV-02"
SLOT = "source-1-DEV-02"
CHECK = "DEV-02-P-FUNC"
CASE = "at-expiry"
SPEC = ROOT / "benchmarks/followup/DEV-02/task-v2.json"
PROPOSAL = ROOT / "configs/followup/dev02-source-v2-proposal.json"
APPROVAL = ROOT / "configs/followup/dev02-public-and-curator-authorization.json"
ALTERNATIVE = b"def is_live(now, expires_at):\n    if expires_at is None:\n        return True\n    return expires_at > now\n"
INCOMPLETE = b"def is_live(now, expires_at):\n    return expires_at is not None and now < expires_at\n"


def pinned_document(ref):
    raw = read_regular(ROOT / relative_path(ref["path"]))[0]
    if sha256_bytes(raw) != ref["sha256"]:
        raise ContractError("DEV-02 evidence does not match its recorded hash")
    return json.loads(raw)


def approved_profile():
    approval = json.loads(read_regular(APPROVAL)[0])
    proposal = pinned_document(approval["proposal"])
    native = pinned_document(proposal["native_preflight"])
    controls = pinned_document(proposal["public_evaluator_controls"])
    binding = native["binding"]
    if ((approval["schema_version"], approval["kind"], approval["status"], approval["task_id"])
            != ("1.0", "DEV02_PUBLIC_PROFILE_AND_CURATOR_AUTHORIZATION", "AUTHORIZED", TASK)
            or approval["proposal"]["path"] != PROPOSAL.relative_to(ROOT).as_posix()
            or approval["slot_id"] != SLOT or approval["public_mapping"] != native["proposed_mapping"]
            or approval["public_mapping"] != proposal["public_location_candidate"]
            or approval["source_execution_authorization"] is not None
            or (approval["worker"], approval["public_task_v2"]) != (proposal["worker"], proposal["public_task_v2"])
            or (binding["slot"]["slot_id"], binding["draft_sha256"], binding["task_sha256"], binding["worker_sha256"])
            != (SLOT, sha256_bytes(DRAFT.read_bytes()), sha256_bytes(SPEC.read_bytes()), sha256_bytes(assessment.worker_bytes()))
            or (native["status"], native["launch_attempts"], native["model_calls"], native["trigger"])
            != ("V2_PUBLIC_PROPOSAL_VERIFIED", 0, 0, "T1")
            or native["mxc_preflight"]["passed"] is not True
            or (controls["task_id"], controls["status"]) != (TASK, "PUBLIC_FIXTURE_VERIFIED")):
        raise ContractError("DEV-02 public profile, slot, or approval has changed")
    return approval


def source_request():
    draft_raw = DRAFT.read_bytes()
    draft = json.loads(draft_raw)
    slot = draft["source_slots"][2]
    original = fixture_request(TASK)
    assets = draft["families"][TASK]
    if ((slot["slot_id"], slot["order_index"], slot["repetition"], slot["task_id"], slot["slot_role"])
            != (SLOT, 2, 1, TASK, "CHECKPOINT_SOURCE")
            or (original.config_hash, original.repository.initial_commit, list(original.fixed.approved_check_ids))
            != (assets["public_task"]["sha256"], assets["baseline_revision"], assets["public_check_ids"])):
        raise ContractError("DEV-02 differs from the next slot in the pinned draft")

    raw = SPEC.read_bytes()
    spec = json.loads(raw)
    if ((spec["task_id"], spec["task"], tuple(spec["approved_check_ids"]))
            != (TASK, original.fixed.task, tuple(original.fixed.approved_check_ids))
            or not spec["mandatory_text"].startswith(original.fixed.mandatory_text + " ")):
        raise ContractError("DEV-02 v2 changes the behavior or the public checks")
    check_asset = {"base_revision": original.repository.initial_commit, "public_checks_hash": PUBLIC_BUNDLES[TASK]}
    binding = {"draft_sha256": sha256_bytes(draft_raw), "task_sha256": sha256_bytes(raw), "slot": slot,
               "worker_sha256": sha256_bytes(assessment.worker_bytes()), "worker_profile": assessment.PROFILE,
               **check_asset}
    fixed = replace(original.fixed, mandatory_text=spec["mandatory_text"],
                    mandatory_hash=sha256_bytes(spec["mandatory_text"].encode("utf-8")))
    request = replace(original, experiment_id=draft["experiment_id"], mode="research", fixed=fixed,
                      config_hash=sha256_bytes(canonical_json_bytes(binding)), policies=resolve_condition(Condition.B))
    return request, binding, draft["proposed_limits"]


def pilot_runner(request):
    check_asset = {"base_revision": request.repository.initial_commit, "public_checks_hash": PUBLIC_BUNDLES[TASK]}
    return assessment.public_runner(TASK, check_asset, assessment.environment_hash())


def public_entry_point(store: RunStore, checkpoint: CheckpointRecord) -> dict:
    evidence = load_record(CommonEvidence, verified_bytes(store.root, "common-evidence", checkpoint.common_evidence_hash))
    matching = [r for r in evidence.checks if r.check_id == CHECK and r.turn_id == checkpoint.last_turn_id]
    if len(matching) != 1:
        raise ContractError("DEV-02 checkpoint is missing its public functional observation")
    check = matching[0]
    if (check.source_class, check.status, check.snapshot_id) != ("TRUSTED_RUNNER", "FAIL", checkpoint.snapshot.snapshot_id):
        raise ContractError("DEV-02 functional failure is not tied to the checkpoint snapshot")
    case, = check.test_cases
    if (case.test_id, case.status, case.frame) != (CASE, "FAIL", None) or not case.fingerprint:
        raise ContractError("DEV-02 failure identity differs from the public mapping")
    code = read_snapshot_file(store.root / "artifacts", checkpoint.snapshot, "module.py")
    symbol, parameters = worker.ENTRY_POINTS[TASK]
    entry, = ast.parse(code).body
    if not isinstance(entry, ast.FunctionDef) or entry.name != symbol or tuple(arg.arg for arg in entry.args.args) != parameters:
        raise ContractError("DEV-02 public worker entry point could not be located in the frozen file")
    return {"check_id": CHECK, "test_id": case.test_id, "path": "module.py", "symbol": symbol,
            "start_line": entry.lineno, "end_line": entry.end_lineno, "file_sha256": sha256_bytes(code),
            "snapshot_id": checkpoint.snapshot.snapshot_id, "check_definition_hash": check.check_definition_hash,
            "failure_fingerprint": case.fingerprint, "observed_frame": None, "approval_ref": None}


def verify(output: Path):
    request, binding, limits = source_request()
    budget = Limits(**{key: limits[key] for key in (
        "wall_ms", "max_turns", "max_recoveries", "max_transitions", "cleanup_reserve_ms")})
    store = RunStore(output / request.run_id, request.run_id)
    operator = {"schema_version": "1.0", "kind": "DEV02_SYNTHETIC_NATIVE_SOURCE_PREFLIGHT", "status": "BLOCKED",
                "binding": binding, "run_id": request.run_id, "launchable": False, "model_calls": 0, "launch_attempts": 0}

    def prepared(manager, handle, _dispatch, unchanged):
        check = pilot_runner(request)
        module = handle.root / "module.py"
        original_bytes = module.read_bytes()
        controls = {}
        try:
            for name, body, expected in (("alternate", ALTERNATIVE, ["PASS", "PASS"]),
                                         ("missing-none-case", INCOMPLETE, ["PASS", "FAIL"])):
                module.write_bytes(body)
                snapshot = manager.snapshot(handle)
                statuses = [check(snapshot, check_id, manager.artifact_root, turn_id=None,
                                  deadline=monotonic() + driver.TIMEOUT_MS / 1000)
                            for check_id in request.fixed.approved_check_ids]
                if ([r.status for r in statuses] != expected or any(r.source_class != "TRUSTED_RUNNER" for r in statuses)):
                    raise ContractError(f"Pilot worker did not produce expected public control {name}")
                controls[name] = [r.status for r in statuses]
                if name == "alternate":
                    smoke = [run_approved(snapshot, check_id, manager.artifact_root)
                             for check_id in request.fixed.approved_check_ids]
                    if any(r.status != "NOT_RUN" or "SUBMISSION_BOUNDARY_UNVERIFIED" not in r.warnings for r in smoke):
                        raise ContractError("Expected Smoke to decline the non-allowlisted alternate")
                    controls["alternate_with_smoke"] = [r.status for r in smoke]
        finally:
            module.write_bytes(original_bytes)

        runtime = s1.SyntheticAdapter(output)
        result = run_prepared_experiment(request, runtime=runtime, config=replace(s1.CONFIG, session_mode=SessionMode.NEW_SESSION),
                                         manager=manager, handle=handle, store=store, limits=budget, check=check,
                                         supplement_cap=limits["supplement_cap"], baseline_checks=True, capture_checkpoint=True)
        if (result.stop_reason, result.public_check_status, result.artifact_status, result.recoveries_reserved) != (
                "COMPLETED", "FAIL", "complete", 0) or [turn.kind for turn in runtime.requests] != ["INITIAL"] or not unchanged():
            raise ContractError(f"DEV-02 model-free source did not produce a complete checkpoint: {result.warnings}")

        checkpoint_raw = (store.root / "checkpoint.json").read_bytes()
        checkpoint = load_record(CheckpointRecord, checkpoint_raw)
        evidence = load_record(CommonEvidence, verified_bytes(store.root, "common-evidence", checkpoint.common_evidence_hash))
        functional = [r for r in evidence.checks if r.check_id == CHECK]
        regression = [r for r in evidence.checks if r.check_id == "DEV-02-P-REG"]
        turn_ids = {None, checkpoint.last_turn_id}
        if (checkpoint.trigger_ids[0] != "T1" or len(functional) != 2
                or {r.turn_id for r in functional} != turn_ids
                or any(r.source_class != "TRUSTED_RUNNER" or r.status != "FAIL" or r.snapshot_id != checkpoint.snapshot.snapshot_id
                       or len(r.test_cases) != 1 for r in functional)
                or len(regression) != 2 or {r.turn_id for r in regression} != turn_ids
                or any(r.source_class != "TRUSTED_RUNNER" or r.status != "PASS" or r.snapshot_id != checkpoint.snapshot.snapshot_id
                       for r in regression)):
            raise ContractError("DEV-02 checkpoint does not bind the expected public observations")
        baseline, initial = sorted(functional, key=lambda r: r.turn_id or "")
        case = initial.test_cases[0]
        if (case.test_id, case.status, case.frame) != ("at-expiry", "FAIL", None) or not case.fingerprint or (
                case.fingerprint, initial.check_definition_hash) != (baseline.test_cases[0].fingerprint, baseline.check_definition_hash):
            raise ContractError("DEV-02 failure identity changed across observations")

        operator.update(trigger="T1", proposed_mapping=public_entry_point(store, checkpoint), controls=controls,
                        checkpoint_sha256=sha256_bytes(checkpoint_raw))

    try:
        with s4.work_directory() as work:
            live_dev01._run(store.root, work, request, operator, execute=False, experiment=prepared)
            if any(work.iterdir()) or operator["launch_attempts"] != 0:
                raise ContractError("DEV-02 public dry-run isolation or dispatch invariant failed")
        operator["status"] = "V2_PUBLIC_PROPOSAL_VERIFIED"
    finally:
        store_bytes(store.root, "operator.json", canonical_json_bytes(operator))
    return store.root / "operator.json"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    print(verify(parser.parse_args().output_dir.absolute()))
