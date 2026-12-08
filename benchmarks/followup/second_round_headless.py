"""Hand approved second-round frozen patches to the protected Windows curator."""

import argparse
import base64
from datetime import datetime, timezone
import json
from time import monotonic, sleep
from uuid import UUID, uuid4

from aah.domain import ContractError, canonical_json_bytes, dump_record, sha256_bytes
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, read_regular
from evaluation.runner import EvaluationRequest

from . import second_round_legacy_judge as legacy, second_round_source as source, windows_curator


TASKS = ("DEV-03", "DEV-04", "DEV-05")


def stage(task):
    request, _, plan, _, _ = source.inputs(task)
    source.authorize(task, plan)
    root = source.output(task)
    claim = source.record(root / source.CLAIM)
    run = root / "runs" / str(UUID(claim["run_id"]))
    operator = source.record(run / "operator.json")
    if (claim["slot_id"], claim["plan_sha256"], claim["synthetic"], operator["status"], operator["plan"], operator["launch_attempts"]) != (
        plan["slot_id"], sha256_bytes(canonical_json_bytes(plan)), False, "SOURCE_RECORDED", plan, 1
    ):
        raise ContractError("The second-round source has no approved, complete frozen report")
    report_path = run / "report.json"
    report, artifact = legacy.frozen_report(task, report_path, claim["run_id"], request)
    patch = report.frozen_patch
    authorization = source.record(source.approval_path(task))
    preflight = source.record(source.ROOT / authorization["preflight"]["path"])
    boundary_raw = read_regular(windows_curator.MXC_EVIDENCE)[0]
    boundary = json.loads(boundary_raw)
    install = windows_curator.curator_root() / "status/unattended-v1-install.json"
    if (plan["runtime_profile"] != source.PROFILE or not preflight["mxc_preflight"]["passed"]
            or (boundary["status"], boundary["profile"], boundary["install_sha256"])
            != ("VERIFIED", windows_curator.MXC_PROFILE, sha256_bytes(read_regular(install)[0]))
            or not all(boundary[key] is True for key in ("receipt_read_denied", "inbox_write_denied", "workspace_write_verified"))):
        raise ContractError("The source approval does not bind the verified curator-isolated runtime")
    approval = {"schema_version": "1.0", "kind": "AAH_APPROVED_FROZEN_SLOT", "status": "AUTHORIZED",
                "slot_id": plan["slot_id"], "task_id": task, "condition": "B", "run_id": report.run_id,
                "manifest_sha256": plan["curator_manifest_sha256"], "patch_sha256": patch.patch_hash,
                "source_report_sha256": source.pin(report_path)["sha256"], "runtime_profile": windows_curator.MXC_PROFILE,
                "runtime_boundary_sha256": sha256_bytes(boundary_raw), "source_runtime_profile": plan["runtime_profile"],
                "source_approval": source.pin(source.approval_path(task)), "authorization_evidence": authorization["authorization_evidence"]}
    approval_raw = canonical_json_bytes(approval)
    evaluation = EvaluationRequest(report.run_id, task, patch.base_commit, plan["curator_manifest_sha256"], patch)
    job = canonical_json_bytes({"schema_version": "1.0", "kind": f"DEV{task[-2:]}_FROZEN_JUDGE_JOB", "mode": "AUTHORIZED_SOURCE",
                                "request": json.loads(dump_record(evaluation)), "artifact": base64.b64encode(artifact).decode("ascii"),
                                "source_authorization_sha256": sha256_bytes(approval_raw)})
    job_path, approval_path = run / "frozen-curator-job.json", run / "curator-job-approval.json"
    store_bytes(run, job_path.name, job)
    store_bytes(run, approval_path.name, approval_raw)
    transfer = {"schema_version": "1.0", "status": "FROZEN_PATCH_AND_APPROVED_MANIFEST_STAGED", "task_id": task,
                "slot_id": plan["slot_id"], "run_id": report.run_id, "job": source.pin(job_path),
                "source_approval": source.pin(source.approval_path(task)), "job_approval": source.pin(approval_path),
                "source_report": source.pin(report_path), "frozen_patch_sha256": patch.patch_hash,
                "curator_manifest_sha256": evaluation.manifest_hash, "network_adapter": "none", "host_shared_folders": 0}
    store_bytes(run, "curator-transfer.json", canonical_json_bytes(transfer))
    outcome_path = source.FIRST_ROUND / f"{source.short(task)}-second-source-outcome.json"
    if not outcome_path.exists():
        cases = {}
        for raw in (run / "checks.jsonl").read_bytes().splitlines():
            check = json.loads(raw)
            if check["source_class"] == "TRUSTED_RUNNER" and check["check_id"] in request.fixed.approved_check_ids:
                cases.setdefault("baseline" if check["turn_id"] is None else "final", {})[check["check_id"]] = check["status"]
        outcome = {"schema_version": "1.0", "kind": "DEV_SECOND_SOURCE_OUTCOME", "slot_id": plan["slot_id"], "task_id": task,
                   "condition": "B", "status": "SOURCE_RECORDED", "run_id": report.run_id, "observed_source_slots": 1,
                   "recorded_at": datetime.now(timezone.utc).isoformat(), "source_model_launches": 1,
                   "source_stop_reason": report.stop_reason, "source_turns": report.turns_used,
                   "eligible_checkpoints": int(operator["target_checkpoint_eligible"]), "recovery_branches_run": 0,
                   "elapsed_ms": report.elapsed_ms, "observed_model_tokens": report.usage_summary["observed_model_tokens"],
                   "recorded_cost_amount": None, "public_checks": cases, "independent_judgment": "STAGED",
                   "frozen_patch_sha256": patch.patch_hash, "report": source.pin(report_path), "attempt": source.pin(run / "operator.json"),
                   "transfer": source.pin(run / "curator-transfer.json"), "authorization": source.pin(source.approval_path(task))}
        store_bytes(outcome_path.parent, outcome_path.name, canonical_json_bytes(outcome))
    if source.record(outcome_path)["run_id"] != report.run_id:
        raise ContractError("An earlier outcome for this slot belongs to a different source run")
    return {"run": run, "slot": plan["slot_id"], "job": job_path, "approval": approval_path, "report": report_path,
            "evaluation": evaluation, "authorization": authorization}


