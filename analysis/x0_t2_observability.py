"""X0-e follow-up: could T2 have been observed in the stored live runs? (model calls 0).

Reads each live run's ``events.raw.jsonl`` and its restricted provider payloads locally. The
output holds counts and hashes only: no command text, output text or file path leaves the run
directories. Command intent is classified here by a crude leading-verb rule *for this estimate
only*; the harness itself never interprets command text (observer.py, AGENTS §5.2).

For each run it reports the exploration commands (read/list/search by that rule) and the largest
number of duplicates in any window of six, where a duplicate is a repeated (command, exit code,
output) triple. This bounds what an opaque command-repetition observation could have seen.
"""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from aah.domain import canonical_json_bytes, sha256_bytes


LIVE = ("results/main-live/aah-main-emergency-v1", "results/main-live/aah-main-emergency-v2",
        "results/s5-live/s5-dev-pilot-20261126", "results/s4-live/s4-dev01-live-20261126")
FOLLOWUP_GLOB = "results/followup-dev*"
OUTPUT = Path("results/x0-t2/x0e-t2-observability.json")
WINDOW = 6
WRAPPER = (re.compile(r"-Command\s+(['\"])(.*)\1\s*$", re.S), re.compile(r"/c\s+(['\"])(.*)\1\s*$", re.S))


def inner(command):
    for pattern in WRAPPER:
        match = pattern.search(command)
        if match:
            return match.group(2)
    return command


def intent(script):
    text = script.lower()
    if re.search(r"\b(rg|grep|select-string|findstr|sls)\b", text) and "--files" not in text:
        return "search"
    if re.search(r"\b(get-content|cat|type|gc)\b", text):
        return "read"
    if re.search(r"\b(get-childitem|ls|dir|gci|tree)\b", text) or "--files" in text:
        return "list"
    if re.search(r"\b(python|pytest|py)\b", text):
        return "run"
    return "other"


def run_summary(run_dir):
    manifest = json.loads((run_dir / "manifest.json").read_bytes())
    kinds, item_types, explore, exits, compound = Counter(), Counter(), [], Counter(), 0
    for line in (run_dir / "events.raw.jsonl").read_bytes().splitlines():
        event = json.loads(line)
        if event["provider_type"] not in ("item.started", "item.completed"):
            continue
        item = json.loads((run_dir / event["payload_ref"]).read_bytes()).get("item") or {}
        item_types[f"{event['provider_type']}:{item.get('type')}"] += 1
        if event["provider_type"] != "item.completed" or item.get("type") != "command_execution":
            continue
        script = inner(item["command"])
        kind = intent(script)
        kinds[kind] += 1
        compound += any(token in script for token in (";", "&&", "|"))
        if kind in ("read", "list", "search"):
            output = item.get("aggregated_output") or ""
            explore.append(hashlib.sha256(f"{script}\0{item.get('exit_code')}\0{output}".encode()).hexdigest())
            exits[str(item.get("exit_code"))] += 1
    windows = [WINDOW - len(set(explore[i:i + WINDOW])) for i in range(len(explore) - WINDOW + 1)]
    return {"task_id": manifest["task_id"], "condition": manifest["condition"], "intents": dict(sorted(kinds.items())),
            "item_types": dict(sorted(item_types.items())), "compound_commands": compound,
            "explore_commands": len(explore), "explore_exit_codes": dict(sorted(exits.items())),
            "max_duplicates_in_window": max(windows) if windows else None}


def analyse(roots):
    experiments = {}
    for root in roots:
        runs = {d.name: run_summary(d) for d in sorted((root / "runs").iterdir())}
        experiments[root.name] = runs
    every = [r for runs in experiments.values() for r in runs.values()]
    full = [r for r in every if r["explore_commands"] >= WINDOW]
    return {
        "runs": len(every),
        "commands": sum(sum(r["intents"].values()) for r in every),
        "compound_commands": sum(r["compound_commands"] for r in every),
        "intents": dict(sorted(sum((Counter(r["intents"]) for r in every), Counter()).items())),
        "item_types": dict(sorted(sum((Counter(r["item_types"]) for r in every), Counter()).items())),
        "runs_with_full_window": len(full),
        "full_window_runs_all_explore_failed": sum(set(r["explore_exit_codes"]) == {"1"} for r in full),
        "max_duplicates_distribution": dict(sorted(Counter(str(r["max_duplicates_in_window"]) for r in full).items())),
        "would_fire": {"v1_ratio_0.67": sum(r["max_duplicates_in_window"] >= 5 for r in full),
                       "v3_min_4": sum(r["max_duplicates_in_window"] >= 4 for r in full)},
        "full_window_runs": sorted([exp, r["task_id"], r["condition"], r["explore_commands"],
                                    r["max_duplicates_in_window"]] for exp, runs in experiments.items()
                                   for r in runs.values() if r["explore_commands"] >= WINDOW),
        "per_experiment_runs": {exp: len(runs) for exp, runs in experiments.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    roots = [Path(p) for p in LIVE] + sorted(p for p in Path(".").glob(FOLLOWUP_GLOB) if (p / "runs").is_dir())
    body = canonical_json_bytes({"schema_version": "1.0", "kind": "X0E_T2_OBSERVABILITY", "model_calls": 0,
                                 "window": WINDOW, **analyse(roots)})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(body)
    print("sha256", sha256_bytes(body))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
