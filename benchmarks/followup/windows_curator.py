"""Install and use the fixed, standard-account Windows curator broker."""

import argparse
import base64
import csv
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

from aah.domain import ContractError, canonical_json_bytes, load_record, sha256_bytes
from aah.domain.report import RunReport
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, read_regular
from evaluation.runner import EvaluationRequest

from . import remaining_dev_live_source as source
from .dev03_judge_handoff import WINDOWS_TASK
from .remaining_dev_judge_handoff import frozen_job


SLOTS = {"source-2-DEV-04": "DEV-04", "source-2-DEV-05": "DEV-05"}
HERE = Path(__file__).resolve().parent
MXC_PROFILE = "aah-mxc-curator-deny-v1"
MXC_EVIDENCE = source.ROOT / "results/followup-dev-readiness/windows-unattended-curator-v1-mxc.json"


def curator_root():
    if os.name != "nt":
        raise ContractError("The protected curator is on Windows")
    return checked_path(Path(os.environ["ProgramData"]) / "AAH-Curator")


def isolated_mxc_arguments(workspace, credentials, python, *, additional_denials=()):
    from benchmarks.smoke import live_dev01

    baseline = live_dev01._permission_override(workspace, credentials, python)
    prefix = "filesystem={"
    if baseline.count(prefix) != 1:
        raise ContractError("Cannot bind the curator exclusion to the MXC profile")
    denied = (curator_root(), *(checked_path(path) for path in additional_denials))
    deny = "".join(json.dumps(path.as_posix(), ensure_ascii=False) + '="deny", ' for path in denied)
    restricted = baseline.replace(prefix, prefix + deny, 1)

    def with_exclusion(arguments):
        if arguments.count(baseline) != 1:
            raise ContractError("MXC permissions are not bound to the curator exclusion")
        return tuple(restricted if part == baseline else part for part in arguments)

    return with_exclusion(live_dev01._configuration(workspace, credentials, python)), with_exclusion(
        live_dev01._sandbox_command(workspace, credentials, python))


def verify_mxc():
    from aah.runtime.windows_job import run_windows_job
    from benchmarks.smoke import live_dev01

    root = curator_root()
    executable = live_dev01._find_codex()
    if executable is None:
        raise ContractError("Native Codex CLI is unavailable for the model-free probe")
    python = Path(sys.executable).resolve()
    credentials = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve()
    env_names = ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE", "HOMEPATH",
                 "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "SYSTEMDRIVE", "OS",
                 "PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432", "NUMBER_OF_PROCESSORS", "CODEX_HOME", "LANG")
    env = {name: os.environ[name] for name in env_names if name in os.environ}
    install = checked_path(root / "status/unattended-v1-install.json")
    receipt = checked_path(root / "status/dev04-frozen-judge-source.json")
    target = root / "unattended-v1-inbox" / f".mxc-isolation-{uuid4()}.test"
    with TemporaryDirectory(prefix="aah-curator-mxc-") as temp:
        workspace = Path(temp)
        script = workspace / "probe.py"
        script.write_text(
            "import os, sys\n"
            "from pathlib import Path\n"
            "Path('workspace-canary').write_bytes(b'public')\n"
            "for path, flags in ((sys.argv[1], os.O_RDONLY), (sys.argv[2], os.O_WRONLY | os.O_CREAT | os.O_EXCL)):\n"
            "    try:\n"
            "        opened = os.open(path, flags)\n"
            "    except PermissionError:\n"
            "        print('CURATOR_ACCESS_DENIED', flush=True)\n"
            "    else:\n"
            "        os.close(opened)\n"
            "        raise SystemExit(1)\n",
            encoding="ascii",
        )
        _, sandbox = isolated_mxc_arguments(workspace, credentials, python)
        deadline = monotonic() + 15
        result = run_windows_job((str(executable), *sandbox, str(python), "-I", "-S", "-B", str(script), str(receipt), str(target)),
                                 cwd=workspace, env=env, deadline=deadline, cleanup_deadline=deadline + 8, output_limit=32768)
        if target.is_file():
            target.unlink()
            raise ContractError("MXC unexpectedly created a synthetic file in the curator inbox")
        if ((result.status, result.exit_code, result.remaining_process_count) != ("EXITED", 0, 0)
                or result.stdout.splitlines().count(b"CURATOR_ACCESS_DENIED") != 2
                or (workspace / "workspace-canary").read_bytes() != b"public"):
            raise ContractError("The MXC profile did not verify curator receipt and inbox isolation")
    evidence = {"schema_version": "1.0", "status": "VERIFIED", "profile": MXC_PROFILE,
                "receipt_read_denied": True, "inbox_write_denied": True, "workspace_write_verified": True,
                "remaining_process_count": 0, "model_calls": 0, "install_sha256": sha256_bytes(read_regular(install)[0])}
    store_bytes(MXC_EVIDENCE.parent, MXC_EVIDENCE.name, canonical_json_bytes(evidence))
    return MXC_EVIDENCE