def dev03_submit(bundle):
    import msvcrt

    root = windows_curator.curator_root()
    extension = source.record(root / "status/unattended-v1-dev03-extension.json")
    if (extension["status"], extension["slot_id"], extension["extension_sha256"], extension["standard_curator"]) != (
            "DEV03_UNATTENDED_EXTENSION_INSTALLED", bundle["slot"], bundle["authorization"]["curator_extension_sha256"], True):
        raise ContractError("The protected DEV-03 slot differs from its approved registration")
    receipt = root / "status/dev03-unattended-source-2-judge.json"
    job, approval = read_regular(bundle["job"])[0], read_regular(bundle["approval"])[0]
    if not receipt.is_file():
        inbox = checked_path(root / "unattended-v1-inbox")
        receipts = checked_path(root / "status/unattended-v1")
        name, identifier = bundle["slot"], str(uuid4())
        raw = canonical_json_bytes({"schema_version": "1.0", "request_id": identifier, "operation": "judge", "slot_id": name,
                                    "job_b64": base64.b64encode(job).decode("ascii"), "approval_b64": base64.b64encode(approval).decode("ascii")})
        if len(raw) > 196608:
            raise ContractError("The DEV-03 handoff exceeds the bounded operator inbox")
        lock_path = checked_path(inbox / f".{name}.publish.lock", allow_missing=True)
        with lock_path.open("a+b") as lock:
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise ContractError("The DEV-03 request is being published") from error
            windows_curator.publish_request(inbox, receipts, name, raw)

        request_path = receipts / f"{identifier}.json"
        request_hash = sha256_bytes(raw)
        until = monotonic() + 185
        while monotonic() < until:
            if request_path.is_file():
                accepted = source.record(request_path)
                if (accepted["request_id"], accepted["request_sha256"], accepted["model_calls"], accepted["curator_elevated"]) != (
                        identifier, request_hash, 0, False):
                    raise ContractError("The DEV-03 admission receipt does not match the filed request")
                if accepted["status"] not in {"ADMITTED", "ALREADY_ADMITTED"}:
                    raise ContractError(f"The curator rejected DEV-03: {accepted['detail']['reason']}")
                break
            windows_curator.invoke_when_idle()
            sleep(3)
        else:
            raise ContractError("DEV-03 did not publish its admission receipt")
    until = monotonic() + 185
    while monotonic() < until:
        if receipt.is_file():
            result = source.record(receipt)
            if result["status"] != "RUNNING":
                return result
        sleep(2)
    raise ContractError("DEV-03 did not publish a terminal independent judge receipt")


def evaluate(task):
    bundle = stage(task)
    run = bundle["run"]
    finalized = run / "curator-verdict.json"
    if finalized.is_file():
        return finalized
    if task == "DEV-03":
        result = dev03_submit(bundle)
    else:
        result = windows_curator.submit(bundle["slot"], bundle["job"], bundle["approval"], bundle["report"])
    store_bytes(run, "independent-judge-receipt.json", canonical_json_bytes(result))
    detail = result["detail"]
    evaluation = bundle["evaluation"]
    if (detail.get("job_sha256"), result["model_calls"], result["curator_elevated"]) != (source.pin(bundle["job"])["sha256"], 0, False):
        raise ContractError("The independent curator receipt is not bound to this approved patch")
    if result["status"] != "VERIFIED":
        return run / "independent-judge-receipt.json"
    verdict = detail["verdict"]
    if (not all(detail[key] is True for key in ("offline", "headless", "vault_locked", "guest_clean_shutdown"))
            or detail["host_vm_process_remaining"]
            or (verdict["run_id"], verdict["task_id"], verdict["manifest_sha256"], verdict["frozen_patch_sha256"], verdict["mode"])
            != (evaluation.run_id, task, evaluation.manifest_hash, evaluation.patch.patch_hash, "AUTHORIZED_SOURCE")):
        raise ContractError("The independent verdict is missing required identity or isolation evidence")
    store_bytes(run, finalized.name, canonical_json_bytes({"schema_version": "1.0", "slot_id": bundle["slot"],
                "verdict": verdict, "vault_lock_confirmed": True, "guest_clean_shutdown_confirmed": True,
                "model_calls": 0, "network_adapter": "none", "host_shared_folders": 0,
                "protected_receipt": source.pin(run / "independent-judge-receipt.json"),
                "transfer": source.pin(run / "curator-transfer.json")}))
    return finalized


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=TASKS)
    commands = parser.add_mutually_exclusive_group(required=True)
    commands.add_argument("--stage", action="store_true")
    commands.add_argument("--judge", action="store_true")
    args = parser.parse_args()
    print(stage(args.task)["job"] if args.stage else evaluate(args.task))
