"""Recompute descriptive Dev checkpoint pilot results from pinned local records."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


ARTIFACTS = Path("results/followup-dev-readiness")
SUMMARY = ARTIFACTS / "dev-checkpoint-pilot-source-summary.json"
OUTPUT = ARTIFACTS / "dev-checkpoint-pilot-analysis.json"
IDENTITY_FIELDS = ("order_index", "slot_id", "task_id", "repetition")
STATUSES = ("PASS", "FAIL", "UNVERIFIED")


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read_json(root, path, digest=None):
    path = (root / path).resolve()
    require(path.is_relative_to(root), f"Artifact outside the repository: {path}")
    raw = path.read_bytes()
    actual = sha256(raw).hexdigest()
    require(digest is None or actual == digest, f"SHA-256 mismatch: {path}")
    value = json.loads(raw.decode("utf-8-sig"))
    require(value["schema_version"] == "1.0", f"Unsupported schema: {path}")
    return value, actual


def read_pin(root, pin):
    require(isinstance(pin["sha256"], str) and len(pin["sha256"]) == 64, "Missing SHA-256 pin")
    return read_json(root, pin["path"], pin["sha256"])[0]


def verify_source(root, row, planned_condition):
    source = read_pin(root, row["source_outcome"])
    report = read_pin(root, source["report"])
    slot_id = row["slot_id"]
    require(source.get("slot_id", slot_id) == slot_id, f"Source slot mismatch: {slot_id}")
    require(source["task_id"] == row["task_id"] and source["run_id"] == row["run_id"]
            == report["run_id"], f"Source identity mismatch: {slot_id}")
    require(source["condition"] == report["condition"] == row["condition"] == planned_condition,
            f"Source condition mismatch: {slot_id}")
    for source_key, row_key in (
        ("eligible_checkpoints", "eligible_checkpoints"),
        ("recovery_branches_run", "recovery_branches_run"),
        ("recorded_cost_amount", "recorded_cost_amount"),
    ):
        require(source[source_key] == row[row_key], f"{row_key} mismatch: {slot_id}")
    launches = source.get("source_model_launches", source.get("source_launch_attempts"))
    require(launches == row["source_model_launches"] == 1, f"Source launch count mismatch: {slot_id}")
    require(
        (
            report["stop_reason"], report["public_check_status"], report["elapsed_ms"],
            report["usage_summary"]["observed_model_tokens"], report["frozen_patch"]["patch_hash"],
        ) == (
            row["source_stop_reason"], row["public_check_status"], row["workflow_elapsed_ms"],
            row["observed_model_tokens"], source["frozen_patch_sha256"],
        ),
        f"Workflow report mismatch: {slot_id}",
    )
    return source


def verify_judge(root, row, source):
    independent = row["independent"]
    ref = independent["receipt"]
    receipt = read_pin(root, ref)
    verdict = receipt.get("verdict", receipt)
    status = independent["status"]
    slot_id = row["slot_id"]
    require(status in STATUSES and verdict["status"] == status, f"Judge status mismatch: {slot_id}")
    if status == "UNVERIFIED":
        detail = receipt.get("detail", receipt)
        require(detail["reason"] == independent["reason"], f"Judge reason mismatch: {slot_id}")
        if "run_id" not in receipt:
            require(Path(ref["path"]).parent.name == row["run_id"] and receipt["slot"] == "source",
                    f"Judge receipt directory mismatch: {slot_id}")
            return
    else:
        require(receipt["vault_lock_confirmed"] and receipt["guest_clean_shutdown_confirmed"],
                f"Missing judge completion markers: {slot_id}")
        if status == "PASS":
            require(all(verdict[field] == "PASS" for field in ("functional", "regression", "instruction")),
                    f"Incomplete PASS verdict: {slot_id}")
    require(
        (verdict["run_id"], verdict["task_id"], verdict["frozen_patch_sha256"])
        == (row["run_id"], row["task_id"], source["frozen_patch_sha256"]),
        f"Judge identity mismatch: {slot_id}",
    )


def counts(rows):
    judges = Counter(row["independent"]["status"] for row in rows)
    tokens = [row["observed_model_tokens"] for row in rows if row["observed_model_tokens"] is not None]
    return {
        "executed_slots": len(rows),
        "public_pass_slots": sum(row["public_check_status"] == "PASS" for row in rows),
        "independent_status_counts": {status: judges[status] for status in STATUSES},
        "eligible_checkpoints": sum(row["eligible_checkpoints"] for row in rows),
        "recovery_branches_run": sum(row["recovery_branches_run"] for row in rows),
        "source_model_launches": sum(row["source_model_launches"] for row in rows),
        "known_model_token_slots": len(tokens),
        "known_model_tokens": sum(tokens) if tokens else None,
        "workflow_elapsed_ms_sum": sum(row["workflow_elapsed_ms"] for row in rows),
    }


def analyze(root):
    summary, digest = read_json(root, SUMMARY)
    require(summary["kind"] == "DEV_CHECKPOINT_PILOT_SOURCE_SUMMARY"
            and summary["status"] == "SOURCE_SCHEDULE_COMPLETE", "Expected a terminal source summary")
    draft = read_pin(root, summary["draft"])
    planned = draft["source_slots"]
    rows = summary["slots"]
    slot_count = len(planned)
    require(slot_count == len(rows) == summary["scheduled_slots"] > 0, "Schedule coverage mismatch")
    require(len({row["run_id"] for row in rows}) == slot_count
            and len({row["slot_id"] for row in rows}) == slot_count, "Duplicate source slot or run")
    for index, (slot, row) in enumerate(zip(planned, rows, strict=True)):
        require(row["order_index"] == index and all(slot[key] == row[key] for key in IDENTITY_FIELDS),
                f"Schedule order or identity mismatch: {row['slot_id']}")
        source = verify_source(root, row, draft["checkpoint_contract"]["source_policy"])
        verify_judge(root, row, source)

    total = counts(rows)
    require(all(summary[key] == value for key, value in total.items()), "Source aggregate mismatch")
    require(total["eligible_checkpoints"] == total["recovery_branches_run"] == 0
            and not summary["paired_recovery_effect_estimable"],
            "An observed checkpoint or branch requires paired analysis")
    judges = total["independent_status_counts"]
    families = {entry["family"] for entry in draft["families"].values()}
    require({row["task_id"] for row in rows} == set(draft["families"]), "Task family schedule mismatch")
    repetitions = sorted({row["repetition"] for row in rows})
    missing = [{
        "slot_id": row["slot_id"],
        "reason": row["independent"]["reason"],
        "receipt": row["independent"]["receipt"],
    } for row in rows if row["independent"]["status"] == "UNVERIFIED"]
    return {
        "schema_version": "1.0",
        "kind": "DEV_CHECKPOINT_PILOT_DESCRIPTIVE_ANALYSIS",
        "source_summary": {"path": SUMMARY.as_posix(), "sha256": digest},
        "draft": summary["draft"],
        "aggregate": total,
        "scheduled_slots": slot_count,
        "task_families": len(families),
        "eligible_task_families": 0,
        "by_repetition": {
            number: counts([row for row in rows if row["repetition"] == number])
            for number in repetitions
        },
        "independent_verdict_sensitivity": {
            "valid_only_pass": {"numerator": judges["PASS"], "denominator": judges["PASS"] + judges["FAIL"]},
            "scheduled_assume_missing_failure": {"numerator": judges["PASS"], "denominator": slot_count},
            "scheduled_assume_missing_success": {"numerator": judges["PASS"] + judges["UNVERIFIED"],
                                                 "denominator": slot_count},
        },
        "unverified": missing,
        "unverified_reason_counts": dict(Counter(row["reason"] for row in missing)),
        "paired_recovery": {"contrast": "D-B", "valid_pairs": 0, "estimate": None, "confidence_interval": None},
        "slots_with_monetary_cost": sum(row["recorded_cost_amount"] is not None for row in rows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Compare recomputed bytes with the local output")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    output = root / OUTPUT
    try:
        document = analyze(root)
        raw = (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")
        if args.verify:
            require(output.read_bytes() == raw, f"Recomputed analysis differs: {OUTPUT}")
        else:
            output.write_bytes(raw)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"{'Verified' if args.verify else 'Wrote'} {OUTPUT} ({document['scheduled_slots']} slots)")


if __name__ == "__main__":
    main()