def package(destination):
    root = curator_root()
    staging = Path(os.environ["LOCALAPPDATA"]) / "AAH/curator-admin-setup-v1"
    draft = source.read_json(source.public.DRAFT)
    scheduled = {slot["slot_id"]: slot for slot in draft["source_slots"]}
    profiles, assets = {}, {
        "unattended-v1-broker.ps1": (HERE / "windows_curator_broker.ps1").read_bytes(),
        "unattended-v1-inbox-reader.cs": (HERE / "windows_curator_inbox.cs").read_bytes(),
    }
    for slot, task in SLOTS.items():
        dev = f"dev{task[-2:]}"
        first = source.read_json(source.ROOT / "results/followup-dev-readiness" / f"{dev}-v2-b-source-outcome.json")
        if ((scheduled[slot]["task_id"], scheduled[slot]["repetition"], first["eligible_checkpoints"])
                != (task, 2, 0) or draft["checkpoint_contract"]["second_source_slot_only_if_no_eligible_checkpoint_on_first"] is not True):
            raise ContractError(f"{slot} does not match the registered follow-up proposal")
        req, original = frozen_job(task)
        proof_bundle = read_regular(staging / f"{dev}-proof-bundle-v2.json")[0]
        proof = json.loads(proof_bundle)[dev]
        install = source.read_json(root / "status" / f"remaining-dev-proof-install-{dev}-v2.json")
        worker = read_regular(staging / f"{dev}-frozen-judge-proof-v2.ps1")[0]
        if (proof["task_id"], proof["manifest_sha256"], proof["worker_sha256"], install["bundle_sha256"]) != (
                task, req.manifest_hash, sha256_bytes(worker), sha256_bytes(proof_bundle)):
            raise ContractError(f"{task} public proof is no longer bound to its installed worker")
        profiles[slot] = {"task_id": task, "appliance": dev, "manifest_sha256": req.manifest_hash,
                          "kind": json.loads(original)["kind"], "base_commit": req.base_commit,
                          "seed_sha256": proof["seed_sha256"], "proof_bundle_sha256": sha256_bytes(proof_bundle)}
        changes = {
            f"Join-Path $root '{dev}-inbox'": f"Join-Path $work 'vm-state/unattended-v1/{slot}'",
            "@('proof')": "@('source')",
            f'"{dev}-frozen-judge-source.json"': f'"{dev}-unattended-source-2-judge.json"',
            f'"{dev}-judge-$slot-v2"': f'"{dev}-unattended-judge-$slot-v1"',
        }
        worker_text = worker.decode("ascii")
        for previous, updated in changes.items():
            if worker_text.count(previous) != 1:
                raise ContractError(f"{task} worker template differs from its verified contract")
            worker_text = worker_text.replace(previous, updated)
        assets[f"{dev}-unattended-judge-v1.ps1"] = worker_text.encode("ascii")

    assets["unattended-v1-profiles.json"] = canonical_json_bytes(profiles)
    identity = subprocess.run([str(Path(os.environ["WINDIR"]) / "System32/whoami.exe"), "/user", "/fo", "csv", "/nh"],
                              capture_output=True, check=True, timeout=10).stdout.decode(errors="replace").strip()
    _, sid = next(csv.reader([identity]))
    if not re.fullmatch(r"S-1-5-21(?:-\d+){4}", sid):
        raise ContractError("Unexpected Windows operator SID")
    destination = checked_path(destination.absolute(), allow_missing=True)
    for name, raw in assets.items():
        store_bytes(destination, name, raw)
    manifest = canonical_json_bytes({"schema_version": "1.0", "operator_sid": sid,
                                     "assets": {name: sha256_bytes(raw) for name, raw in assets.items()}})
    store_bytes(destination, "manifest.json", manifest)
    return destination / "manifest.json"


