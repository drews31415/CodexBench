"""DL-043: which strategy graph policy v5 (graph rules ``symbol-v1``) would have sent. Model calls: 0.

For every stored D/E decision whose graph ran under graph policy v2 settings (unittest classes,
allowed-path restriction), the stored diagnosis trace and linked graph are read back and the
controller is run twice on the same state:

* ``stored``: the rules the run used (no symbol rules). It must reproduce the stored strategy and
  targets. This is the fidelity gate.
* ``v5``: ``symbol_index`` + ``symbol-v1`` rules.

Coverage only: what would have been sent, not whether it would have helped. The first decision of
a run has an unchanged history; later ones follow the original directive and are reported apart.

    python analysis/v5_replay.py results/x2-live/aah-x2-seeded-recovery-v1 --out results/analysis/v5-replay-dev.json
"""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from aah.domain import load_policy_version
from aah.recovery import controller

POLICY_V5, POLICY_V5_SHA256 = load_policy_version(Path("configs/policy/aah-policy-v5.json"))


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()] if path.exists() else []


def decide(decision, run_dir, allowed, symbols_on):
    graph = decision["graph"]
    trace = json.loads((run_dir / "graphs" / f"{graph['trace_id']}.json").read_bytes())
    diagnosis = SimpleNamespace(candidates=tuple(trace["candidates"]), historical=tuple(trace["historical"]))
    detection = SimpleNamespace(signals=[SimpleNamespace(kind=k, anchors=tuple(decision["anchors"]))
                                         for k in decision["trigger_ids"]])
    snapshot = trace["snapshot_id"]
    changes = [r for r in rows(run_dir / "evidence.jsonl") if r["kind"] == "CHANGE" and r["snapshot_id"] == snapshot]
    symbols = None
    if symbols_on:
        document = json.loads((run_dir / "graphs" / f"{graph['graph_id']}.json").read_bytes())
        symbols = controller.symbol_index(document, changes, snapshot)
    strategy = controller.select(detection, diagnosis, tuple(decision["check_ids"]),
                                 changed_paths={r["payload"]["path"] for r in changes},
                                 allowed_paths=allowed, symbols=symbols)
    return {"strategy": str(strategy.strategy_id), "targets": list(strategy.targets), "fallback": strategy.fallback,
            "tied_paths": list(strategy.tied_paths),
            "targets_allowed": all(t in allowed for t in strategy.targets) if strategy.targets else None,
            "unsupported": bool(strategy.targets) and not strategy.support.evidence_ids}


def replay(root: Path):
    summary = json.loads((root / "summary.json").read_bytes())
    out, problems = [], []
    for run in summary["runs"]:
        if run["condition"] not in ("D", "E"):
            continue
        run_dir = root / "runs" / run["run_id"]
        manifest = json.loads((run_dir / "manifest.json").read_bytes())
        allowed = tuple(manifest.get("allowed_change_paths") or ())
        decided = [r for r in rows(run_dir / "interventions.jsonl") if r["event"] == "DECIDED"]
        for index, decision in enumerate(decided):
            if not (decision.get("graph") or {}).get("trace_id"):
                continue
            stored = decide(decision, run_dir, allowed, False)
            if stored["strategy"] != decision["strategy"] or stored["targets"] != list(decision["targets"]):
                problems.append({"run_id": run["run_id"], "index": index})
            v5 = decide(decision, run_dir, allowed, True)
            out.append({"run_id": run["run_id"], "task_id": manifest["task_id"], "condition": run["condition"],
                        "first": index == 0, "trigger_ids": decision["trigger_ids"],
                        "stored": stored, "v5": v5})
    return out, problems


def tally(decisions, key):
    picked = [d[key] for d in decisions]
    typed = [p for p in picked if p["strategy"] != "GENERIC_RETRY"]
    return {"decisions": len(picked), "typed": len(typed),
            "typed_rate": len(typed) / len(picked) if picked else None,
            "strategies": dict(Counter(p["strategy"] for p in picked)),
            "fallbacks": dict(Counter(p["fallback"] for p in picked if p["fallback"])),
            "tied": sum(bool(p["tied_paths"]) for p in picked),
            "targets_outside_allowed": sum(p["targets_allowed"] is False for p in typed),
            "unsupported_targets": sum(p["unsupported"] for p in typed),
            "by_trigger": {t: dict(Counter(p["strategy"] for d, p in zip(decisions, picked)
                                           if "+".join(d["trigger_ids"]) == t))
                           for t in sorted({"+".join(d["trigger_ids"]) for d in decisions})}}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("roots", type=Path, nargs="+")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    experiments = []
    for root in args.roots:
        decisions, problems = replay(root)
        experiments.append({"experiment": root.name, "fidelity_problems": problems,
                            "all": {"stored": tally(decisions, "stored"), "v5": tally(decisions, "v5")},
                            "first": {"stored": tally([d for d in decisions if d["first"]], "stored"),
                                      "v5": tally([d for d in decisions if d["first"]], "v5")},
                            "decisions": decisions})
    document = {"schema_version": "1.0", "decision": "DL-043", "policy": POLICY_V5.version_id,
                "policy_sha256": POLICY_V5_SHA256, "experiments": experiments}
    data = json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1).encode()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(data)
    for e in experiments:
        print(e["experiment"], "fidelity problems", len(e["fidelity_problems"]))
        for scope in ("all", "first"):
            for key in ("stored", "v5"):
                print(f"  {scope:5} {key:6}", json.dumps({k: v for k, v in e[scope][key].items() if k != "by_trigger"},
                                                         ensure_ascii=False))
        print("  v5 by trigger", e["all"]["v5"]["by_trigger"])
    print("sha256", hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    main()
