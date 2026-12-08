"""Stage the second DEV-06 frozen patch for its approved offline curator VM."""

import argparse
import base64
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import UUID

from aah.domain import ContractError, canonical_json_bytes, dump_record, load_record, sha256_bytes
from aah.domain.report import RunReport
from aah.workspace import apply_frozen_patch
from aah.workspace.patch import store_bytes, verified_bytes
from aah.workspace.snapshot import checked_path, read_regular
from evaluation.runner import EvaluationRequest

from . import dev06_second_source as source
from .dev06_checks import TASK


GUEST_STAGE = "/var/lib/dev06-frozen-evaluation"
ORIGINAL_HANDOFF = source.FIRST_ROUND / "dev06-v2-frozen-patch-evaluation-handoff-v2.json"


def frozen_report(path, run_id):
    report = load_record(RunReport, read_regular(path)[0])
    patch = report.frozen_patch
    if (report.run_id != run_id or report.condition != "B" or not report.evaluable or report.artifact_status != "complete"
            or patch is None or not patch.applicable or patch.run_id != run_id):
        raise ContractError("Expected a complete, evaluable frozen DEV-06 B patch")
    artifacts = checked_path(path.parent / "artifacts")
    raw = verified_bytes(artifacts, "patches", patch.patch_hash)
    with TemporaryDirectory(prefix="aah-dev06-public-patch-replay-") as temporary:
        replay = apply_frozen_patch(TASK / "base", patch, artifacts, Path(temporary) / "replay", repo_id="DEV-06")
        if replay.snapshot_id != patch.snapshot_id:
            raise ContractError("The public replay differs from the frozen source snapshot")
    return patch, raw


def stage_request(request, artifact, directory):
    import pycdlib

    old = source.record(ORIGINAL_HANDOFF)
    template = source.operator_root() / "DEV06-VM/evaluate-frozen-source-v2.iso"
    orig = read_regular(template)[0]
    if (sha256_bytes(orig), old["curator_manifest_sha256"], old["synthetic_transfer_and_verdict_replay"],
            old["network_adapter"], old["host_shared_folders"], old["private_suite_exported"]) != (
            old["iso_sha256"], request.manifest_hash, "PASS", "none", 0, False):
        raise ContractError("The original read-only curator handoff differs from its approved evidence")
    patch = request.patch
    if (patch is None or not patch.applicable or patch.patch_ref != f"patches/{patch.patch_hash}.json"
            or sha256_bytes(artifact) != patch.patch_hash or patch.run_id != request.run_id):
        raise ContractError("The transfer payload differs from the frozen DEV-06 patch")

    old_image = pycdlib.PyCdlib()
    old_image.open_fp(BytesIO(orig))
    try:
        data = BytesIO()
        old_image.get_file_from_iso_fp(data, rr_path="/user-data")
    finally:
        old_image.close()
    header, payload = data.getvalue().split(b"\n", 1)
    cloud = json.loads(payload)
    request_path = f"{GUEST_STAGE}/request.json"
    old_patch_path = f"{GUEST_STAGE}/artifacts/patches/{old['frozen_patch_sha256']}.json"
    new_patch_path = f"{GUEST_STAGE}/artifacts/{patch.patch_ref}"
    judge_path = f"{GUEST_STAGE}/judge.py"
    if (header != b"#cloud-config" or {file["path"] for file in cloud["write_files"]} != {
            request_path, old_patch_path, judge_path, f"{GUEST_STAGE}/boot.sh", "/usr/local/sbin/dev06-frozen-eval-console"}
            or cloud["runcmd"] != [["sh", f"{GUEST_STAGE}/boot.sh"]]):
        raise ContractError("Unexpected executable layout in the pinned read-only curator ISO")

    request_raw = dump_record(request)
    request_sha = sha256_bytes(request_raw)
    for file in cloud["write_files"]:
        path = file["path"]
        if path == request_path:
            file["content"] = base64.b64encode(request_raw).decode("ascii")
        elif path == old_patch_path:
            file.update(path=new_patch_path, content=base64.b64encode(artifact).decode("ascii"))
        elif path == judge_path:
            judge = base64.b64decode(file["content"], validate=True).decode("utf-8")
            judge, replacements = re.subn(r"(?m)\APINNED_REQUEST_SHA256 = '[0-9a-f]{64}'$",
                                          f"PINNED_REQUEST_SHA256 = '{request_sha}'", judge)
            if replacements != 1:
                raise ContractError("The pinned judge request digest was not found")
            compile(judge, "judge.py", "exec")
            file["content"] = base64.b64encode(judge.encode("utf-8")).decode("ascii")

    meta = f"instance-id: dev06-evaluation-second-{request.run_id}\nlocal-hostname: aah-dev06-evaluator\n".encode("ascii")
    payloads = {"user-data": b"#cloud-config\n" + canonical_json_bytes(cloud) + b"\n", "meta-data": meta}
    image = pycdlib.PyCdlib()
    image.new(interchange_level=3, rock_ridge="1.09", vol_ident="CIDATA")
    for index, (name, body) in enumerate(payloads.items(), 1):
        image.add_fp(BytesIO(body), len(body), f"/SEED{index}.;1", rr_name=name)
    try:
        result = BytesIO()
        image.write_fp(result)
    finally:
        image.close()
    iso = result.getvalue()
    check = pycdlib.PyCdlib()
    check.open_fp(BytesIO(iso))
    try:
        for name, body in payloads.items():
            reopened = BytesIO()
            check.get_file_from_iso_fp(reopened, rr_path="/" + name)
            if reopened.getvalue() != body:
                raise ContractError("The written ISO differs from the verified curator handoff")
    finally:
        check.close()
    target = f"evaluate-dev06-source-2-{request.run_id}.iso"
    store_bytes(directory, target, iso)
    return directory / target, {"request_sha256": request_sha, "iso_sha256": sha256_bytes(iso),
                                "patch_sha256": patch.patch_hash, "curator_manifest_sha256": request.manifest_hash,
                                "template_sha256": old["iso_sha256"], "guest_transfer_reopened": True}


