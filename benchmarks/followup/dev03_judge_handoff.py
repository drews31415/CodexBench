"""Submit the approved DEV-03 frozen B patch to the protected Windows evaluator."""

import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile
from time import monotonic, sleep
from uuid import UUID

from aah.domain import ContractError, canonical_json_bytes, dump_record, load_record, sha256_bytes
from aah.domain.report import RunReport
from aah.workspace.snapshot import checked_path, read_regular
from evaluation.runner import EvaluationRequest

from . import dev03_live_source as source


WINDOWS_TASK = "AAH Curator DEV-03 Auto Unlock Probe"


def frozen_job():
    _, _, plan = source.inputs()
    source.authorized(plan)
    auth = read_regular(source.APPROVAL)[0]
    claim = json.loads(read_regular(source.OUTPUT / source.CLAIM)[0])
    run_dir = source.OUTPUT / "runs" / str(UUID(claim["run_id"]))
    operator = json.loads(read_regular(run_dir / "operator.json")[0])
    report = load_record(RunReport, read_regular(run_dir / "report.json")[0])
    patch = report.frozen_patch
    if (claim["synthetic"] or operator["launch_attempts"] != 1 or operator["status"] != "SOURCE_RECORDED"
            or claim["plan_sha256"] != operator["plan_sha256"]
            or claim["plan_sha256"] != sha256_bytes(canonical_json_bytes(plan))
            or claim["run_id"] != report.run_id or report.condition != "B"
            or not report.evaluable or patch is None or not patch.applicable):
        raise ContractError("The DEV-03 report does not contain the approved source's frozen patch")
    artifact = read_regular(run_dir / "artifacts" / "patches" / f"{patch.patch_hash}.json")[0]
    if sha256_bytes(artifact) != patch.patch_hash:
        raise ContractError("DEV-03 frozen patch content changed")
    request = EvaluationRequest(report.run_id, "DEV-03", patch.base_commit, plan["curator_manifest_sha256"], patch)
    raw = canonical_json_bytes({"schema_version": "1.0", "kind": "DEV03_FROZEN_JUDGE_JOB", "mode": "AUTHORIZED_SOURCE",
                                "request": json.loads(dump_record(request)), "artifact": base64.b64encode(artifact).decode("ascii"),
                                "source_authorization_sha256": sha256_bytes(auth)})
    return request, raw


def enqueue(path: Path, raw: bytes):
    if not 1 <= len(raw) <= 131_072:
        raise ContractError("The approved frozen artifact exceeds the isolated transfer limit")
    if path.exists():
        if read_regular(path)[0] != raw:
            raise ContractError("The DEV-03 source inbox already holds another job")
        return
    with NamedTemporaryFile(dir=path.parent, prefix=".dev03-", delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            temp.rename(path)
        finally:
            file.close()
            temp.unlink(missing_ok=True)


def run():
    if os.name != "nt":
        raise ContractError("The protected DEV-03 evaluator is on Windows")
    request, raw = frozen_job()
    root = checked_path(Path(os.environ["ProgramData"]) / "AAH-Curator")
    inbox = checked_path(root / "dev03-inbox")
    receipt = checked_path(root / "status/dev03-frozen-judge-source.json", allow_missing=True)
    enqueue(inbox / "source.json", raw)
    if not receipt.exists():
        powershell = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        launch = ("$ErrorActionPreference='Stop'; $scheduler=New-Object -ComObject 'Schedule.Service';"
                  "$scheduler.Connect(); $root=$scheduler.GetFolder('\\');"
                  f"$null=$root.GetTask('{WINDOWS_TASK}').RunEx($null,2,0,$null)")
        subprocess.run([str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", launch], timeout=15, check=True)
    until = monotonic() + 185
    while monotonic() < until:
        try:
            value = json.loads(read_regular(receipt)[0]) if receipt.exists() else None
        except (OSError, ValueError):
            value = None  # The protected status writer may still be replacing its record.
        if value and value["status"] != "RUNNING":
            detail = value["detail"]
            if (value["status"] != "VERIFIED" or detail["job_sha256"] != sha256_bytes(raw)
                    or not detail["offline"] or not detail["vault_locked"] or not detail["guest_clean_shutdown"]
                    or value["model_calls"] != 0 or value["curator_elevated"]):
                raise ContractError("The protected evaluator did not finish the DEV-03 job")
            verdict = detail["verdict"]
            if (verdict["run_id"], verdict["task_id"], verdict["manifest_sha256"], verdict["frozen_patch_sha256"]
                    ) != (request.run_id, request.task_id, request.manifest_hash, request.patch.patch_hash):
                raise ContractError("The evaluator receipt belongs to a different patch or manifest")
            return receipt
        sleep(2)
    raise ContractError("The protected DEV-03 evaluator did not publish a terminal receipt")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(run())
