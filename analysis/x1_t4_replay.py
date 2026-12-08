"""DL-040 offline replay: where would policy v4 (implicit completion at exec turn end) fire T4 in X1?

Reads only public run records of a finished experiment (raw runtime events, public checks,
interventions, reports). No model call and no private evaluation input. The replay finds, per run,
the first turn at which v4 adds a T4 that v3 did not raise: the turn ended normally with a final
agent message, a required public check failed on that turn, and no T3/T1 was decided there.
What the run would have done after that point is not observable and is not estimated.

    python analysis/x1_t4_replay.py results/x1-live/aah-x1-calibration-v1 --out results/x1/x1-t4-replay.json
"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path


def rows(path: Path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()] if path.exists() else []


def turn_end(run: Path, events: list[dict]):
    """Return (terminal raw id, final message raw id) or None, mirroring Observer._turn_end."""
    terminal, basis = [], None
    for event in events:
        if event["parse_status"] not in ("OK", "PARSED"):
            continue
        try:
            payload = json.loads((run / event["payload_ref"]).read_bytes())
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict) or payload.get("type") != event["provider_type"]:
            continue
        if event["provider_type"] == "turn.completed":
            terminal.append(event["raw_id"])
        item = payload.get("item")
        if (event["provider_type"] == "item.completed" and isinstance(item, dict)
                and item.get("type") == "agent_message" and isinstance(item.get("text"), str) and item["text"].strip()):
            basis = event["raw_id"]
    return (terminal[0], basis) if len(terminal) == 1 and basis else None


def replay_run(run: Path, recovery_cap: int):
    report = json.loads((run / "report.json").read_bytes())
    manifest = json.loads((run / "manifest.json").read_bytes())
    required = set(manifest.get("approved_check_ids") or ())
    evidence = rows(run / "evidence.jsonl")
    completed_turns = [r["turn_id"] for r in evidence if r["kind"] == "COMPLETION"]
    checks = rows(run / "checks.jsonl")
    check_turn = {c["check_result_id"]: c["turn_id"] for c in checks}
    decided = {}
    for row in rows(run / "interventions.jsonl"):
        if row["event"] == "DECIDED":
            turns = {check_turn.get(anchor) for anchor in row.get("anchors", ())} - {None}
            for turn in turns:
                decided.setdefault(turn, []).extend(row["trigger_ids"])
    events = rows(run / "events.raw.jsonl")
    result = {"run_id": report["run_id"], "condition": report["condition"], "task_id": manifest.get("task_id"),
              "public_check_status": report["public_check_status"], "actual_triggers": sorted(
                  {t for ids in decided.values() for t in ids}),
              "turns_unverified_v3": 0, "v4_t4_turns": [], "first_new_t4": None}
    used = 0
    for turn in completed_turns:
        failing = sorted({c["check_id"] for c in checks if c["turn_id"] == turn and c["status"] == "FAIL"
                          and (not required or c["check_id"] in required)})
        prior = decided.get(turn, [])
        if failing and not prior:
            result["turns_unverified_v3"] += 1
        end = turn_end(run, [e for e in events if e["turn_id"] == turn])
        if failing and end:
            result["v4_t4_turns"].append(turn)
            if not prior and result["first_new_t4"] is None:
                result["first_new_t4"] = {"turn_id": turn, "failing_checks": failing, "source_ref": end[0],
                                          "basis_id": end[1], "recoveries_used_before": used,
                                          "deliverable": report["condition"] != "A" and used < recovery_cap}
        if prior:
            used += 1
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("experiment", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--recovery-cap", type=int, default=2)
    args = parser.parse_args(argv)
    runs = sorted(p for p in (args.experiment / "runs").iterdir() if (p / "report.json").exists())
    results = [replay_run(run, args.recovery_cap) for run in runs]
    summary = {}
    for condition in sorted({r["condition"] for r in results}):
        group = [r for r in results if r["condition"] == condition]
        new = [r for r in group if r["first_new_t4"]]
        summary[condition] = {
            "runs": len(group),
            "runs_with_actual_trigger": sum(bool(r["actual_triggers"]) for r in group),
            "runs_final_public_fail": sum(r["public_check_status"] == "FAIL" for r in group),
            "turns_unverified_v3": sum(r["turns_unverified_v3"] for r in group),
            "runs_with_new_t4": len(new),
            "runs_with_new_t4_deliverable": sum(r["first_new_t4"]["deliverable"] for r in new),
            "runs_with_any_trigger_under_v4": sum(bool(r["actual_triggers"] or r["first_new_t4"]) for r in group),
            "new_t4_final_public_fail": sum(r["public_check_status"] == "FAIL" for r in new),
            "first_new_t4_turns": dict(Counter(r["first_new_t4"]["turn_id"] for r in new)),
        }
    document = {"schema_version": "1.0", "decision": "DL-040", "experiment": args.experiment.name,
                "method": "offline replay of public run records; counterfactual after the first new T4 is not estimated",
                "summary": summary, "runs": results}
    data = json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1).encode()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(data)
    print(json.dumps({"summary": summary, "sha256": hashlib.sha256(data).hexdigest()}, indent=1))


if __name__ == "__main__":
    main()
