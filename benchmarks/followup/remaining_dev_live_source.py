"""Run one explicitly approved initial B turn for a remaining Dev source slot."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import UUID

from aah.domain import Condition, ContractError, canonical_json_bytes, load_record, resolve_condition, sha256_bytes
from aah.domain.checkpoint import CheckpointRecord
from aah.reporting.store import RunStore
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run_prepared_experiment
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, read_regular
from benchmarks.smoke import live_dev01, s4

from . import remaining_dev_preflight as public
from .dev03_live_source import synthetic_dispatch


ROOT = public.ROOT
CLAIM = "v2-source-claim.json"


def read_json(path):
    return json.loads(read_regular(path)[0])


def pin(path):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": sha256_bytes(read_regular(path)[0])}


def approval_path(task):
    return ROOT / "configs/followup" / f"dev{task[-2:]}-source-v2-execution-authorization.json"


def output_dir(task):
    return ROOT / "results" / f"followup-dev{task[-2:]}-live-source"


def inputs(task):
    dev = f"dev{task[-2:]}"
    request, binding, limits = public.source_request(task)
    path = ROOT / "results/followup-dev-readiness" / f"{dev}-v2-curator-candidate.json"
    candidate = read_json(path)
    preflight = ROOT / candidate["public_preflight"]["path"]
    proof_path = ROOT / candidate["frozen_judge_proof"]["path"]
    proof = read_json(proof_path)
    verified = read_json(preflight)
    probe = read_json(ROOT / s4.LIVE_PROBE)
    if ((candidate["task_id"], candidate["slot_id"], candidate["status"])
            != (task, binding["slot"]["slot_id"], "VERIFIED_PENDING_APPROVAL")
            or candidate["public_preflight"] != pin(preflight) or candidate["frozen_judge_proof"] != pin(proof_path)
            or (verified["task_id"], verified["status"], verified["model_calls"], verified["binding"])
            != (task, "V2_PUBLIC_PROPOSAL_VERIFIED", 0, binding)
            or (proof["task_id"], proof["status"], proof["mode"], proof["manifest_sha256"], proof["model_calls"])
            != (task, "PASS", "PUBLIC_PROOF", candidate["manifest_sha256"], 0)
            or not all(proof[key] is True for key in ("offline", "headless", "vault_locked", "guest_clean_shutdown"))
            or candidate["dev_key_open_denied"] is not True
            or probe["codex_version"] != s4.LIVE_CONFIG.runtime_version or not probe["runtime_checks"]["RT03"]["passed"]):
        raise ContractError(f"{task} public or isolated evaluator evidence differs from the proposed source")
    plan = {
        "slot_id": binding["slot"]["slot_id"], "task_id": task, "condition": "B", "config_hash": request.config_hash,
        "scope": {"max_model_dispatches": 1, "max_source_runs": 1, "max_recovery_branches": 0,
                  "wall_ms": limits["wall_ms"], "turn_ms": live_dev01.TURN_SECONDS * 1_000, "additional_payment_krw": 0},
        "model": s4.LIVE_CONFIG.model_id, "reasoning": live_dev01.EFFORT, "runtime_version": s4.LIVE_CONFIG.runtime_version,
        "checker_binding": binding, "curator_manifest_sha256": candidate["manifest_sha256"],
        "curator_candidate": pin(path), "public_mapping": verified["proposed_mapping"], "frozen_judge_public_proof": pin(proof_path),
        "launcher": pin(Path(__file__)), "source_profile": pin(Path(public.__file__)),
        "native_boundary": pin(Path(live_dev01.__file__)), "runtime_adapter": pin(Path(s4.__file__)),
        "workflow_code_sha256": s4.code_version(),
    }
    return request, limits, plan


def authorized(task, plan):
    path = approval_path(task)
    if not path.is_file():
        raise ContractError(f"{task} manifest, public mapping and single initial B turn require operator approval")
    approval = read_json(path)
    if ((approval["schema_version"], approval["kind"], approval["status"], approval["slot_id"], approval["task_id"])
            != ("1.0", "REMAINING_DEV_V2_SOURCE_EXECUTION_AUTHORIZATION", "AUTHORIZED", plan["slot_id"], task)
            or any(approval[key] != plan[key] for key in ("scope", "curator_manifest_sha256", "public_mapping"))
            or approval["plan_sha256"] != sha256_bytes(canonical_json_bytes(plan)) or not approval["authorization_evidence"]):
        raise ContractError(f"{task} authorization does not bind the proposed source")
    run_id = str(UUID(approval["preflight_run_id"]))
    path = output_dir(task) / "preflight" / run_id / "operator.json"
    raw = read_regular(path)[0]
    report = json.loads(raw)
    if (approval["preflight_sha256"] != sha256_bytes(raw) or report["plan"] != plan or report["run_id"] != run_id
            or (report["status"], report["launch_attempts"], report["synthetic_dispatches"])
            != ("MODEL_FREE_VERIFIED_AWAITING_APPROVAL", 0, 1)):
        raise ContractError(f"{task} source preflight is missing or stale")


class SourceRuntime(s4.LiveRuntime):
    def open_run(self, request, workspace):
        if (self.opened or request != self.request or workspace != self.workspace or request.task_id not in public.TASKS
                or request.policies != resolve_condition(Condition.B) or not self.safe_to_finalize()):
            raise ContractError("Unbound source workspace or policy")
        self.opened = True

    def continue_unit(self, turn, on_event):
        raise ContractError("A source grants one initial turn")


def run_source(task, *, dry_run):
    request, proposed, plan = inputs(task)
    if not dry_run:
        authorized(task, plan)
        if task == "DEV-05":
            previous = ROOT / "results/followup-dev-readiness/dev04-v2-b-source-outcome.json"
            if not previous.is_file() or read_json(previous)["slot_id"] != "source-1-DEV-04":
                raise ContractError("The scheduled DEV-04 source must be recorded before DEV-05")
    output = output_dir(task)
    store = RunStore(output / ("preflight" if dry_run else "runs") / request.run_id, request.run_id)
    claim = checked_path((store.root if dry_run else output) / CLAIM, allow_missing=True)
    if claim.exists():
        raise ContractError(f"{task} source slot already reserved")
    digest = sha256_bytes(canonical_json_bytes(plan))
    operator = {"schema_version": "1.0", "run_id": request.run_id, "plan": plan, "plan_sha256": digest,
                "launch_attempts": 0, "synthetic_dispatches": 0, "dry_run": dry_run, "status": "BLOCKED"}
    limits = Limits(**{key: proposed[key] for key in ("wall_ms", "max_turns", "max_recoveries", "max_transitions", "cleanup_reserve_ms")})

    def prepared(manager, handle, native_dispatch, unchanged):
        check = public.pilot_runner(request)
        baseline = set()

        def checked_baseline(snapshot, check_id, artifact_root, **kwargs):
            result = check(snapshot, check_id, artifact_root, **kwargs)
            if kwargs["turn_id"] is None:
                expected = "FAIL" if check_id == plan["public_mapping"]["check_id"] else "PASS"
                if (result.status, result.source_class) != (expected, "TRUSTED_RUNNER"):
                    raise ContractError(f"{task} public baseline differs from the pinned task")
                baseline.add(check_id)
            return result

        def dispatch(message, seconds, *, persist, session_id):
            if session_id is not None or not persist or not unchanged() or baseline != set(request.fixed.approved_check_ids):
                raise ContractError("Source dispatch requires both baseline checks and a fresh session")
            with claim.open("xb") as reserved:
                reserved.write(canonical_json_bytes({"run_id": request.run_id, "plan_sha256": digest,
                                                      "message_sha256": sha256_bytes(message), "synthetic": dry_run,
                                                      "reserved_at": datetime.now(timezone.utc).isoformat()}))
            if dry_run:
                operator["synthetic_dispatches"] += 1
                return synthetic_dispatch()
            return native_dispatch(message, seconds, persist=persist, session_id=session_id)

        config = s4.LIVE_CONFIG
        runtime = SourceRuntime(request, handle, store.root, config, dispatch, live_dev01._event_summary,
                                live_dev01.EVENT_TYPES, unchanged)
        result = run_prepared_experiment(request, runtime=runtime, config=config, manager=manager, handle=handle,
                                         store=store, limits=limits, check=checked_baseline,
                                         supplement_cap=proposed["supplement_cap"], baseline_checks=True, capture_checkpoint=True)
        operator.update(stop_reason=result.stop_reason, public_check_status=result.public_check_status,
                        artifact_status=result.artifact_status, turns_used=result.turns_used,
                        recoveries_reserved=result.recoveries_reserved)
        checkpoint_path = store.root / "checkpoint.json"
        if checkpoint_path.is_file() and result.artifact_status == "complete":
            raw = read_regular(checkpoint_path)[0]
            checkpoint = load_record(CheckpointRecord, raw)
            operator.update(checkpoint_sha256=sha256_bytes(raw), trigger=checkpoint.trigger_ids[0])
            try:
                mapping = public.public_entry_point(task, store, checkpoint)
            except (ValueError, SyntaxError) as error:
                operator["mapping_unavailable"] = type(error).__name__
            else:
                keys = ("check_id", "test_id", "check_definition_hash", "path", "symbol", "file_sha256")
                operator["mapping_observation"] = mapping
                operator["target_mapping_matches"] = all(mapping[key] == plan["public_mapping"][key] for key in keys)

    try:
        with s4.work_directory() as work:
            live_dev01._run(store.root, work, request, operator, execute=False, experiment=prepared)
            if any(work.iterdir()):
                raise ContractError(f"{task} workspace cleanup was not confirmed")
        if dry_run:
            if (operator["launch_attempts"], operator["synthetic_dispatches"], operator.get("trigger"),
                    operator.get("target_mapping_matches"), operator["artifact_status"]) != (0, 1, "T1", True, "complete"):
                raise ContractError(f"{task} preflight did not reproduce the public fixture")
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=public.TASKS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    result = run_source(args.task, dry_run=args.dry_run)
    print(read_json(result)["status"], result)