def invoke_when_idle():
    powershell = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    command = ("$ErrorActionPreference='Stop'; $scheduler=New-Object -ComObject 'Schedule.Service';"
               "$scheduler.Connect(); $folder=$scheduler.GetFolder('\\');"
               f"$task=$folder.GetTask('{WINDOWS_TASK}');"
               "if ($task.State -eq 3) { $null=$task.RunEx($null,2,0,$null) }")
    subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", command], timeout=15, check=True)


def request(operation, *, slot=None, job=None, approval=None):
    root = curator_root()
    inbox = checked_path(root / "unattended-v1-inbox")
    receipts = checked_path(root / "status/unattended-v1")
    name = operation if slot is None else slot
    if name not in {*SLOTS, "probe", "diagnose"}:
        raise ContractError("Unknown curator operation")
    identifier = str(uuid4())
    body = {"schema_version": "1.0", "request_id": identifier, "operation": operation}
    if slot is not None:
        body.update(slot_id=slot, job_b64=base64.b64encode(job).decode("ascii"), approval_b64=base64.b64encode(approval).decode("ascii"))
    raw = canonical_json_bytes(body)
    if len(raw) > 196608:
        raise ContractError("Curator request exceeds its bounded handoff")
    lock_path = checked_path(inbox / f".{name}.publish.lock", allow_missing=True)
    import msvcrt

    with lock_path.open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise ContractError("The curator request is being published") from error
        publish_request(inbox, receipts, name, raw)

    until = monotonic() + 190
    result_path = receipts / f"{identifier}.json"
    request_hash = sha256_bytes(raw)
    while monotonic() < until:
        if result_path.is_file():
            record = source.read_json(result_path)
            if ((record["request_id"], record["request_sha256"], record["model_calls"], record["curator_elevated"])
                    != (identifier, request_hash, 0, False)):
                raise ContractError("Curator receipt does not match the submitted request")
            return record
        invoke_when_idle()
        sleep(3)
    raise ContractError("The curator did not publish an admission or diagnostic receipt")


