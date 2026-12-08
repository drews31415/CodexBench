"""Stage sealed DEV-01 and DEV-02 second-source patches for their offline guests."""

import argparse
import base64
from dataclasses import replace
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid5, NAMESPACE_URL

from aah.domain import ContractError, canonical_json_bytes, dump_record, load_record, sha256_bytes
from aah.domain.report import RunReport
from aah.workspace import apply_frozen_patch
from aah.workspace.patch import store_bytes, verified_bytes
from aah.workspace.snapshot import checked_path, read_regular
from evaluation.runner import EvaluationRequest

from . import second_round_source as source
from .dev06_second_source import operator_root


TASKS = ("DEV-01", "DEV-02")


def vm_directory(task):
    return checked_path(operator_root() / "DEV06-VM" / f"{source.short(task)}-private-curator")


def frozen_report(task, path, run_id, request):
    report = load_record(RunReport, read_regular(path)[0])
    patch = report.frozen_patch
    if (report.run_id != run_id or report.condition != "B" or not report.evaluable or report.artifact_status != "complete"
            or patch is None or not patch.applicable or patch.run_id != run_id
            or patch.base_commit != request.repository.initial_commit):
        raise ContractError(f"{task} source lacks an evaluable, approved frozen patch")
    artifacts = checked_path(path.parent / "artifacts")
    raw = verified_bytes(artifacts, "patches", patch.patch_hash)
    with TemporaryDirectory(prefix="aah-public-patch-replay-") as temporary:
        replay = apply_frozen_patch(request.repository.source_path, patch, artifacts, Path(temporary) / "replay", repo_id=task)
        if replay.snapshot_id != patch.snapshot_id:
            raise ContractError("The public replay differs from the frozen source snapshot")
    return report, raw


def scoped_template(task, manifest):
    dev = source.short(task)
    handoff_path = source.FIRST_ROUND / f"{dev}-v2-frozen-evaluation-handoff.json"
    receipt_path = source.FIRST_ROUND / f"{dev}-v2-frozen-patch-private-verdict.json"
    handoff, receipt = source.record(handoff_path), source.record(receipt_path)
    if (receipt["task_id"], receipt["status"], receipt["manifest_sha256"], receipt["handoff"],
        receipt["vault_lock_confirmed"], receipt["guest_clean_shutdown_confirmed"]) != (
        task, "PASS", manifest, source.pin(handoff_path), True, True
    ) or (handoff["curator_manifest_sha256"], handoff["network_adapter"], handoff["host_shared_folders"], handoff["private_suite_exported"]) != (
        manifest, "none", 0, False
    ):
        raise ContractError(f"{task} approved offline handoff or evaluation evidence differs")
    template = checked_path(vm_directory(task) / "evaluate-frozen-source.iso")
    raw = read_regular(template)[0]
    if sha256_bytes(raw) != handoff["iso_sha256"]:
        raise ContractError(f"{task} original read-only handoff differs from its recorded hash")
    return handoff, receipt, raw


def write_iso(task, request, artifact, directory):
    import pycdlib

    handoff, receipt, template = scoped_template(task, request.manifest_hash)
    patch = request.patch
    if (patch is None or not patch.applicable or patch.patch_ref != f"patches/{patch.patch_hash}.json"
            or sha256_bytes(artifact) != patch.patch_hash or patch.run_id != request.run_id):
        raise ContractError("The curator handoff differs from the frozen public patch")
    dev = source.short(task)
    stage = f"/var/lib/{dev}-frozen-{receipt['run_id']}"
    request_path = stage + "/request.json"
    old_patch = f"{stage}/artifacts/patches/{handoff['frozen_patch_sha256']}.json"
    judge_path = stage + "/judge.py"
    original = pycdlib.PyCdlib()
    original.open_fp(BytesIO(template))
    try:
        raw = BytesIO()
        original.get_file_from_iso_fp(raw, rr_path="/user-data")
    finally:
        original.close()
    prefix, original_cloud = raw.getvalue().split(b"\n", 1)
    cloud = json.loads(original_cloud)
    if (prefix != b"#cloud-config" or {entry["path"] for entry in cloud["write_files"]} != {
        request_path, old_patch, judge_path, stage + "/boot.sh", f"/usr/local/sbin/{dev}-frozen-console"
    } or cloud["runcmd"] != [["sh", stage + "/boot.sh"]]):
        raise ContractError("Unexpected pinned guest executable layout")

    request_raw = dump_record(request)
    request_sha = sha256_bytes(request_raw)
    for entry in cloud["write_files"]:
        if entry["encoding"] != "b64":
            raise ContractError("Unexpected pinned guest file encoding")
        if entry["path"] == request_path:
            entry["content"] = base64.b64encode(request_raw).decode("ascii")
        elif entry["path"] == old_patch:
            entry.update(path=f"{stage}/artifacts/{patch.patch_ref}", content=base64.b64encode(artifact).decode("ascii"))
        elif entry["path"] == judge_path:
            judge = base64.b64decode(entry["content"], validate=True).decode("utf-8")
            previous = f"REQUEST_SHA = '{handoff['request_sha256']}'\n"
            if not judge.startswith(previous):
                raise ContractError("The pinned guest judge does not match the first handoff request")
            judge = f"REQUEST_SHA = '{request_sha}'\n" + judge[len(previous):]
            compile(judge, "judge.py", "exec")
            entry["content"] = base64.b64encode(judge.encode("utf-8")).decode("ascii")

    payloads = {"user-data": b"#cloud-config\n" + canonical_json_bytes(cloud) + b"\n",
                "meta-data": f"instance-id: {dev}-frozen-source-2-{request.run_id}\nlocal-hostname: aah-{dev}-curator\n".encode("ascii")}
    image = pycdlib.PyCdlib()
    image.new(interchange_level=3, rock_ridge="1.09", vol_ident="CIDATA")
    try:
        for index, (name, body) in enumerate(payloads.items(), 1):
            image.add_fp(BytesIO(body), len(body), f"/SEED{index}.;1", rr_name=name)
        output = BytesIO()
        image.write_fp(output)
    finally:
        image.close()
    iso = output.getvalue()
    check = pycdlib.PyCdlib()
    check.open_fp(BytesIO(iso))
    try:
        for name, body in payloads.items():
            reopened = BytesIO()
            check.get_file_from_iso_fp(reopened, rr_path="/" + name)
            if reopened.getvalue() != body:
                raise ContractError("The new read-only ISO differs from the fixed curator payload")
    finally:
        check.close()
    filename = f"evaluate-{dev}-source-2-{request.run_id}.iso"
    store_bytes(directory, filename, iso)
    return directory / filename, {"request_sha256": request_sha, "iso_sha256": sha256_bytes(iso),
                                 "frozen_patch_sha256": patch.patch_hash, "curator_manifest_sha256": request.manifest_hash,
                                 "previous_iso_sha256": handoff["iso_sha256"], "guest_transfer_reopened": True}


