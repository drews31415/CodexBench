"""Model-free verification for the next DEV-01 checkpoint-source slot."""

import argparse
import ast
from dataclasses import replace
from functools import partial
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from aah.domain import Condition, ContractError, SessionMode, canonical_json_bytes, load_record, resolve_condition, sha256_bytes
from aah.domain.checkpoint import CheckpointRecord, CommonEvidence
from aah.reporting.store import RunStore
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run_prepared_experiment
from aah.workspace import WorkspaceManager, read_snapshot_file
from aah.workspace.patch import store_bytes, verified_bytes
from benchmarks.pilot import assessment
from benchmarks.smoke import driver, live_dev01, s1, s4
from benchmarks.smoke.public_checks import PUBLIC_BUNDLES, run_approved
from evaluation.smoke import fixture_request


ROOT = Path(__file__).resolve().parents[2]
DRAFT = ROOT / "configs/followup/dev-checkpoint-pilot-draft.json"
PROPOSAL = ROOT / "configs/followup/dev01-source-v2-proposal.json"
CHECKER_APPROVAL = ROOT / "configs/followup/dev01-v2-public-checker-approval.json"
V2_TASK = ROOT / "benchmarks/followup/DEV-01/task-v2.json"
SLOT = "source-1-DEV-01"
CHECK = "DEV-01-P-FUNC"
CASE = "tab-edges"
ALTERNATIVE = b"def format_label(text):\n    return text.lstrip().rstrip()\n"


def approved_public_variant(original, plan_digest, slot):
    approval_raw = CHECKER_APPROVAL.read_bytes()
    proposal_raw = PROPOSAL.read_bytes()
    approval = json.loads(approval_raw)
    proposal = json.loads(proposal_raw)
    task_raw = V2_TASK.read_bytes()
    task = json.loads(task_raw)
    proposal_digest = sha256_bytes(proposal_raw)
    task_digest = sha256_bytes(task_raw)
    worker_digest = sha256_bytes(assessment.worker_bytes())
    if (approval["schema_version"] != "1.0"
            or approval["kind"] != "DEV01_PUBLIC_CHECKER_CHANGE_AUTHORIZATION"
            or (approval["task_id"], approval["status"], approval["live_source_authorization"]) != ("DEV-01", "APPROVED", None)
            or (approval["proposal_sha256"], approval["task_sha256"], approval["worker_sha256"])
            != (proposal_digest, task_digest, worker_digest)):
        raise ContractError("DEV-01 v2 public checker approval does not match the pinned inputs")

    profile = proposal["proposed_checker_profile"]
    if ((proposal["task_id"], proposal["condition"], proposal["scheduled_slot"]) != ("DEV-01", "B", slot)
            or proposal["original_schedule"] != {"path": DRAFT.relative_to(ROOT).as_posix(), "sha256": plan_digest}
            or proposal["proposed_task"] != {"path": V2_TASK.relative_to(ROOT).as_posix(), "sha256": task_digest}
            or (profile["id"], profile["worker_sha256"]) != (assessment.PROFILE, worker_digest)
            or proposal["baseline_revision"] != original.repository.initial_commit
            or proposal["public_bundle"]["sha256"] != PUBLIC_BUNDLES["DEV-01"]
            or task["schema_version"] != "1.0"
            or task["task_id"] != original.task_id or task["task"] != original.fixed.task
            or tuple(task["approved_check_ids"]) != tuple(original.fixed.approved_check_ids)
            or not task["mandatory_text"].startswith(original.fixed.mandatory_text + " ")):
        raise ContractError("DEV-01 v2 public task or worker differs from the approved revision")
    binding = {
        "proposal_sha256": proposal_digest, "checker_approval_sha256": sha256_bytes(approval_raw),
        "task_sha256": task_digest, "worker_sha256": worker_digest, "checker_profile": assessment.PROFILE,
    }
    fixed = replace(original.fixed, mandatory_text=task["mandatory_text"],
                    mandatory_hash=sha256_bytes(task["mandatory_text"].encode("utf-8")))
    return replace(original, fixed=fixed), binding


def pilot_runner(request):
    return assessment.public_runner("DEV-01", {"base_revision": request.repository.initial_commit,
                                              "public_checks_hash": PUBLIC_BUNDLES["DEV-01"]},
                                    assessment.environment_hash())


