"""Reproduce a local review packet for the unresolved Dev independent judgments."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from aah.domain import FrozenPatch, canonical_json_bytes, load_record
from aah.workspace import apply_frozen_patch
from benchmarks.pilot.prepare import task_directory

from .followup_pilot_analysis import ARTIFACTS, SUMMARY, analyze, read_json, read_pin, require


OUTPUT = ARTIFACTS / "dev-checkpoint-independent-review-packet.json"
SECOND_ROUND = ARTIFACTS / "dev04-dev05-second-source-judge-diagnostics.json"


def diagnostic(root, row, receipt, manifest_hash, patch_hash):
    task = row["task_id"]
    stem = task.lower().replace("-", "")
    if row["repetition"] == 1:
        path = ARTIFACTS / f"{stem}-frozen-judge-retry-diagnostic-v3.json"
        value, digest = read_json(root, path)
        require((value["task_id"], value["job_sha256"]) == (task, receipt["job_sha256"]),
                f"Last attempt and diagnosis refer to different jobs: {row['slot_id']}")
        observations = {
            "binding": "exact_job",
            "public_failure_phase": value["public_failure_phase"],
            "public_exception_type": value["public_exception_type"],
            "guest_power_down_seen": value["guest_power_down_seen"],
            "guest_verdict_count": value["guest_verdict_count"],
        }
    elif task == "DEV-03":
        path = ARTIFACTS / "dev03-second-source-judge-diagnostic.json"
        value, digest = read_json(root, path)
        require((value["slot_id"], value["run_id"], value["frozen_patch_sha256"], value["curator_manifest_sha256"],
                 value["judge_receipt"]) == (row["slot_id"], row["run_id"], patch_hash, manifest_hash,
                                            row["independent"]["receipt"]),
                f"Diagnostic identity mismatch: {row['slot_id']}")
        observations = {"binding": "exact_receipt", "evaluator_error": value["reason"],
                        "public_synthetic_replay": value["public_synthetic_replay"]}
    else:
        path = SECOND_ROUND
        value, digest = read_json(root, path)
        matches = [item for item in value["terminal_judges"]
                   if item["task_id"] == task and item["attempt"] == "second_source_judge"]
        require(len(matches) == 1, f"Expected one contextual diagnostic: {row['slot_id']}")
        item = matches[0]
        observations = {"binding": "task_and_round", "judge_failure_phase": item["judge_failure_phase"],
                        "evaluator_error": item["judge_error"], "clean_shutdown": item["clean_shutdown"]}
    return {"record": {"path": path.as_posix(), "sha256": digest}, "observations": observations}


def review_row(root, row, temp):
    source = read_pin(root, row["source_outcome"])
    report = read_pin(root, source["report"])
    task, run = row["task_id"], row["run_id"]
    patch = load_record(FrozenPatch, canonical_json_bytes({"schema_version": "1.0", **report["frozen_patch"]}))
    require((patch.run_id, patch.patch_hash) == (run, source["frozen_patch_sha256"]),
            f"Frozen patch identity mismatch: {row['slot_id']}")
    artifact_root = (root / source["report"]["path"]).parent / "artifacts"
    relative_patch = (artifact_root / patch.patch_ref).relative_to(root).as_posix()
    restored = apply_frozen_patch(task_directory(task) / "base", patch, artifact_root, temp / row["slot_id"],
                                  repo_id=task)

    receipt_ref = row["independent"]["receipt"]
    receipt = read_pin(root, receipt_ref)
    if row["repetition"] == 1:
        previous_ref = receipt["previous_attempt"]
        previous = read_pin(root, previous_ref)
        manifest_hash = source["curator_manifest_sha256"]
        require((previous["run_id"], previous["task_id"], previous["frozen_patch_sha256"],
                 previous["manifest_sha256"], previous["attempt"], receipt["manifest_sha256"], receipt["attempt"])
                == (run, task, patch.patch_hash, manifest_hash, 1, manifest_hash, 2),
                f"Archived judge attempt mismatch: {row['slot_id']}")
        old_attempts = [previous_ref, receipt_ref]
        transfer_ref = None
    else:
        transfer_ref = source["transfer"]
        transfer = read_pin(root, transfer_ref)
        manifest_hash = transfer["curator_manifest_sha256"]
        require((transfer["run_id"], transfer["task_id"], transfer["frozen_patch_sha256"], transfer["slot_id"],
                 transfer["job"]["sha256"], transfer["source_report"]) == (
                     run, task, patch.patch_hash, row["slot_id"], receipt["detail"]["job_sha256"], source["report"]),
                f"Archived judge transfer mismatch: {row['slot_id']}")
        old_attempts = [receipt_ref]
    return {
        "slot_id": row["slot_id"],
        "task_id": task,
        "run_id": run,
        "source_outcome": row["source_outcome"],
        "source_report": source["report"],
        "frozen_patch": {"path": relative_patch, "sha256": patch.patch_hash},
        "verified_replayed_snapshot_id": restored.snapshot_id,
        "curator_manifest_sha256": manifest_hash,
        "transfer": transfer_ref,
        "archived_attempts": old_attempts,
        "latest_receipt_reason": row["independent"]["reason"],
        "diagnosis": diagnostic(root, row, receipt, manifest_hash, patch.patch_hash),
        "independent_status": "UNVERIFIED",
        "review": {"disposition": None, "reviewer": None, "reviewed_at": None, "approval_ref": None},
    }


def build(root):
    analysis = analyze(root)
    summary = read_pin(root, analysis["source_summary"])
    with TemporaryDirectory(prefix="aah-dev-patch-review-") as directory:
        rows = [review_row(root, row, Path(directory)) for row in summary["slots"]
                if row["independent"]["status"] == "UNVERIFIED"]
    require(len(rows) == len(analysis["unverified"]), "Incomplete unresolved judge packet")
    return {
        "schema_version": "1.0", "kind": "DEV_INDEPENDENT_JUDGE_REVIEW_PACKET",
        "source_summary": analysis["source_summary"], "model_calls": 0, "independent_rechecks_started": 0,
        "status": "AWAITING_INDEPENDENT_REVIEW", "launchable": False, "slots": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    packet = build(root)
    raw = canonical_json_bytes(packet) + b"\n"
    output = root / OUTPUT
    if args.verify:
        require(raw == output.read_bytes(), f"Recomputed review packet differs: {OUTPUT}")
    else:
        output.write_bytes(raw)
    print(f"{'Verified' if args.verify else 'Wrote'} {OUTPUT} ({len(packet['slots'])} unresolved slots)")


if __name__ == "__main__":
    main()