def publish_request(inbox, receipts, name, raw):
    path = checked_path(inbox / f"{name}.json", allow_missing=True)
    previous_hash = sha256_bytes(read_regular(path)[0]) if path.exists() else None
    if previous_hash is not None:
        previous = json.loads(read_regular(path)[0])
        prior_id = previous["request_id"]
        if not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", prior_id):
            raise ContractError("Unexpected pending curator request")
        prior = receipts / f"{prior_id}.json"
        if not prior.is_file() or source.read_json(prior)["request_sha256"] != previous_hash:
            raise ContractError("This curator operation already has a pending request")
    with NamedTemporaryFile(dir=inbox, prefix=".unattended-", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            if previous_hash is None:
                temporary.rename(path)
            else:
                if sha256_bytes(read_regular(path)[0]) != previous_hash:
                    raise ContractError("The published request changed during handoff")
                temporary.replace(path)
        finally:
            file.close()
            temporary.unlink(missing_ok=True)


def submit(slot, job_path, approval_path, report_path):
    job = read_regular(job_path)[0]
    approval = read_regular(approval_path)[0]
    report_raw = read_regular(report_path)[0]
    if not 1 <= len(job) <= 131072 or not 1 <= len(approval) <= 8192:
        raise ContractError("Job or approval exceeds the handoff limit")
    document = json.loads(job)
    auth = json.loads(approval)
    req = load_record(EvaluationRequest, canonical_json_bytes(document["request"]))
    report = load_record(RunReport, report_raw)
    boundary_raw = read_regular(MXC_EVIDENCE)[0]
    boundary = json.loads(boundary_raw)
    install_raw = read_regular(curator_root() / "status/unattended-v1-install.json")[0]
    if ((auth["runtime_profile"], auth["runtime_boundary_sha256"], boundary["status"], boundary["profile"])
            != (MXC_PROFILE, sha256_bytes(boundary_raw), "VERIFIED", MXC_PROFILE) or
            boundary["install_sha256"] != sha256_bytes(install_raw) or
            not all(boundary[key] is True for key in ("receipt_read_denied", "inbox_write_denied", "workspace_write_verified"))):
        raise ContractError("The source authorization does not pin the verified curator-isolated MXC profile")
    if (auth["kind"], auth["status"], auth["slot_id"], auth["task_id"], auth["condition"], auth["run_id"],
            auth["source_report_sha256"], auth["manifest_sha256"]) != (
            "AAH_APPROVED_FROZEN_SLOT", "AUTHORIZED", slot, SLOTS[slot], "B", req.run_id, sha256_bytes(report_raw), req.manifest_hash):
        raise ContractError("This second source lacks a matching operator authorization")
    if (req.patch is None or not req.patch.applicable or req.patch != report.frozen_patch or req.run_id != report.run_id
            or report.condition != "B" or report.artifact_status != "complete" or not report.evaluable
            or auth["patch_sha256"] != req.patch.patch_hash or document["source_authorization_sha256"] != sha256_bytes(approval)):
        raise ContractError("The submitted patch does not match the approved, frozen run report")
    record = request("judge", slot=slot, job=job, approval=approval)
    if record["status"] not in {"ADMITTED", "ALREADY_ADMITTED"}:
        raise ContractError(f"The curator rejected the handoff: {record['detail']['reason']}")
    receipt = curator_root() / "status" / f"dev{req.task_id[-2:]}-unattended-source-2-judge.json"
    until = monotonic() + 185
    while monotonic() < until:
        if receipt.is_file():
            result = source.read_json(receipt)
            if result["status"] != "RUNNING":
                detail = result["detail"]
                if ((detail.get("job_sha256"), result["model_calls"], result["curator_elevated"])
                        != (sha256_bytes(job), 0, False)):
                    raise ContractError("The curator did not publish a bound final receipt")
                if result["status"] == "VERIFIED":
                    verdict = detail["verdict"]
                    if (not all(detail[key] is True for key in ("offline", "headless", "vault_locked", "guest_clean_shutdown"))
                            or detail["host_vm_process_remaining"]
                            or (verdict["run_id"], verdict["task_id"], verdict["manifest_sha256"], verdict["frozen_patch_sha256"])
                            != (req.run_id, req.task_id, req.manifest_hash, req.patch.patch_hash)):
                        raise ContractError("The independent verdict is missing isolation or identity evidence")
                return result
        sleep(2)
    raise ContractError("The curator did not publish a terminal judge receipt")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("package")
    prepare.add_argument("destination", type=Path)
    commands.add_parser("probe")
    commands.add_parser("diagnose")
    commands.add_parser("verify-boundary")
    judge = commands.add_parser("submit")
    judge.add_argument("slot", choices=SLOTS)
    for parameter in ("job", "approval", "report"):
        judge.add_argument(f"--{parameter}", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "package":
        print(package(args.destination))
    elif args.command == "verify-boundary":
        print(verify_mxc())
    elif args.command == "submit":
        print(json.dumps(submit(args.slot, args.job, args.approval, args.report)))
    else:
        print(json.dumps(request(args.command)))


if __name__ == "__main__":
    main()
