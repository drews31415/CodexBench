"""Open the approved DEV-06 handoff in the existing offline curator guest."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from uuid import UUID

from aah.domain import ContractError, canonical_json_bytes, sha256_bytes
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, read_regular

from . import dev06_second_source as source


def inputs():
    plan = source.source_plan()
    source.authorize(plan)
    claim = source.record(source.OUTPUT / source.CLAIM)
    run = source.OUTPUT / "runs" / str(UUID(claim["run_id"]))
    transfer = source.record(run / "curator-transfer.json")
    expected = ("DEV-06", claim["run_id"], source.SLOT, plan["curator_manifest_sha256"], "none", 0)
    if (transfer["task_id"], transfer["run_id"], transfer["slot_id"], transfer["curator_manifest_sha256"],
            transfer["network_adapter"], transfer["host_shared_folders"]) != expected:
        raise ContractError("The offline transfer does not match the approved source")
    iso = checked_path(run / f"evaluate-dev06-source-2-{claim['run_id']}.iso")
    if (source.pin(iso), source.pin(run / "report.json"), source.pin(source.APPROVAL)) != (
            transfer["iso"], transfer["source_report"], transfer["source_approval"]):
        raise ContractError("The staged offline handoff differs from its recorded hashes")
    vm = checked_path(source.operator_root() / "DEV06-VM")
    return run, transfer, iso, vm


def prepare_vm(vm, run_id):
    directory = checked_path(vm / "source-2" / run_id, allow_missing=True)
    directory.mkdir(parents=True, exist_ok=True)
    image = checked_path(vm / "qemu/qemu-img.exe")
    disks = {
        "os-overlay.qcow2": (checked_path(vm / "dev06-evaluator.qcow2"), 6 * 1024**3),
        "vault-overlay.qcow2": (checked_path(vm / "curator-vault.qcow2"), 128 * 1024**2),
    }

    def info(path):
        result = subprocess.run([str(image), "info", "--output=json", str(path)], cwd=vm,
                                capture_output=True, check=True, timeout=20)
        return json.loads(result.stdout)

    for name, (backing, size) in disks.items():
        original = info(backing)
        if (original["format"], original["virtual-size"]) != ("qcow2", size):
            raise ContractError("An existing DEV-06 VM disk no longer matches its expected format or size")
        output = checked_path(directory / name, allow_missing=True)
        if not output.exists():
            subprocess.run([str(image), "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b", str(backing), str(output)],
                           cwd=vm, check=True, timeout=20)
        overlay = info(output)
        if ((overlay["format"], overlay["virtual-size"]) != ("qcow2", size)
                or Path(overlay["full-backing-filename"]).resolve() != backing):
            raise ContractError("The run-specific overlay does not reference the verified original disk")
    variables = checked_path(directory / "vars.fd", allow_missing=True)
    if not variables.exists():
        shutil.copyfile(checked_path(vm / "ovmf-vars-fixed.fd"), variables)
    return directory


def evaluate_frozen():
    run, transfer, iso, vm = inputs()
    result = run / "curator-verdict.json"
    if result.is_file():
        return result
    command = ("$already=Get-Process -Name 'qemu-system-x86_64' -ErrorAction SilentlyContinue;"
               "if ($already) { exit 1 }; exit 0")
    powershell = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    if subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", command], timeout=10).returncode:
        raise ContractError("Another curator VM is already running")
    state = prepare_vm(vm, transfer["run_id"])
    log = checked_path(state / "console.log", allow_missing=True)
    claim = checked_path(state / "curator-boot-claim.json", allow_missing=True)
    if log.exists() or claim.exists():
        raise ContractError("A prior curator boot needs reconciliation")

    def drive(path, options):
        text = path.as_posix()
        if "," in text:
            raise ContractError("An unexpected path delimiter occurs in the curator VM arguments")
        return f"file={text},{options}"

    qemu = checked_path(vm / "qemu/qemu-system-x86_64.exe")
    firmware = checked_path(vm / "qemu/share/edk2-x86_64-code.fd")
    args = [str(qemu), "-name", "AAH DEV-06 second source curator", "-machine", "q35,accel=whpx,kernel-irqchip=off",
            "-cpu", "host", "-smp", "2", "-m", "1536", "-L", str(vm / "qemu/share"), "-monitor", "none",
            "-drive", drive(firmware, "if=pflash,format=raw,unit=0,readonly=on"),
            "-drive", drive(state / "vars.fd", "if=pflash,format=raw,unit=1"),
            "-drive", drive(state / "os-overlay.qcow2", "format=qcow2,if=none,id=osdisk"),
            "-device", "virtio-blk-pci,drive=osdisk,addr=0x7,bootindex=1",
            "-drive", drive(state / "vault-overlay.qcow2", "format=qcow2,if=none,id=vaultdisk"),
            "-device", "virtio-blk-pci,drive=vaultdisk,addr=0x8,serial=dev06-eval-v2",
            "-nic", "none", "-display", "sdl", "-serial", "file:" + log.as_posix(),
            "-drive", drive(iso, "format=raw,media=cdrom,readonly=on")]
    with claim.open("xb") as reservation:
        reservation.write(canonical_json_bytes({"schema_version": "1.0", "run_id": transfer["run_id"],
                                                "iso_sha256": transfer["iso_sha256"], "network_adapter": "none"}))
    print(f"Offline curator VM: {log}", flush=True)
    with subprocess.Popen(args, cwd=vm) as guest:
        try:
            exit_code = guest.wait()
        finally:
            if guest.poll() is None:
                guest.kill()
                guest.wait()

    console = read_regular(log)[0]
    verdicts = re.findall(rb"(?m)^DEV06_FROZEN_EVAL_VERDICT=(\{[^\r\n]+\})\r?$", console)
    if exit_code != 0 or len(verdicts) != 1 or b"DEV06_FROZEN_EVAL_VAULT_LOCKED" not in console or b"reboot: Power down" not in console:
        raise ContractError("The guest did not publish a single verdict with a confirmed vault lock and shutdown")
    verdict = json.loads(verdicts[0])
    if ((verdict["run_id"], verdict["task_id"], verdict["manifest_sha256"], verdict["frozen_patch_sha256"]) != (
            transfer["run_id"], "DEV-06", transfer["curator_manifest_sha256"], transfer["patch_sha256"])
            or verdict["status"] not in {"PASS", "FAIL", "INFRA_ERROR", "NOT_EVALUABLE", "NOT_RUN"}):
        raise ContractError("The independent verdict does not match the source patch and manifest")
    store_bytes(run, result.name, canonical_json_bytes({"schema_version": "1.0", "slot_id": source.SLOT,
                "verdict": verdict, "vault_lock_confirmed": True, "guest_clean_shutdown_confirmed": True,
                "model_calls": 0, "network_adapter": "none", "host_shared_folders": 0,
                "console_sha256": sha256_bytes(console), "transfer": source.pin(run / "curator-transfer.json")}))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open", action="store_true", required=True, help="show the offline guest for its vault unlock")
    parser.parse_args()
    print(evaluate_frozen())
