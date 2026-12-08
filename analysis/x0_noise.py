"""X0-b: measurement noise in Main v2, as inputs for sizing X1–X5 (model calls 0).

Reads only stored run records and independent verdict receipts. Reports observed tokens per run,
paired token differences between conditions on the same task, outcome disagreement between runs
whose initial messages were byte-identical (B/D and C/E), and minimum detectable effects for the
sample sizes considered in NEXT_EXPERIMENT_PLAN. Descriptive only; nothing here is a hypothesis test.
"""

import argparse
from functools import lru_cache
from math import comb, sqrt
import json
from pathlib import Path
from statistics import mean, stdev

from aah.domain import canonical_json_bytes, sha256_bytes


EXPERIMENT = Path("results/main-live/aah-main-emergency-v2")
OUTPUT = Path("results/x0-noise/x0b-noise.json")
PAIRS = (("C", "B"), ("D", "B"), ("E", "B"), ("E", "C"), ("E", "D"))
IDENTICAL_INPUT = (("B", "D"), ("C", "E"))
TOKEN_SIZES = (8, 24, 48, 96)
CHECKPOINT_SIZES = (20, 30, 60, 112, 180)
DISCORDANCE = (0.1, 0.3, 0.5)
Z_TWO_SIDED_80 = 1.959964 + 0.841621


def jsonl(path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()] if path.exists() else []


def load_runs(root):
    runs = {}
    for run_dir in sorted((root / "runs").iterdir()):
        manifest = json.loads((run_dir / "manifest.json").read_bytes())
        report = json.loads((run_dir / "report.json").read_bytes())
        verdict = json.loads((root / "independent" / run_dir.name / "results" / f"{run_dir.name}.json").read_bytes())
        usage = jsonl(run_dir / "usage.jsonl")
        context = [row for row in jsonl(run_dir / "context.jsonl") if row.get("stage") == "INITIAL"]
        checks = [row for row in jsonl(run_dir / "checks.jsonl") if row["turn_id"] == "turn-0001"]
        runs[(manifest["task_id"], manifest["condition"])] = {
            "run_id": run_dir.name,
            "tokens": sum(row["total_tokens"] for row in usage) if all(
                type(row.get("total_tokens")) is int for row in usage) and usage else None,
            "turns": report["turns_used"],
            "verdict": verdict["status"],
            "first_turn_public": "FAIL" if any(c["status"] != "PASS" for c in checks) else "PASS" if checks else None,
            "initial_message": context[0].get("message_hash") if context else None,
        }
    return runs


@lru_cache(maxsize=None)
def critical(m, alpha=0.05):
    """Smallest count k of m discordant pairs whose exact two-sided p-value is at most alpha."""
    tail = 0
    for k in range(m, -1, -1):
        tail += comb(m, k)
        if 2 * tail / 2 ** m > alpha:
            return k + 1 if k < m else None
    return 0


def mcnemar_power(n, discordance, effect, alpha=0.05):
    """Exact two-sided McNemar power for n independent pairs (binomial over discordant counts)."""
    q = (discordance + effect) / (2 * discordance)
    total = 0.0
    for m in range(1, n + 1):
        weight = comb(n, m) * discordance ** m * (1 - discordance) ** (n - m)
        k = critical(m, alpha)
        if k is not None:
            total += weight * sum(comb(m, i) * q ** i * (1 - q) ** (m - i) for i in range(k, m + 1))
    return total


def mcnemar_mde(n, discordance):
    for points in range(1, int(discordance * 100) + 1):
        if mcnemar_power(n, discordance, points / 100) >= 0.8:
            return points
    return None


def analyse(root):
    runs = load_runs(root)
    tasks = sorted({task for task, _ in runs})
    conditions = sorted({condition for _, condition in runs})
    tokens = {c: [runs[t, c]["tokens"] for t in tasks] for c in conditions}
    paired = {}
    for left, right in PAIRS:
        diffs = [runs[t, left]["tokens"] - runs[t, right]["tokens"] for t in tasks]
        paired[f"{left}-{right}"] = {"n": len(diffs), "mean": round(mean(diffs)), "sd": round(stdev(diffs)),
                                     "per_task": dict(zip(tasks, diffs))}
    within = [stdev([runs[t, c]["tokens"] for c in "BCDE"]) for t in tasks]
    identical = []
    for left, right in IDENTICAL_INPUT:
        for t in tasks:
            a, b = runs[t, left], runs[t, right]
            identical.append({"task_id": t, "pair": f"{left}/{right}",
                              "same_initial_message": a["initial_message"] is not None
                              and a["initial_message"] == b["initial_message"],
                              "first_turn_public_differs": a["first_turn_public"] != b["first_turn_public"],
                              "verdict_differs": a["verdict"] != b["verdict"]})
    same = [row for row in identical if row["same_initial_message"]]
    reference_sd = paired["C-B"]["sd"]
    return {
        "experiment": root.name, "tasks": len(tasks),
        "tokens_per_run": {"mean": round(mean(v for vs in tokens.values() for v in vs)),
                           "min": min(v for vs in tokens.values() for v in vs),
                           "max": max(v for vs in tokens.values() for v in vs),
                           "by_condition_total": {c: sum(v) for c, v in tokens.items()}},
        "within_task_sd_b_to_e": {"mean": round(mean(within)), "per_task": dict(zip(tasks, map(round, within)))},
        "paired_token_differences": paired,
        "identical_input_pairs": {"pairs": len(same),
                                  "first_turn_public_differs": sum(r["first_turn_public_differs"] for r in same),
                                  "verdict_differs": sum(r["verdict_differs"] for r in same), "rows": identical},
        "turns": {c: [runs[t, c]["turns"] for t in tasks] for c in conditions},
        "first_turn_public_fail": {c: sum(runs[t, c]["first_turn_public"] == "FAIL" for t in tasks) for c in conditions},
        "token_mde_80pct": {"basis": "two-sided 5%, normal approximation, paired SD of C-B",
                            "paired_sd": reference_sd,
                            "by_pairs": {str(n): round(Z_TWO_SIDED_80 * reference_sd / sqrt(n)) for n in TOKEN_SIZES}},
        "checkpoint_mde_80pct_points": {
            "basis": "exact two-sided McNemar at 5%, independent pairs",
            "by_discordance": {str(d): {str(n): mcnemar_mde(n, d) for n in CHECKPOINT_SIZES} for d in DISCORDANCE}},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", type=Path, default=EXPERIMENT)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--verify", action="store_true", help="recompute and require byte equality with --output")
    args = parser.parse_args()
    body = canonical_json_bytes({"schema_version": "1.0", "kind": "X0B_NOISE", "model_calls": 0,
                                 **analyse(args.experiment)})
    if args.verify:
        if args.output.read_bytes() != body:
            raise SystemExit("x0b output differs from a fresh recomputation")
        print("verified", sha256_bytes(body))
        return 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(body)
    print("sha256", sha256_bytes(body))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