def verify_transfer(task):
    request, _, plan, _, _ = source.inputs(task)
    first = source.record(source.FIRST_ROUND / f"{source.short(task)}-v2-b-source-outcome.json")
    path = checked_path(source.ROOT / first["report"]["path"])
    if source.pin(path) != first["report"]:
        raise ContractError("The public replay does not match the first approved source")
    report, artifact = frozen_report(task, path, first["run_id"], request)
    synthetic_id = str(uuid5(NAMESPACE_URL, f"aah/public-curator-transfer/source-2/{task}"))
    request = EvaluationRequest(synthetic_id, task, report.frozen_patch.base_commit, plan["curator_manifest_sha256"],
                                replace(report.frozen_patch, run_id=synthetic_id))
    with TemporaryDirectory(prefix="aah-legacy-public-transfer-") as temporary:
        _, metadata = write_iso(task, request, artifact, Path(temporary))
    receipt = {"schema_version": "1.0", "task_id": task, "slot_id": plan["slot_id"], "status": "PUBLIC_TRANSFER_VERIFIED",
               "synthetic_request": True, "model_calls": 0, "guest_boots": 0, "private_suite_read": False, **metadata}
    result = source.FIRST_ROUND / f"{source.short(task)}-source-2-curator-transfer-preflight.json"
    store_bytes(result.parent, result.name, canonical_json_bytes(receipt))
    return result


def stage_source(task):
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
    report, artifact = frozen_report(task, run / "report.json", claim["run_id"], request)
    transfer_path = run / "curator-transfer.json"
    if transfer_path.is_file():
        transfer = source.record(transfer_path)
        path = checked_path(run / f"evaluate-{source.short(task)}-source-2-{report.run_id}.iso")
        if ((transfer["iso"], transfer["source_report"], transfer["source_approval"], transfer["frozen_patch_sha256"]) != (
                source.pin(path), source.pin(run / "report.json"), source.pin(source.approval_path(task)), report.frozen_patch.patch_hash)):
            raise ContractError("The existing staged transfer differs from the approved source")
        return path

    evaluation = EvaluationRequest(report.run_id, task, request.repository.initial_commit, plan["curator_manifest_sha256"], report.frozen_patch)
    path, metadata = write_iso(task, evaluation, artifact, run)
    transfer = {"schema_version": "1.0", "task_id": task, "slot_id": plan["slot_id"], "run_id": report.run_id,
                "status": "FROZEN_PATCH_AND_APPROVED_MANIFEST_STAGED", "source_report": source.pin(run / "report.json"),
                "source_approval": source.pin(source.approval_path(task)), "iso": source.pin(path), "network_adapter": "none",
                "host_shared_folders": 0, **metadata}
    store_bytes(run, transfer_path.name, canonical_json_bytes(transfer))
    cases = {}
    for raw in (run / "checks.jsonl").read_bytes().splitlines():
        case = json.loads(raw)
        if case["source_class"] == "TRUSTED_RUNNER" and case["check_id"] in request.fixed.approved_check_ids:
            cases.setdefault("baseline" if case["turn_id"] is None else "final", {})[case["check_id"]] = case["status"]
    outcome = {"schema_version": "1.0", "kind": "DEV_SECOND_SOURCE_OUTCOME", "slot_id": plan["slot_id"], "task_id": task,
               "condition": "B", "status": "SOURCE_RECORDED", "run_id": report.run_id,
               "recorded_at": datetime.now(timezone.utc).isoformat(), "observed_source_slots": 1, "source_model_launches": 1,
               "source_stop_reason": report.stop_reason, "source_turns": report.turns_used, "eligible_checkpoints": int(operator["target_checkpoint_eligible"]),
               "recovery_branches_run": 0, "elapsed_ms": report.elapsed_ms, "observed_model_tokens": report.usage_summary["observed_model_tokens"],
               "recorded_cost_amount": None, "frozen_patch_sha256": report.frozen_patch.patch_hash, "independent_judgment": "STAGED",
               "public_checks": cases, "report": source.pin(run / "report.json"), "attempt": source.pin(run / "operator.json"),
               "transfer": source.pin(transfer_path), "authorization": source.pin(source.approval_path(task))}
    store_bytes(source.FIRST_ROUND, f"{source.short(task)}-second-source-outcome.json", canonical_json_bytes(outcome))
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=TASKS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify-transfer", action="store_true")
    mode.add_argument("--stage", action="store_true")
    args = parser.parse_args()
    print(verify_transfer(args.task) if args.verify_transfer else stage_source(args.task))
