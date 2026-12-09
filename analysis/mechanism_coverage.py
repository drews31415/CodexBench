"""Mechanism coverage audit (no model calls): did detection, typed strategy and DCC actually act?

Reads only public run records (summary.json, runs/<id>/{checks,interventions,context}.jsonl, report.json)
of finished experiments. Independent verdicts are read from summary.json only as an outcome label.

    python analysis/mechanism_coverage.py results/x1-live/aah-x1-calibration-v1 ... --out results/analysis/mechanism-coverage.json
"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

HARNESS = ("B", "C", "D", "E")
GRAPH = ("D", "E")


def rows(path: Path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()] if path.exists() else []


def snapshot_status(checks, index):
    """Public status of the index-th distinct snapshot checked (0 = baseline in end-to-end runs,
    the seeded checkpoint in X2 branches; 1 = after the first turn). FAIL if any check failed."""
    order = list(dict.fromkeys(c["snapshot_id"] for c in checks))
    if len(order) <= index:
        return None
    statuses = {c["status"] for c in checks if c["snapshot_id"] == order[index]}
    return "FAIL" if "FAIL" in statuses else ("PASS" if statuses == {"PASS"} else "/".join(sorted(statuses)))


def run_record(root: Path, run):
    base = root / "runs" / run["run_id"]
    journal = rows(base / "interventions.jsonl")
    checks = rows(base / "checks.jsonl")
    decided = [r for r in journal if r["event"] == "DECIDED"]
    return {
        "condition": run["condition"], "evaluation": run["evaluation_status"], "public_final": run["public_check_status"],
        "first_public": snapshot_status(checks, 1), "start_public": snapshot_status(checks, 0),
        "decided": decided, "context": rows(base / "context.jsonl"),
    }


def detection(items):
    harness = [r for r in items if r["condition"] in HARNESS]
    failed_first = [r for r in harness if r["first_public"] == "FAIL"]
    failed_final = [r for r in harness if r["evaluation"] == "FAIL"]
    return {
        "harness_runs": len(harness),
        "runs_with_trigger": sum(bool(r["decided"]) for r in harness),
        "start_public_fail": sum(r["start_public"] == "FAIL" for r in harness),
        "after_turn1_public_fail": len(failed_first),
        "after_turn1_public_fail_with_trigger": sum(bool(r["decided"]) for r in failed_first),
        "independent_fail": len(failed_final),
        "independent_fail_without_trigger": sum(not r["decided"] for r in failed_final),
        "independent_fail_public_pass_final": sum(r["public_final"] == "PASS" for r in failed_final),
        "trigger_sets": dict(Counter("+".join(d["trigger_ids"]) for r in harness for d in r["decided"])),
    }


def strategy(items):
    graph = [d for r in items if r["condition"] in GRAPH for d in r["decided"]]
    return {
        "graph_decisions": len(graph),
        "typed": sum(d["strategy"] != "GENERIC_RETRY" for d in graph),
        "by_strategy": dict(Counter(d["strategy"] for d in graph)),
        "fallback_reasons": dict(Counter((d.get("graph") or {}).get("fallback_reason") for d in graph
                                         if d["strategy"] == "GENERIC_RETRY")),
        "generic_by_trigger": dict(Counter("+".join(d["trigger_ids"]) for d in graph if d["strategy"] == "GENERIC_RETRY")),
    }


def packages(items):
    out = {}
    for policy in ("DEFAULT", "DCC"):
        pk = [p for r in items if r["condition"] in HARNESS for p in r["context"] if p["policy"] == policy]
        if not pk:
            continue
        full = [p["estimated_full_tokens"] for p in pk]
        bound = [p for p in pk if any(d["reason_code"] == "OVER_CAP" for d in p["decisions"])]
        out[policy] = {
            "packages": len(pk), "by_stage": dict(Counter(p["stage"] for p in pk)),
            "cap_binding": len(bound),
            "median_full_tokens": sorted(full)[len(full) // 2],
            "median_supplement_tokens": sorted(p["estimated_supplement_tokens"] for p in pk)[len(pk) // 2],
            "reason_codes": dict(Counter(d["reason_code"] for p in pk for d in p["decisions"])),
            "historical_or_stale": sum(d.get("validity") not in (None, "CURRENT") for p in pk for d in p["decisions"]),
        }
    return out


def parity(items_by_state):
    """X2-style: same checkpoint, first recovery package of DEFAULT (B) vs DCC (E). Jaccard of selected ids."""
    scores = []
    for state in items_by_state.values():
        first = {}
        for r in state:
            pk = [p for p in r["context"] if p["stage"] == "RECOVERY"]
            if pk and r["condition"] in ("B", "E"):
                first.setdefault(r["condition"], []).append(set(pk[0]["selected_ids"]))
        for b in first.get("B", []):
            for e in first.get("E", []):
                scores.append(len(b & e) / len(b | e) if b | e else 1.0)
    return {"pairs": len(scores), "mean_jaccard": sum(scores) / len(scores) if scores else None,
            "identical": sum(s == 1.0 for s in scores)}


def audit(root: Path):
    summary = json.loads((root / "summary.json").read_bytes())
    slots = json.loads((root / "schedule.json").read_bytes())
    slots = {s["slot_id"]: s for s in (slots.get("data") or slots.get("slots") or [])}
    items, states = [], {}
    for run in summary["runs"]:
        item = run_record(root, run)
        items.append(item)
        states.setdefault(slots.get(run["slot_id"], {}).get("task_id"), []).append(item)
    return {"experiment": root.name, "runs": len(items), "conditions": dict(Counter(r["condition"] for r in items)),
            "detection": detection(items), "strategy": strategy(items), "context": packages(items),
            "default_vs_dcc_same_state": parity(states) if root.name.startswith("aah-x2") else None}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("roots", type=Path, nargs="+")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    document = {"schema_version": "1.0", "purpose": "mechanism coverage audit (DL-043 proposal input)",
                "experiments": [audit(root) for root in args.roots]}
    data = json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1).encode()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(data)
    print(data.decode())
    print("sha256", hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    main()
