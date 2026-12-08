"""Stage the single DEV-03 second-source profile for the existing Windows broker."""

import argparse
import json
import os
from pathlib import Path

from aah.domain import ContractError, canonical_json_bytes, load_record, sha256_bytes
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, read_regular
from evaluation.runner import EvaluationRequest

from . import second_round_source as source, windows_curator


SLOT = "source-2-DEV-03"


def once(text, before, after):
    if text.count(before) != 1:
        raise ContractError("The pinned Windows worker differs from its reviewed template")
    return text.replace(before, after)


def package(destination):
    stage = checked_path(Path(os.environ["LOCALAPPDATA"]) / "AAH/curator-admin-setup-v1")
    root = windows_curator.curator_root()
    status = root / "status"
    prior_package = stage / "unattended-install-v1"
    manifest = read_regular(prior_package / "manifest.json")[0]
    signature = json.loads(manifest)
    installed = source.record(status / "unattended-v1-install.json")
    if installed["manifest_sha256"] != sha256_bytes(manifest) or installed["permitted_slots"] != list(windows_curator.SLOTS):
        raise ContractError("Expected the previously approved Windows unattended broker")
    prior = {}
    for name in ("unattended-v1-broker.ps1", "unattended-v1-profiles.json"):
        prior[name] = read_regular(prior_package / name)[0]
        if sha256_bytes(prior[name]) != signature["assets"][name]:
            raise ContractError("A base broker asset changed after verified installation")

    previous_verdict = source.record(source.FIRST_ROUND / "dev03-v2-frozen-patch-private-verdict.json")
    previous_handoff_path = source.FIRST_ROUND / "dev03-v2-frozen-evaluation-handoff.json"
    previous_handoff = source.record(previous_handoff_path)
    previous_job = read_regular(checked_path(root / "dev03-inbox/source.json"))[0]
    job = json.loads(previous_job)
    request = load_record(EvaluationRequest, canonical_json_bytes(job["request"]))
    if (previous_verdict["handoff"] != source.pin(previous_handoff_path)
            or (previous_verdict["task_id"], previous_verdict["status"], previous_verdict["run_id"], previous_verdict["manifest_sha256"])
            != ("DEV-03", "PASS", request.run_id, request.manifest_hash)
            or previous_handoff["job_sha256"] != sha256_bytes(previous_job) or job["kind"] != "DEV03_FROZEN_JUDGE_JOB"
            or not all(previous_verdict[k] is True for k in ("headless", "vault_lock_confirmed", "guest_clean_shutdown_confirmed"))):
        raise ContractError("The archived completed DEV-03 handoff differs from its pinned job and receipt")
    proof = source.record(source.FIRST_ROUND / "dev03-v2-frozen-judge-public-proof.json")
    seed = source.record(status / "dev03-frozen-judge-install-v2.json")
    worker_path = stage / "dev03-frozen-judge-worker-v2.ps1"
    worker_raw = read_regular(worker_path)[0]
    if ((proof["status"], proof["task_id"], proof["manifest_sha256"], seed["manifest_sha256"],
         proof["host_worker_sha256"], proof["guest_seed_sha256"]) !=
            ("VERIFIED", "DEV-03", request.manifest_hash, request.manifest_hash, sha256_bytes(worker_raw), seed["seed_sha256"])
            or not all(proof[field] is True for field in ("offline", "headless", "vault_locked", "guest_clean_shutdown"))):
        raise ContractError("DEV-03 has no matching verified private-curator profile")
    profiles = json.loads(prior["unattended-v1-profiles.json"])
    if set(profiles) != set(windows_curator.SLOTS):
        raise ContractError("Unexpected existing broker profile set")
    _, _, plan, _, _ = source.inputs("DEV-03")
    if plan["slot_id"] != SLOT or plan["curator_manifest_sha256"] != request.manifest_hash:
        raise ContractError("The next DEV-03 proposal differs from the approved evaluator scope")
    profiles[SLOT] = {"task_id": "DEV-03", "appliance": "dev03", "manifest_sha256": request.manifest_hash,
                      "kind": job["kind"], "base_commit": request.base_commit,
                      "seed_sha256": proof["guest_seed_sha256"], "proof_job_sha256": proof["proof_job_sha256"]}
    worker = worker_raw.decode("ascii")
    changes = {"Join-Path $root 'dev03-inbox'": f"Join-Path $work 'vm-state/unattended-v1/{SLOT}'",
               "@('proof','source')": "@('source')", '"dev03-frozen-judge-source.json"': '"dev03-unattended-source-2-judge.json"',
               '"judge-$slot-v2"': '"dev03-unattended-judge-$slot-v1"',
               "__PROOF_SHA__": proof["proof_job_sha256"]}
    for previous, updated in changes.items():
        worker = once(worker, previous, updated)
    if worker.count("_M4N1FEST_") != 2 or worker.count("__SID__") != 1:
        raise ContractError("Unexpected protected worker identity fields")
    worker = worker.replace("_M4N1FEST_", request.manifest_hash)
    broker = prior["unattended-v1-broker.ps1"].decode("utf-8")
    broker = once(broker, "'unattended-v1-profiles.json'", "'unattended-v1-profiles-dev03.json'")
    broker = once(broker, "$slots = @('source-2-DEV-04', 'source-2-DEV-05')",
                  "$slots = @('source-2-DEV-03', 'source-2-DEV-04', 'source-2-DEV-05')")
    assets = {"dev03-unattended-judge-v1.ps1": worker.encode("ascii"),
              "unattended-v1-broker-dev03.ps1": broker.encode("utf-8"),
              "unattended-v1-profiles-dev03.json": canonical_json_bytes(profiles)}
    package_dir = checked_path(destination.absolute(), allow_missing=True)
    for name, raw in assets.items():
        store_bytes(package_dir, name, raw)
    details = {"schema_version": "1.0", "slot_id": SLOT, "base_install_sha256": sha256_bytes(manifest),
               "source_plan_sha256": sha256_bytes(canonical_json_bytes(plan)), "host_public_proof_sha256": proof["protected_receipt_sha256"],
               "assets": {name: sha256_bytes(raw) for name, raw in assets.items()}, "model_calls": 0}
    store_bytes(package_dir, "extension.json", canonical_json_bytes(details))
    return package_dir / "extension.json"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    print(package(parser.parse_args().destination))
