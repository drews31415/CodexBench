"""Evaluate a staged DEV-01 or DEV-02 second source in its existing offline guest."""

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

from . import second_round_legacy_judge as judge, second_round_source as source


def inputs(task):
    _, _, plan, _, _ = source.inputs(task)
    source.authorize(task, plan)
    claim = source.record(source.output(task) / source.CLAIM)
    run = source.output(task) / "runs" / str(UUID(claim["run_id"]))
    transfer = source.record(run / "curator-transfer.json")
    expected = (task, claim["run_id"], plan["slot_id"], plan["curator_manifest_sha256"], "none", 0)
    if (transfer["task_id"], transfer["run_id"], transfer["slot_id"], transfer["curator_manifest_sha256"],
            transfer["network_adapter"], transfer["host_shared_folders"]) != expected:
        raise ContractError("The isolated handoff differs from the approved source")
    iso = checked_path(run / f"evaluate-{source.short(task)}-source-2-{claim['run_id']}.iso")
    if (source.pin(iso), source.pin(run / "report.json"), source.pin(source.approval_path(task))) != (
            transfer["iso"], transfer["source_report"], transfer["source_approval"]):
        raise ContractError("The staged curator handoff differs from its recorded hashes")
    return run, transfer, iso, judge.vm_directory(task)


def prepare_vm(task, appliance, run_id):
    state = checked_path(appliance / "source-2" / run_id, allow_missing=True)
    state.mkdir(parents=True, exist_ok=True)
    image = checked_path(appliance.parent / "qemu/qemu-img.exe")
    disks = {"os-overlay.qcow2": (checked_path(appliance / "curator-os.qcow2"), 6 * 1024**3),
             "vault-overlay.qcow2": (checked_path(appliance / f"{source.short(task)}-vault.qcow2"), 128 * 1024**2)}

    def info(path):
        result = subprocess.run([str(image), "info", "--output=json", str(path)], cwd=appliance.parent,
                                capture_output=True, check=True, timeout=20)
        return json.loads(result.stdout)

    for name, (backing, size) in disks.items():
        original = info(backing)
        if (original["format"], original["virtual-size"]) != ("qcow2", size):
            raise ContractError("An existing curator disk no longer matches its expected format or size")
        output = checked_path(state / name, allow_missing=True)
        if not output.exists():
            subprocess.run([str(image), "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b", str(backing), str(output)],
                           cwd=appliance.parent, check=True, timeout=20)
        overlay = info(output)
        if ((overlay["format"], overlay["virtual-size"]) != ("qcow2", size)
                or Path(overlay["full-backing-filename"]).resolve() != backing):
            raise ContractError("The run overlay does not reference the verified original disk")
    variables = checked_path(state / "vars.fd", allow_missing=True)
    if not variables.exists():
        shutil.copyfile(checked_path(appliance / "vars.fd"), variables)
    return state


def open_guest(task):
    run, transfer, iso, appliance = inputs(task)
    output = run / "curator-verdict.json"
    if output.is_file():
        return output
    powershell = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    probe = "$running=Get-Process -Name 'qemu-system-x86_64' -ErrorAction SilentlyContinue; if ($running) { exit 1 }; exit 0"
    if subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", probe], timeout=10).returncode:
        raise ContractError("Another curator VM is already running")
    state = prepare_vm(task, appliance, transfer["run_id"])
    log = checked_path(state / "console.log", allow_missing=True)
    claim = checked_path(state / "curator-boot-claim.json", allow_missing=True)
    if claim.exists() or log.exists():
        raise ContractError("An existing curator boot needs reconciliation")

    def drive(path, options):
        text = path.as_posix()
        if "," in text:
            raise ContractError("Unexpected path delimiter in the curator VM arguments")
        return f"file={text},{options}"

    qemu = checked_path(appliance.parent / "qemu/qemu-system-x86_64.exe")
    firmware = checked_path(appliance.parent / "qemu/share/edk2-x86_64-code.fd")
    args = [str(qemu), "-name", f"AAH {task} second source curator", "-machine", "q35,accel=whpx,kernel-irqchip=off",
            "-cpu", "host", "-smp", "2", "-m", "1536", "-L", str(appliance.parent / "qemu/share"), "-monitor", "none",
            "-drive", drive(firmware, "if=pflash,format=raw,unit=0,readonly=on"),
            "-drive", drive(state / "vars.fd", "if=pflash,format=raw,unit=1"),
            "-drive", drive(state / "os-overlay.qcow2", "format=qcow2,if=none,id=osdisk"),
            "-device", "virtio-blk-pci,drive=osdisk,addr=0x7,bootindex=1",
            "-drive", drive(state / "vault-overlay.qcow2", "format=qcow2,if=none,id=vaultdisk"),
            "-device", f"virtio-blk-pci,drive=vaultdisk,addr=0x8,serial={source.short(task)}-curator-v1",
            "-nic", "none", "-display", "sdl", "-serial", "file:" + log.as_posix(),
            "-drive", drive(iso, "format=raw,media=cdrom,readonly=on")]
    with claim.open("xb") as reservation:
        reservation.write(canonical_json_bytes({"schema_version": "1.0", "task_id": task, "run_id": transfer["run_id"],
                                                "iso_sha256": transfer["iso_sha256"], "network_adapter": "none"}))
    print(f"Offline curator VM: {log}", flush=True)
    with subprocess.Popen(args, cwd=appliance.parent) as guest:
        try:
            exit_code = guest.wait()
        finally:
            if guest.poll() is None:
                guest.kill()
                guest.wait()

    console = read_regular(log)[0]
    marker = source.short(task).upper().encode("ascii") + b"_FROZEN_"
    verdicts = re.findall(rb"(?m)^" + marker + rb"VERDICT=(\{[^\r\n]+\})\r?$", console)
    if exit_code != 0 or len(verdicts) != 1 or marker + b"VAULT_LOCKED" not in console or b"reboot: Power down" not in console:
        raise ContractError("The guest did not publish a single verdict with a confirmed vault lock and shutdown")
    verdict = json.loads(verdicts[0])
    if (verdict["run_id"], verdict["task_id"], verdict["manifest_sha256"], verdict["frozen_patch_sha256"]) != (
            transfer["run_id"], task, transfer["curator_manifest_sha256"], transfer["frozen_patch_sha256"]):
        raise ContractError("The independent verdict does not match the approved patch and manifest")
    store_bytes(run, output.name, canonical_json_bytes({"schema_version": "1.0", "slot_id": transfer["slot_id"],
                "verdict": verdict, "vault_lock_confirmed": True, "guest_clean_shutdown_confirmed": True, "model_calls": 0,
                "network_adapter": "none", "host_shared_folders": 0, "console_sha256": sha256_bytes(console),
                "transfer": source.pin(run / "curator-transfer.json")}))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=judge.TASKS)
    parser.add_argument("--open", action="store_true", required=True, help="show the offline guest for its vault unlock")
    args = parser.parse_args()
    print(open_guest(args.task))