def public_entry_point(store: RunStore, checkpoint: CheckpointRecord) -> dict:
    evidence = load_record(CommonEvidence, verified_bytes(store.root, "common-evidence", checkpoint.common_evidence_hash))
    checks = [check for check in evidence.checks if check.check_id == CHECK and check.turn_id == checkpoint.last_turn_id]
    if len(checks) != 1:
        raise ContractError("DEV-01 checkpoint is missing its public functional observation")
    check = checks[0]
    cases = [test for test in check.test_cases if test.test_id == CASE]
    if (check.source_class != "TRUSTED_RUNNER" or check.status != "FAIL" or check.snapshot_id != checkpoint.snapshot.snapshot_id
            or len(cases) != 1 or cases[0].status != "FAIL" or not cases[0].fingerprint):
        raise ContractError("DEV-01 functional failure is not tied to the checkpoint snapshot")

    path, name = "module.py", "format_label"
    source = read_snapshot_file(store.root / "artifacts", checkpoint.snapshot, path)
    body = ast.parse(source, filename=path).body
    if len(body) != 1 or not isinstance(body[0], ast.FunctionDef) or body[0].name != name:
        raise ContractError("DEV-01 public entry point is ambiguous")
    entry = body[0]
    return {"kind": "PROPOSED_PUBLIC_TEST_ENTRY_POINT_MAPPING", "check_id": CHECK, "test_id": CASE,
            "check_definition_hash": check.check_definition_hash, "failure_fingerprint": cases[0].fingerprint,
            "snapshot_id": checkpoint.snapshot.snapshot_id, "path": path, "file_sha256": sha256_bytes(source),
            "symbol": name, "start_line": entry.lineno, "end_line": entry.end_lineno,
            "observed_frame": cases[0].frame, "approval_ref": None}


def alternate_control(request, output: Path) -> dict:
    bundle = driver.load_bundle(driver.task_dir("DEV-01") / "public.json", PUBLIC_BUNDLES["DEV-01"])
    cases = bundle["P-FUNC"] + bundle["P-REG"]
    public_fixture = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", ALTERNATIVE.decode()
         + "import json, sys\nprint(json.dumps([format_label(*row) for row in json.load(sys.stdin)]))\n"],
        input=canonical_json_bytes([inputs for _, inputs, _ in cases]), capture_output=True, check=True, timeout=5,
    )
    if json.loads(public_fixture.stdout) != [expected for _, _, expected in cases]:
        raise ContractError("The public alternative did not pass the fixed inputs")
    wider = pilot_runner(request)

    def check_wider(snapshot):
        return [wider(snapshot, check_id, output, deadline=monotonic() + driver.TIMEOUT_MS / 1000, turn_id=None)
                for check_id in request.fixed.approved_check_ids]

    with TemporaryDirectory(prefix="aah-dev01-alternate-control-") as temp:
        manager = WorkspaceManager(request.repository.source_path, Path(temp), output, quiescence_check=lambda _: True)
        handle = manager.prepare(request)
        try:
            baseline = check_wider(manager.snapshot(handle))
            (handle.root / "module.py").write_bytes(ALTERNATIVE)
            snapshot = manager.snapshot(handle)
            checks = [run_approved(snapshot, check_id, output, dev01_candidate=True)
                      for check_id in request.fixed.approved_check_ids]
            alternate = check_wider(snapshot)
            if any(check.status != "NOT_RUN" or "SUBMISSION_BOUNDARY_UNVERIFIED" not in check.warnings for check in checks):
                raise ContractError("DEV-01 trusted checker candidate boundary differs from its expected profile")
            if ([check.status for check in baseline] != ["FAIL", "PASS"] or
                    [check.status for check in alternate] != ["PASS", "PASS"] or
                    any(check.source_class != "TRUSTED_RUNNER" for check in (*baseline, *alternate))):
                raise ContractError("The Pilot worker did not verify the DEV-01 baseline and public alternative")
        finally:
            if not manager.cleanup(handle).confirmed:
                raise ContractError("DEV-01 control workspace cleanup was not confirmed")
    return {
        "existing_profile_checks": [{"check_id": check.check_id, "fixture_behavior": "PASS",
                                     "trusted_runner_status": check.status, "warnings": check.warnings}
                                    for check in checks],
        "proposed_profile": {"id": assessment.PROFILE, "worker_sha256": sha256_bytes(assessment.worker_bytes()),
                             "baseline": [check.status for check in baseline], "alternate": [check.status for check in alternate],
                             "approval_ref": None},
    }


