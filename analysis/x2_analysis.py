"""X2 analysis (DL-041): seeded-state recovery, B/D/E, fixed before the results were read.

Primary: per seeded state (task), D-B independent PASS rate difference; task cluster bootstrap
(10,000 resamples, 95% percentile interval, fixed seed). Secondary: E-B, per layer, per primary
trigger, recovery turns, tokens per run, strategy delivery and observed adherence.

    python analysis/x2_analysis.py results/x2-live/aah-x2-seeded-recovery-v1 \
        --freeze configs/x2/aah-x2-seeded-recovery-v1-freeze.json --out results/x2/x2-analysis.json
"""

import argparse
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

BOOTSTRAP = 10_000
BOOT_SEED = 20261209
CONDITIONS = ("B", "D", "E")


def rows(path: Path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()] if path.exists() else []


def slot_rows(root: Path, freeze: dict):
    summary = json.loads((root / "summary.json").read_bytes())
    schedule = {s["slot_id"]: s for s in freeze["schedule"]["slots"]}
    sources = json.loads((root / "sources.json").read_bytes())["tasks"]
    out = []
    for run in summary["runs"]:
        slot = schedule[run["slot_id"]]
        task = slot["task_id"]
        journal = rows(root / "runs" / run["run_id"] / "interventions.jsonl")
        decided = [r for r in journal if r["event"] == "DECIDED"]
        delivered = [r for r in journal if r["event"] == "DELIVERED"]
        outcomes = [r for r in journal if r["event"] == "OUTCOME_OBSERVED"]
        out.append({**run, "task_id": task, "layer": freeze["tasks"][task]["layer"],
                    "source_trigger": sources[task]["trigger_ids"][0],
                    "strategies": [r["strategy"] for r in decided], "delivered": len(delivered),
                    "adherence": [o.get("adherence") for o in outcomes]})
    return out


def rate(items):
    return sum(r["evaluation_status"] == "PASS" for r in items) / len(items) if items else None


def per_task(items, condition):
    by = defaultdict(list)
    for r in items:
        if r["condition"] == condition:
            by[r["task_id"]].append(r)
    return {t: rate(v) for t, v in by.items()}


def difference(items, left, right="B"):
    a, b = per_task(items, left), per_task(items, right)
    tasks = sorted(set(a) & set(b))
    if not tasks:
        return None
    point = sum(a[t] - b[t] for t in tasks) / len(tasks)
    rng = random.Random(BOOT_SEED)
    draws = sorted(sum(a[t] - b[t] for t in (rng.choice(tasks) for _ in tasks)) / len(tasks)
                   for _ in range(BOOTSTRAP))
    return {"tasks": len(tasks), "point": point, "ci95": [draws[int(0.025 * BOOTSTRAP)], draws[int(0.975 * BOOTSTRAP) - 1]]}


def adherence_status(value):
    if isinstance(value, dict):
        return value.get("status") or value.get("adherence") or json.dumps(value, sort_keys=True)[:40]
    return value


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--freeze", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    freeze = json.loads(args.freeze.read_bytes())
    items = slot_rows(args.root, freeze)
    conditions = {}
    for c in CONDITIONS:
        group = [r for r in items if r["condition"] == c]
        tokens = [r["model_tokens"] for r in group]
        conditions[c] = {
            "runs": len(group), "pass": sum(r["evaluation_status"] == "PASS" for r in group), "pass_rate": rate(group),
            "public_pass": sum(r["public_check_status"] == "PASS" for r in group),
            "stop_reasons": dict(Counter(r["stop_reason"] for r in group)),
            "recoveries": dict(Counter(r["recoveries"] for r in group)),
            "tokens_observed": sum(t is not None for t in tokens),
            "mean_tokens_per_run": (sum(t for t in tokens if t is not None) / max(1, sum(t is not None for t in tokens))),
            "first_strategy": dict(Counter(r["strategies"][0] if r["strategies"] else None for r in group)),
            "adherence": dict(Counter(adherence_status(a) for r in group for a in r["adherence"])),
        }
    layers = {layer: {c: rate([r for r in items if r["layer"] == layer and r["condition"] == c]) for c in CONDITIONS}
              for layer in sorted({r["layer"] for r in items})}
    triggers = {t: {c: rate([r for r in items if r["source_trigger"] == t and r["condition"] == c]) for c in CONDITIONS}
                for t in sorted({r["source_trigger"] for r in items})}
    tasks = {t: {"layer": freeze["tasks"][t]["layer"],
                 **{c: f"{sum(r['evaluation_status'] == 'PASS' for r in items if r['task_id'] == t and r['condition'] == c)}/"
                       f"{sum(1 for r in items if r['task_id'] == t and r['condition'] == c)}" for c in CONDITIONS}}
             for t in sorted(freeze["tasks"])}
    typed = [r for r in items if r["condition"] in ("D", "E") and r["strategies"]]
    typed_rate = sum(r["strategies"][0] not in ("GENERIC_RETRY",) for r in typed) / len(typed) if typed else None
    d_b, e_b = difference(items, "D"), difference(items, "E")
    layer_diffs = {layer: difference([r for r in items if r["layer"] == layer], "D") for layer in layers}
    go = bool(d_b and (d_b["point"] >= 0.10 or (
        any(v and v["point"] >= 0.20 for k, v in layer_diffs.items() if k != "PARTIAL")
        and (layer_diffs.get("PARTIAL") or {"point": 0})["point"] >= -0.10)) and typed_rate is not None and typed_rate >= 0.75)
    document = {"schema_version": "1.0", "decision": "DL-041", "experiment_id": freeze["experiment_id"],
                "bootstrap": {"resamples": BOOTSTRAP, "seed": BOOT_SEED, "cluster": "task (one seeded state each)"},
                "conditions": conditions, "d_minus_b": d_b, "e_minus_b": e_b, "layers": layers,
                "d_minus_b_by_layer": layer_diffs, "by_source_trigger": triggers, "tasks": tasks,
                "typed_strategy_rate_d_e": typed_rate, "x3_go_criterion_met": go}
    data = json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1).encode()
    if args.out:
        args.out.write_bytes(data)
    print(data.decode())
    print("sha256", hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    main()
