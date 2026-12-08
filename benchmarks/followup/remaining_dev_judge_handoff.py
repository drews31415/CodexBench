"""Send an approved, frozen source patch to its offline curator task."""

import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
from time import monotonic, sleep
from uuid import UUID

from aah.domain import ContractError, canonical_json_bytes, dump_record, load_record, sha256_bytes
from aah.domain.report import RunReport
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, read_regular
from evaluation.runner import EvaluationRequest

from . import remaining_dev_live_source as source
from .dev03_judge_handoff import WINDOWS_TASK


def frozen_job(task):
    _, _, plan = source.inputs(task)
    source.authorized(task, plan)
    output = source.output_dir(task)
    claim = source.read_json(output / source.CLAIM)
    run_dir = output / "runs" / str(UUID(claim["run_id"]))
    operator = source.read_json(run_dir / "operator.json")
    report = load_record(RunReport, read_regular(run_dir / "report.json")[0])
    patch = report.frozen_patch
    if (claim["synthetic"] or operator["launch_attempts"] != 1 or operator["status"] != "SOURCE_RECORDED"
            or claim["plan_sha256"] != operator["plan_sha256"] or operator["plan"] != plan
            or claim["plan_sha256"] != sha256_bytes(canonical_json_bytes(plan))
            or claim["run_id"] != report.run_id or report.condition != "B"
            or not report.evaluable or patch is None or not patch.applicable):
        raise ContractError(f"{task} does not have the approved source's frozen patch")
    artifact = read_regular(run_dir / "artifacts" / "patches" / f"{patch.patch_hash}.json")[0]
    if sha256_bytes(artifact) != patch.patch_hash:
        raise ContractError(f"{task} frozen patch content changed")
    request = EvaluationRequest(report.run_id, task, patch.base_commit, plan["curator_manifest_sha256"], patch)
    raw = canonical_json_bytes({"schema_version": "1.0", "kind": f"DEV{task[-2:]}_FROZEN_JUDGE_JOB",
                                "mode": "AUTHORIZED_SOURCE", "request": json.loads(dump_record(request)),
                                "artifact": base64.b64encode(artifact).decode("ascii"),
                                "source_authorization_sha256": sha256_bytes(read_regular(source.approval_path(task))[0])})
    return request, raw


def run(task):
    if os.name != "nt":
        raise ContractError("The protected curator is on Windows")
    request, raw = frozen_job(task)
    dev = f"dev{task[-2:]}"
    root = checked_path(Path(os.environ["ProgramData"]) / "AAH-Curator")
    gate = source.read_json(root / "status" / f"{dev}-frozen-judge-source-gate.json")
    digest = sha256_bytes(raw)
    if (gate["job_sha256"], gate["task_id"], gate["status"]) != (digest, task, "AUTHORIZED_FROZEN_JOB"):
        raise ContractError(f"{task} protected curator has no grant for this frozen job")
    receipt = checked_path(root / "status" / f"{dev}-frozen-judge-source.json", allow_missing=True)
    if not receipt.exists():
        powershell = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        launch = ("$ErrorActionPreference='Stop'; $scheduler=New-Object -ComObject 'Schedule.Service';"
                  "$scheduler.Connect(); $folder=$scheduler.GetFolder('\\');"
                  f"$null=$folder.GetTask('{WINDOWS_TASK}').RunEx($null,2,0,$null)")
        subprocess.run([str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", launch], timeout=15, check=True)
    until = monotonic() + 185
    while monotonic() < until:
        try:
            value = source.read_json(receipt) if receipt.exists() else None
        except (OSError, ValueError):
            value = None
        if value and value["status"] != "RUNNING":
            detail = value["detail"]
            if (value["status"] != "VERIFIED" or detail["job_sha256"] != digest or value["model_calls"] != 0
                    or value["curator_elevated"] or detail["host_vm_process_remaining"]
                    or not all(detail[key] is True for key in ("offline", "headless", "vault_locked", "guest_clean_shutdown"))):
                raise ContractError(f"{task} protected evaluator did not finish the bound judge job")
            verdict = detail["verdict"]
            if (verdict["run_id"], verdict["task_id"], verdict["manifest_sha256"], verdict["frozen_patch_sha256"], verdict["mode"]
                    ) != (request.run_id, request.task_id, request.manifest_hash, request.patch.patch_hash, "AUTHORIZED_SOURCE"):
                raise ContractError(f"{task} evaluator receipt belongs to a different frozen job")
            return receipt
        sleep(2)
    raise ContractError(f"{task} protected evaluator did not publish a terminal receipt")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=source.public.TASKS)
    parser.add_argument("--stage", type=Path, help="write only the frozen job for the protected curator")
    args = parser.parse_args()
    if args.stage is None:
        print(run(args.task))
    else:
        _, raw = frozen_job(args.task)
        if not 1 <= len(raw) <= 131_072:
            raise ContractError("The approved frozen artifact exceeds the isolated transfer limit")
        stage = checked_path(args.stage.resolve())
        name = f"dev{args.task[-2:]}-frozen-judge-source-job.json"
        store_bytes(stage, name, raw)
        print(sha256_bytes(raw), stage / name)