def verify_transfer():
    plan = source.source_plan()
    previous = source.record(source.FIRST_ROUND / "dev06-v2-b-source-outcome.json")
    original = checked_path(source.ROOT / previous["report"]["path"])
    if source.pin(original) != previous["report"]:
        raise ContractError("The public control differs from the first approved source")
    patch, raw = frozen_report(original, previous["run_id"])
    # A control ISO stays in a temporary directory and never opens the private vault.
    synthetic = UUID("6dd60000-b4a1-4026-8006-000000000002")
    request = EvaluationRequest(str(synthetic), "DEV-06", patch.base_commit, plan["curator_manifest_sha256"],
                                replace(patch, run_id=str(synthetic)))
    with TemporaryDirectory(prefix="aah-dev06-public-transfer-") as temporary:
        _, checks = stage_request(request, raw, Path(temporary))
    record = {"schema_version": "1.0", "task_id": "DEV-06", "slot_id": source.SLOT, "status": "PUBLIC_TRANSFER_VERIFIED",
              "synthetic_request": True, "model_calls": 0, "guest_boots": 0, "private_suite_read": False, **checks}
    path = source.FIRST_ROUND / "dev06-source-2-curator-transfer-preflight.json"
    store_bytes(path.parent, path.name, canonical_json_bytes(record))
    return path


def stage_frozen_source():
    plan = source.source_plan()
    source.authorize(plan)
    claim = source.record(source.OUTPUT / source.CLAIM)
    run = source.OUTPUT / "runs" / str(UUID(claim["run_id"]))
    recorded = source.record(run / "source-2.json")
    if (claim["slot_id"], claim["plan_sha256"], claim["synthetic"], recorded["status"], recorded["plan"], recorded["model_launches"]) != (
        source.SLOT, sha256_bytes(canonical_json_bytes(plan)), False, "SOURCE_RECORDED", plan, 1
    ):
        raise ContractError("The DEV-06 source has no authorized, complete frozen run")
    patch, raw = frozen_report(run / "report.json", claim["run_id"])
    request = EvaluationRequest(patch.run_id, "DEV-06", patch.base_commit, plan["curator_manifest_sha256"], patch)
    path, checks = stage_request(request, raw, run)
    store_bytes(run, "curator-transfer.json", canonical_json_bytes({"schema_version": "1.0", "task_id": "DEV-06",
                "slot_id": source.SLOT, "run_id": request.run_id, "status": "FROZEN_PATCH_AND_APPROVED_MANIFEST_STAGED",
                "source_report": source.pin(run / "report.json"), "source_approval": source.pin(source.APPROVAL),
                "iso": source.pin(path), "network_adapter": "none", "host_shared_folders": 0, **checks}))
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify-transfer", action="store_true")
    mode.add_argument("--stage", action="store_true")
    args = parser.parse_args()
    print(verify_transfer() if args.verify_transfer else stage_frozen_source())
