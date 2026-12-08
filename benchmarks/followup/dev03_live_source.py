"""Prepare and authorize one DEV-03 v2 checkpoint-source attempt."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from uuid import UUID, uuid4

from aah.domain import Condition, ContractError, canonical_json_bytes, load_record, resolve_condition, sha256_bytes
from aah.domain.checkpoint import CheckpointRecord
from aah.reporting.store import RunStore
from aah.runtime.windows_job import JobResult
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run_prepared_experiment
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, read_regular
from benchmarks.smoke import live_dev01, s4

from . import dev03_source_preflight as source


ROOT = source.ROOT
OUTPUT = ROOT / "results/followup-dev03-live-source"
CURATOR = ROOT / "results/followup-dev-readiness/dev03-v2-curator-manifest-automatic-candidate.json"
AUTOMATIC_AUTHORIZATION = ROOT / "configs/followup/dev03-automatic-curator-generation-authorization.json"
PUBLIC_CONTROLS = ROOT / "results/followup-dev-readiness/dev03-v2-evaluator-public-controls.json"
FROZEN_JUDGE_PROOF = ROOT / "results/followup-dev-readiness/dev03-v2-frozen-judge-public-proof.json"
APPROVAL = ROOT / "configs/followup/dev03-source-v2-execution-authorization.json"
CLAIM = "v2-source-claim.json"


def pin(path):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": sha256_bytes(read_regular(path)[0])}


def inputs():
    profile = source.approved_profile()
    request, binding, limits = source.source_request()
    curator = json.loads(read_regular(CURATOR)[0])
    controls = json.loads(read_regular(PUBLIC_CONTROLS)[0])
    runtime = json.loads(read_regular(ROOT / s4.LIVE_PROBE)[0])
    manifest = curator["private_manifest_sha256"]
    mapping = profile["public_mapping"]
    automatic = json.loads(read_regular(AUTOMATIC_AUTHORIZATION)[0])
    handoff = json.loads(read_regular(FROZEN_JUDGE_PROOF)[0])
    if ((curator["task_id"], curator["slot_id"], curator["status"])
            != ("DEV-03", source.SLOT, "CURATOR_CONTROLS_VERIFIED_MANIFEST_APPROVAL_PENDING")
            or curator["isolation"] != {"offline": True, "host_shared_folders": 0,
                                         "dedicated_encrypted_vault": True, "vault_locked": True,
                                         "guest_clean_shutdown": True, "headless_reopen_verified": True, "dev_key_open_denied": True}
            or curator["validation"] != {"functional_cases": 31, "regression_cases": 9,
                                          "baseline": ["FAIL", "PASS", "PASS"],
                                          "public_reference": ["PASS", "PASS", "PASS"],
                                          "off_by_one": ["FAIL", "FAIL", "PASS"],
                                          "reject_string": ["FAIL", "PASS", "PASS"]}
            or curator["generation_authorization"] != pin(AUTOMATIC_AUTHORIZATION)
            or automatic["public_profile_and_curator_authorization"] != pin(source.APPROVAL)
            or automatic["generator"] != pin(ROOT / "evaluation/dev03_suite_generator.py")
            or curator["preserved_previous_candidate"] != automatic["earlier_manifest_candidate"]
            or controls["evaluator_sha256"] != pin(ROOT / "evaluation/dev03.py")["sha256"]
            or (controls["task_id"], controls["status"]) != ("DEV-03", "PUBLIC_FIXTURE_VERIFIED")
            or (handoff["task_id"], handoff["status"], handoff["manifest_sha256"], handoff["model_calls"])
            != ("DEV-03", "VERIFIED", manifest, 0)
            or not all(handoff[key] is True for key in ("offline", "headless", "vault_locked", "guest_clean_shutdown"))
            or (mapping["check_id"], mapping["test_id"], mapping["path"], mapping["symbol"], mapping["observed_frame"])
            != (source.CHECK, source.CASE, "module.py", "can_accept", None)
            or runtime["codex_version"] != s4.LIVE_CONFIG.runtime_version
            or not runtime["runtime_checks"]["RT03"]["passed"]):
        raise ContractError("DEV-03 runtime or isolation evidence differs from the reviewed source")
    plan = {
        "slot_id": source.SLOT, "task_id": request.task_id, "condition": "B", "config_hash": request.config_hash,
        "scope": {"max_model_dispatches": 1, "max_source_runs": 1, "max_recovery_branches": 0,
                  "wall_ms": limits["wall_ms"], "turn_ms": live_dev01.TURN_SECONDS * 1_000,
                  "additional_payment_krw": 0},
        "model": s4.LIVE_CONFIG.model_id, "reasoning": live_dev01.EFFORT,
        "runtime_version": s4.LIVE_CONFIG.runtime_version, "checker_binding": binding,
        "curator_manifest_sha256": manifest, "curator_candidate": pin(CURATOR), "public_controls": pin(PUBLIC_CONTROLS),
        "public_mapping": mapping, "frozen_judge_public_proof": pin(FROZEN_JUDGE_PROOF),
        "launcher": pin(Path(__file__)), "native_boundary": pin(Path(live_dev01.__file__)),
        "source_profile": pin(Path(source.__file__)), "profile_approval": pin(source.APPROVAL),
        "runtime_adapter": pin(Path(s4.__file__)), "workflow_code_sha256": s4.code_version(),
    }
    return request, limits, plan


def authorized(plan):
    if not APPROVAL.is_file():
        raise ContractError("DEV-03 manifest, mapping and model execution approval is missing")
    approval = json.loads(read_regular(APPROVAL)[0])
    if ((approval["schema_version"], approval["kind"], approval["status"], approval["slot_id"])
            != ("1.0", "DEV03_V2_SOURCE_EXECUTION_AUTHORIZATION", "AUTHORIZED", source.SLOT)
            or approval["plan_sha256"] != sha256_bytes(canonical_json_bytes(plan))
            or approval["scope"] != plan["scope"]
            or approval["curator_manifest_sha256"] != plan["curator_manifest_sha256"]
            or approval["public_mapping"] != plan["public_mapping"] or not approval["authorization_evidence"]):
        raise ContractError("DEV-03 authorization does not match the reviewed inputs and scope")
    run_id = str(UUID(approval["preflight_run_id"]))
    report = OUTPUT / "preflight" / run_id / "operator.json"
    raw = read_regular(report)[0]
    preflight = json.loads(raw)
    if (approval["preflight_sha256"] != sha256_bytes(raw)
            or preflight["plan"] != plan or preflight["run_id"] != run_id
            or (preflight["status"], preflight["launch_attempts"], preflight["synthetic_dispatches"])
            != ("MODEL_FREE_VERIFIED_AWAITING_APPROVAL", 0, 1)):
        raise ContractError("DEV-03 native preflight is missing or stale")


class SourceRuntime(s4.LiveRuntime):
    def open_run(self, request, workspace):
        if (self.opened or request != self.request or workspace != self.workspace or request.task_id != "DEV-03"
                or request.policies != resolve_condition(Condition.B) or not self.safe_to_finalize()):
            raise ContractError("Unbound DEV-03 source workspace or policy")
        self.opened = True

    def continue_unit(self, turn, on_event):
        raise ContractError("DEV-03 source permits only one initial turn")


def synthetic_dispatch():
    receipt = ({"type": "thread.started", "thread_id": str(uuid4())},
               {"type": "turn.started"}, {"type": "turn.completed"})
    return JobResult("EXITED", 0, b"\n".join(map(canonical_json_bytes, receipt)), b"", 1, 0)


def run_source(*, dry_run=False):
    request, proposed, plan = inputs()
    if not dry_run:
        authorized(plan)
    store = RunStore(OUTPUT / ("preflight" if dry_run else "runs") / request.run_id, request.run_id)
    claim = checked_path((store.root if dry_run else OUTPUT) / CLAIM, allow_missing=True)
    if claim.exists():
        raise ContractError("The DEV-03 v2 source slot is already reserved")
    plan_digest = sha256_bytes(canonical_json_bytes(plan))
    operator = {"schema_version": "1.0", "run_id": request.run_id, "plan": plan, "plan_sha256": plan_digest,
                "launch_attempts": 0, "synthetic_dispatches": 0, "dry_run": dry_run, "status": "BLOCKED"}
    limits = Limits(**{key: proposed[key] for key in (
        "wall_ms", "max_turns", "max_recoveries", "max_transitions", "cleanup_reserve_ms")})

    def prepared(manager, handle, native_dispatch, unchanged):
        check = source.pilot_runner(request)
        baseline = set()

        def checked_baseline(snapshot, check_id, artifact_root, **kwargs):
            observed = check(snapshot, check_id, artifact_root, **kwargs)
            if kwargs["turn_id"] is None:
                if (observed.source_class != "TRUSTED_RUNNER"
                        or observed.status != ("FAIL" if check_id == source.CHECK else "PASS")):
                    raise ContractError("DEV-03 public baseline differs from the pinned task")
                baseline.add(check_id)
            return observed

        def reserve_and_dispatch(message, seconds, *, persist, session_id):
            if (session_id is not None or not persist or not unchanged()
                    or baseline != set(request.fixed.approved_check_ids)):
                raise ContractError("DEV-03 source dispatch requires both baseline checks and a fresh session")
            with claim.open("xb") as reserved:
                reserved.write(canonical_json_bytes({"run_id": request.run_id, "plan_sha256": plan_digest,
                                                     "message_sha256": sha256_bytes(message), "synthetic": dry_run,
                                                     "reserved_at": datetime.now(timezone.utc).isoformat()}))
            if dry_run:
                operator["synthetic_dispatches"] += 1
                return synthetic_dispatch()
            return native_dispatch(message, seconds, persist=persist, session_id=session_id)

        config = s4.LIVE_CONFIG
        runtime = SourceRuntime(request, handle, store.root, config, reserve_and_dispatch,
                                live_dev01._event_summary, live_dev01.EVENT_TYPES, unchanged)
        result = run_prepared_experiment(request, runtime=runtime, config=config, manager=manager, handle=handle,
                                         store=store, limits=limits, check=checked_baseline,
                                         supplement_cap=proposed["supplement_cap"], baseline_checks=True,
                                         capture_checkpoint=True)
        operator.update(stop_reason=result.stop_reason, public_check_status=result.public_check_status,
                        artifact_status=result.artifact_status, turns_used=result.turns_used,
                        recoveries_reserved=result.recoveries_reserved)
        checkpoint_path = store.root / "checkpoint.json"
        if checkpoint_path.is_file() and result.artifact_status == "complete":
            raw = read_regular(checkpoint_path)[0]
            checkpoint = load_record(CheckpointRecord, raw)
            operator.update(checkpoint_sha256=sha256_bytes(raw), trigger=checkpoint.trigger_ids[0])
            try:
                candidate = source.public_entry_point(store, checkpoint)
            except (ValueError, SyntaxError) as error:
                operator["mapping_unavailable"] = type(error).__name__
            else:
                operator["mapping_observation"] = candidate
                keys = ("check_id", "test_id", "check_definition_hash", "path", "symbol", "file_sha256")
                operator["target_mapping_matches"] = all(candidate[key] == plan["public_mapping"][key] for key in keys)

    try:
        with s4.work_directory() as work:
            live_dev01._run(store.root, work, request, operator, execute=False, experiment=prepared)
            if any(work.iterdir()):
                raise ContractError("DEV-03 source workspace cleanup was not confirmed")
        if dry_run:
            if (operator["launch_attempts"], operator["synthetic_dispatches"], operator.get("trigger"),
                    operator.get("target_mapping_matches"), operator["artifact_status"]) != (0, 1, "T1", True, "complete"):
                raise ContractError("DEV-03 source preflight did not reproduce the approved public fixture")
            operator["status"] = "MODEL_FREE_VERIFIED_AWAITING_APPROVAL"
        elif operator["launch_attempts"] == 1 and operator["artifact_status"] == "complete":
            operator["target_checkpoint_eligible"] = bool(operator.get("target_mapping_matches")
                                                          and operator.get("trigger") in {"T1", "T2", "T3"})
            operator["status"] = "SOURCE_RECORDED"
        else:
            operator["status"] = "SOURCE_INCOMPLETE"
    finally:
        store_bytes(store.root, "operator.json", canonical_json_bytes(operator))
    return store.root / "operator.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="substitute a single synthetic initial turn")
    args = parser.parse_args()
    try:
        report = run_source(dry_run=args.dry_run)
        status = json.loads(read_regular(report)[0])["status"]
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"DEV03_SOURCE_BLOCKED {error}")
        return 1
    print(status, report)
    return 0 if status in {"MODEL_FREE_VERIFIED_AWAITING_APPROVAL", "SOURCE_RECORDED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
