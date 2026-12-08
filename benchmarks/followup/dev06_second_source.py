"""Preflight one fresh, separately authorized DEV-06 checkpoint-source slot."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from uuid import UUID

from aah.domain import ContractError, canonical_json_bytes, load_record, sha256_bytes
from aah.domain.checkpoint import CheckpointRecord, CommonEvidence
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run_prepared_experiment
from aah.workspace import read_snapshot_file
from aah.workspace.patch import store_bytes, verified_bytes
from aah.workspace.snapshot import checked_path, read_regular
from benchmarks.smoke import live_dev01, s4

from . import dev06_live_source as first, dev06_preflight, windows_curator
from .dev03_live_source import synthetic_dispatch
from .dev06_checks import ROOT, load_public_source, public_runner


SLOT = "source-2-DEV-06"
DRAFT = ROOT / "configs/followup/dev-checkpoint-pilot-draft.json"
APPROVAL = ROOT / "configs/followup/dev06-second-source-authorization.json"
OUTPUT = ROOT / "results/followup-dev06-source-2"
FIRST_ROUND = ROOT / "results/followup-dev-readiness"
PROFILE = "aah-mxc-curator-and-dev06-vault-deny-v1"
CLAIM = "second-source-claim.json"


def record(path):
    return json.loads(read_regular(path)[0])


def pin(path):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": sha256_bytes(read_regular(path)[0])}


def operator_root():
    return checked_path(Path(os.environ["LOCALAPPDATA"]) / "AAH")


def mxc_arguments(workspace, credentials, python):
    return windows_curator.isolated_mxc_arguments(workspace, credentials, python, additional_denials=(operator_root(),))


def boundary_canaries():
    return (checked_path(windows_curator.curator_root() / "status/dev04-frozen-judge-source.json"),
            checked_path(operator_root() / "DEV06-VM/prepare-curator.py"))


def source_plan():
    first.source_authorization()
    public = load_public_source(source_v2=True)
    draft = record(DRAFT)
    previous_slots = [slot for slot in draft["source_slots"] if slot["repetition"] == 1]
    if len(previous_slots) != 6 or draft["checkpoint_contract"]["second_source_slot_only_if_no_eligible_checkpoint_on_first"] is not True:
        raise ContractError("The follow-up draft does not bind the round-two eligibility rule")
    eligible = set()
    previous = []
    for slot in previous_slots:
        task = slot["task_id"]
        path = FIRST_ROUND / f"{task.lower().replace('-', '')}-v2-b-source-outcome.json"
        observed = record(path)
        if (observed["task_id"], observed["condition"], observed["observed_source_slots"], observed["source_launch_attempts"]) != (task, "B", 1, 1):
            raise ContractError("The first-round source outcomes are incomplete")
        if observed["eligible_checkpoints"] == 0:
            eligible.add(task)
        previous.append(pin(path))
    pending = next((slot for slot in draft["source_slots"] if slot["repetition"] == 2 and slot["task_id"] in eligible), None)
    if pending is None or (pending["slot_id"], pending["task_id"], pending["order_index"]) != (SLOT, "DEV-06", 6):
        raise ContractError("DEV-06 is not the first eligible second-round source")
    curator = ROOT / "configs/followup/dev06-curator-manifest-approval.json"
    curator_result = FIRST_ROUND / "dev06-v2-frozen-patch-private-verdict.json"
    receipt = record(curator_result)
    manifest = record(curator)["manifest_sha256"]
    if ((receipt["status"], receipt["verdict"]["task_id"], receipt["verdict"]["manifest_sha256"])
            != ("PRIVATE_EVALUATION_COMPLETED", "DEV-06", manifest)
            or not (receipt["vault_lock_confirmed"] is True and receipt["guest_clean_shutdown_confirmed"] is True)):
        raise ContractError("The DEV-06 curator boundary lacks a matching verified handoff")

    files = (Path(__file__), Path(first.__file__), Path(dev06_preflight.__file__), Path(windows_curator.__file__),
             Path(live_dev01.__file__), ROOT / "benchmarks/followup/dev06_checks.py", ROOT / "benchmarks/followup/dev06_worker.py",
             ROOT / "evaluation/dev06.py")
    return {"schema_version": "1.0", "slot": pending, "draft": pin(DRAFT), "first_round": previous,
            "public_binding": {"public_task_sha256": public.task_sha256, "public_draft_sha256": public.draft_sha256,
                               "base_revision": public.revision, "condition": "B"},
            "curator_manifest_sha256": manifest, "curator_approval": pin(curator), "curator_proof": pin(curator_result),
            "runtime": {"profile": PROFILE, "version": s4.LIVE_CONFIG.runtime_version, "model": s4.LIVE_CONFIG.model_id,
                        "reasoning": live_dev01.EFFORT, "environment": "Windows MXC + pinned public Docker"},
            "files": [pin(path) for path in files], "workflow_sha256": s4.code_version(),
            "scope": {"max_model_dispatches": 1, "max_source_runs": 1, "max_recovery_branches": 0,
                      "wall_ms": public.limits["wall_ms"], "native_turn_ms": public.limits["native_turn_ms"],
                      "additional_payment_krw": 0}}


def authorize(plan):
    if not APPROVAL.is_file():
        raise ContractError("The second DEV-06 source needs a separate model execution approval")
    approval = record(APPROVAL)
    if ((approval["schema_version"], approval["kind"], approval["status"], approval["slot_id"])
            != ("1.0", "DEV06_SECOND_SOURCE_AUTHORIZATION", "AUTHORIZED", SLOT)
            or approval["plan_sha256"] != sha256_bytes(canonical_json_bytes(plan))
            or approval["scope"] != plan["scope"] or approval["curator_manifest_sha256"] != plan["curator_manifest_sha256"]
            or not approval["authorization_evidence"]):
        raise ContractError("The second DEV-06 source approval differs from the proposed scope")
    run_id = str(UUID(approval["preflight_run_id"]))
    preflight = OUTPUT / "preflight" / run_id / "source-2.json"
    raw = read_regular(preflight)[0]
    result = json.loads(raw)
    if (approval["preflight_sha256"] != sha256_bytes(raw) or result["plan"] != plan or result["run_id"] != run_id
            or (result["status"], result["model_launches"], result["synthetic_dispatches"])
            != ("MODEL_FREE_VERIFIED_AWAITING_APPROVAL", 0, 1)):
        raise ContractError("The second DEV-06 source preflight is missing or stale")


def target_checkpoint(store, public):
    path = store.root / "checkpoint.json"
    if not path.is_file():
        return None
    raw = read_regular(path)[0]
    checkpoint = load_record(CheckpointRecord, raw)
    evidence = load_record(CommonEvidence, verified_bytes(store.root, "common-evidence", checkpoint.common_evidence_hash))
    candidates = []
    for check in evidence.checks:
        if ((check.turn_id, check.snapshot_id, check.source_class, check.status)
                != (checkpoint.last_turn_id, checkpoint.snapshot.snapshot_id, "TRUSTED_RUNNER", "FAIL")):
            continue
        kind = check.check_id.removeprefix("DEV-06-")
        for case in check.test_cases:
            frame = case.frame
            if (case.status != "FAIL" or case.test_id != public.task["public_checks"].get(kind) or not case.fingerprint
                    or not frame or frame.get("path") not in {"temperature.py", "unit_factors.py"}):
                continue
            source = read_snapshot_file(store.root / "artifacts", checkpoint.snapshot, frame["path"])
            if (type(frame.get("line")) is int and 1 <= frame["line"] <= len(source.splitlines())
                    and frame.get("sha256") == sha256_bytes(source)):
                candidates.append({"check_id": check.check_id, "test_id": case.test_id, "frame": frame, "fingerprint": case.fingerprint})
    trigger = checkpoint.trigger_ids[0]
    return {"sha256": sha256_bytes(raw), "trigger": trigger, "locations": candidates,
            "target_eligible": trigger in {"T1", "T2", "T3"} and bool(candidates)}


def run_source(*, dry_run):
    plan = source_plan()
    if not dry_run:
        authorize(plan)
    output = OUTPUT / ("preflight" if dry_run else "runs")
    claim = checked_path(OUTPUT / CLAIM, allow_missing=True)
    if not dry_run and claim.exists():
        raise ContractError("The second DEV-06 source is already reserved")
    canaries = boundary_canaries()
    original = tuple(read_regular(path)[0] for path in canaries)
    details = {"schema_version": "1.0", "plan": plan, "dry_run": dry_run, "synthetic_dispatches": 0,
               "model_launches": 0, "status": "BLOCKED", "checkpoint": None}
    plan_hash = sha256_bytes(canonical_json_bytes(plan))

    def prepared(request, manager, handle, store, public, identity, dispatch, unchanged):
        if (request.config_hash, request.fixed.approved_check_ids, request.policies.condition) != (
            plan["public_binding"]["public_draft_sha256"], ("DEV-06-P-FUNC", "DEV-06-P-REG"), "B"
        ) or request.repository.initial_commit != plan["public_binding"]["base_revision"]:
            raise ContractError("The prepared source request changed after authorization")
        check = public_runner(identity=identity, source_v2=True, draft_sha256=request.config_hash)
        baseline = set()

        def verified_baseline(snapshot, check_id, artifact_root, **kwargs):
            observed = check(snapshot, check_id, artifact_root, **kwargs)
            if kwargs["turn_id"] is None:
                if (observed.status, observed.source_class) != ("FAIL" if check_id.endswith("P-FUNC") else "PASS", "TRUSTED_RUNNER"):
                    raise ContractError("The public baseline differs from the approved source")
                baseline.add(check_id)
            return observed

        def reserve(message, seconds, *, persist, session_id):
            if session_id is not None or not unchanged() or not persist or baseline != set(request.fixed.approved_check_ids):
                raise ContractError("DEV-06-2 requires a fresh session and both verified public checks")
            path = store.root / CLAIM if dry_run else claim
            with path.open("xb") as file:
                file.write(canonical_json_bytes({"schema_version": "1.0", "slot_id": SLOT, "run_id": request.run_id,
                                                 "plan_sha256": plan_hash, "message_sha256": sha256_bytes(message),
                                                 "synthetic": dry_run, "reserved_at": datetime.now(timezone.utc).isoformat()}))
            if dry_run:
                details["synthetic_dispatches"] += 1
                return synthetic_dispatch()
            details["model_launches"] += 1
            return dispatch(message, seconds, persist=persist, session_id=session_id)

        config = s4.LIVE_CONFIG
        runtime = first.SourceRuntime(request, handle, store.root, config, reserve, live_dev01._event_summary,
                                      live_dev01.EVENT_TYPES, unchanged)
        limits = Limits(**{key: public.limits[key] for key in ("wall_ms", "max_turns", "max_recoveries", "max_transitions", "cleanup_reserve_ms")})
        result = run_prepared_experiment(request, runtime=runtime, config=config, manager=manager, handle=handle,
                                         store=store, limits=limits, check=verified_baseline, baseline_checks=True,
                                         supplement_cap=public.limits["supplement_cap"], capture_checkpoint=True)
        if result.artifact_status == "complete":
            details["checkpoint"] = target_checkpoint(store, public)
        return result

    operator, path = dev06_preflight._run(output, source_v2=True, prepared_source=prepared,
                                         mxc_arguments=mxc_arguments, extra_protected_paths=canaries)
    details.update(run_id=path.parent.name, operator=pin(path))
    if (operator["status"] == "SOURCE_REPORT_RECORDED" and operator["workspace_cleanup_confirmed"]
            and tuple(read_regular(path)[0] for path in canaries) == original):
        if dry_run and ((details["model_launches"], details["synthetic_dispatches"], operator["launch_attempts"]) == (0, 1, 0)
                        and details["checkpoint"] and details["checkpoint"]["target_eligible"] and details["checkpoint"]["trigger"] == "T1"):
            details["status"] = "MODEL_FREE_VERIFIED_AWAITING_APPROVAL"
        elif not dry_run and details["model_launches"] == operator["launch_attempts"] == 1:
            details["status"] = "SOURCE_RECORDED"
    store_bytes(path.parent, "source-2.json", canonical_json_bytes(details))
    return details["status"], path.parent / "source-2.json"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    status, path = run_source(dry_run=args.dry_run)
    print(status, path)
    raise SystemExit(0 if status != "BLOCKED" else 1)