def source_request(*, source_v2=False):
    plan_bytes = DRAFT.read_bytes()
    plan = json.loads(plan_bytes)
    active = next(slot for slot in plan["source_slots"] if slot["slot_id"] == SLOT)
    original = fixture_request("DEV-01")
    asset = plan["families"]["DEV-01"]
    if (active["order_index"], active["repetition"], active["slot_role"], active["task_id"]) != (1, 1, "CHECKPOINT_SOURCE", "DEV-01"):
        raise ContractError("DEV-01 is not the next slot in the pinned draft")
    if ((original.config_hash, original.repository.initial_commit, list(original.fixed.approved_check_ids))
            != (asset["public_task"]["sha256"], asset["baseline_revision"], asset["public_check_ids"])):
        raise ContractError("DEV-01 public source differs from the draft")
    plan_digest = sha256_bytes(plan_bytes)
    selected, binding = approved_public_variant(original, plan_digest, active) if source_v2 else (original, None)
    config_hash = sha256_bytes(canonical_json_bytes(binding)) if binding else plan_digest
    request = replace(selected, experiment_id=plan["experiment_id"], config_hash=config_hash,
                      policies=resolve_condition(Condition.B), mode="research")
    return request, binding, plan["proposed_limits"]


def verify(output: Path, *, source_v2=False):
    request, binding, limits = source_request(source_v2=source_v2)
    original = fixture_request("DEV-01")
    budget = Limits(**{key: limits[key] for key in (
        "wall_ms", "max_turns", "max_recoveries", "max_transitions", "cleanup_reserve_ms")})
    store = RunStore(output / request.run_id, request.run_id)
    config = replace(s1.CONFIG, session_mode=SessionMode.NEW_SESSION)
    runtime = s1.SyntheticAdapter(output)
    operator = {"schema_version": "1.0", "kind": "DEV01_SYNTHETIC_NATIVE_SOURCE_PREFLIGHT",
                "run_id": request.run_id, "slot_id": SLOT, "model_calls": 0, "launch_attempts": 0,
                "checker_binding": binding}

    def prepared(manager, handle, _dispatch, unchanged):
        check = pilot_runner(request) if source_v2 else partial(run_approved, dev01_candidate=True)
        result = run_prepared_experiment(request, runtime=runtime, config=config, manager=manager, handle=handle,
                                         store=store, limits=budget, check=check,
                                         supplement_cap=limits["supplement_cap"], baseline_checks=True,
                                         capture_checkpoint=True)
        if (result.stop_reason, result.public_check_status, result.artifact_status, result.recoveries_reserved) != (
                "COMPLETED", "FAIL", "complete", 0) or [turn.kind for turn in runtime.requests] != ["INITIAL"]:
            raise ContractError(f"DEV-01 model-free source did not capture a public state: {result.stop_reason} {result.warnings}")
        raw = (store.root / "checkpoint.json").read_bytes()
        checkpoint = load_record(CheckpointRecord, raw)
        if checkpoint.trigger_ids[0] != "T1" or not unchanged():
            raise ContractError("DEV-01 synthetic checkpoint or isolation evidence differs")
        operator.update(checkpoint_sha256=sha256_bytes(raw), trigger=checkpoint.trigger_ids[0],
                        proposed_mapping=public_entry_point(store, checkpoint))

    try:
        with s4.work_directory() as work:
            live_dev01._run(store.root, work, request, operator, execute=False, experiment=prepared)
            if any(work.iterdir()):
                raise ContractError("DEV-01 native preparation retained a workspace")
        if operator["launch_attempts"] != 0:
            raise ContractError("Unexpected model dispatch during the model-free preflight")
        status = "V2_PUBLIC_PROFILE_VERIFIED" if source_v2 else "HOLD_CHECKER_RESTRICTS_VALID_PUBLIC_IMPLEMENTATION"
        operator.update(status=status, launchable=False, draft_sha256=request.config_hash,
                        alternate_control=alternate_control(original, store.root / "control"))
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        operator.update(status="BLOCKED", reason=str(error), launchable=False)
        raise
    finally:
        store_bytes(store.root, "operator.json", canonical_json_bytes(operator))
    return store.root / "operator.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--source-v2", action="store_true", help="use the approved Pilot checker and disclosed task")
    args = parser.parse_args()
    print(verify(args.output_dir.absolute(), source_v2=args.source_v2))


if __name__ == "__main__":
    main()
