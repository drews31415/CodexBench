"""DL-043 confirmation replay: graph policy v5 on runs not used to shape its rules. Model calls: 0.

Same reconstruction as ``analysis/x0_graph_replay.py`` (stored evidence, stored snapshots, public
checks re-run with the function-level parser in the Docker worker), with the graph settings of
``configs/policy/aah-policy-v5.json``. At the first triggered turn of every stored run (any
condition) it records what graph policy v4 (file-level rules) and v5 (``symbol-v1``) select on the
same state. Coverage only, not recovery performance.

    python analysis/v5_replay_confirm.py --experiment results/main-live/aah-main-emergency-v1 ...
"""

import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from aah.diagnosis.detector import detect
from aah.diagnosis.flat import diagnose
from aah.domain import CheckResult, EvidenceRecord, canonical_json_bytes, load_policy_version, sha256_bytes
from aah.evidence.ledger import EvidenceLedger
from aah.graphs import service
from aah.recovery import controller
from aah.reporting.store import RunStore
from aah.runtime.observer import Observer
from analysis.x0_graph_replay import COUNTS_PARSER, EXPERIMENTS, FrameChecks, rows, snapshot_ref
from benchmarks.main_public import public_frames
from benchmarks.main_public.qualify import read_task

POLICY_FILE = Path("configs/policy/aah-policy-v5.json")
POLICY, POLICY_SHA256 = load_policy_version(POLICY_FILE)
OUTPUT = Path("results/analysis/v5-replay-confirm.json")


def pick(strategy, allowed):
    return {"strategy": str(strategy.strategy_id), "targets": list(strategy.targets), "fallback": strategy.fallback,
            "tied_paths": list(strategy.tied_paths),
            "targets_allowed": all(t in allowed for t in strategy.targets) if strategy.targets else None,
            "unsupported": bool(strategy.targets) and not strategy.support.evidence_ids}


def first_decision(run_dir, scratch, frames):
    manifest = json.loads((run_dir / "manifest.json").read_bytes())
    run_id, task_id = manifest["run_id"], manifest["task_id"]
    approved = tuple(manifest["approved_check_ids"])
    allowed = tuple(read_task(task_id)[1].allowed_change_paths)
    store = RunStore(scratch / run_id, run_id)
    shutil.copytree(run_dir / "artifacts", store.root / "artifacts")
    artifacts = store.root / "artifacts"
    ledger = EvidenceLedger(store)
    observer = Observer(store, ledger)
    stored_checks = {c.check_result_id: c for c in rows(run_dir / "checks.jsonl", CheckResult)}
    snapshots, cursors, turns = {}, {}, {}
    for record in sorted(rows(run_dir / "evidence.jsonl", EvidenceRecord), key=lambda r: r.sequence):
        if record.kind == "FAILURE":
            continue
        if record.kind == "TEST":
            old = stored_checks[record.payload["check_result_id"]]
            if old.snapshot_id not in snapshots:
                snapshots[old.snapshot_id] = snapshot_ref(artifacts, old.snapshot_id)
            observer.collect_check(frames(task_id, run_id, old, snapshots[old.snapshot_id], artifacts), record.turn_id)
            if record.turn_id != "baseline":
                turns[record.turn_id] = snapshots[old.snapshot_id]
        else:
            ledger.append_batch((replace(record, sequence=0),))
        cursors[record.turn_id] = ledger.cursor
    for turn_id, snapshot in turns.items():
        view = ledger.view(cursors[turn_id])
        detection = detect(view, snapshot, turn_id, approved, t2_min_duplicates=POLICY.t2_min_duplicates)
        if not detection.primary:
            continue
        history = {}
        for check in view.checks:
            history.setdefault(check.snapshot_id, snapshots[check.snapshot_id])
        flat = diagnose(detection, view, snapshot, approved)
        graph, receipt = service.update(snapshot, history, view, detection, approved=approved, store=store,
                                        unittest_classes=POLICY.unittest_classes)
        changed = {r.payload["path"] for r in flat.changes}
        document = json.loads((store.root / "graphs" / f"{receipt['graph_id']}.json").read_bytes())
        symbols = controller.symbol_index(document, flat.changes, snapshot.snapshot_id)
        v4 = controller.select(detection, graph, approved, changed_paths=changed, allowed_paths=allowed)
        v5 = controller.select(detection, graph, approved, changed_paths=changed, allowed_paths=allowed, symbols=symbols)
        return {"run_id": run_id, "task_id": task_id, "condition": manifest["condition"], "turn_id": turn_id,
                "trigger_ids": [s.kind for s in detection.signals], "v4": pick(v4, allowed), "v5": pick(v5, allowed)}
    return None


def tally(decisions, key):
    picked = [d[key] for d in decisions]
    typed = [p for p in picked if p["strategy"] != "GENERIC_RETRY"]
    return {"decisions": len(picked), "typed": len(typed), "typed_rate": len(typed) / len(picked) if picked else None,
            "strategies": dict(Counter(p["strategy"] for p in picked)),
            "fallbacks": dict(Counter(p["fallback"] for p in picked if p["fallback"])),
            "tied": sum(bool(p["tied_paths"]) for p in picked),
            "targets_outside_allowed": sum(p["targets_allowed"] is False for p in typed),
            "unsupported_targets": sum(p["unsupported"] for p in typed),
            "triggers": dict(Counter("+".join(d["trigger_ids"]) for d in decisions))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", action="append")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    from benchmarks.smoke import docker_worker

    if POLICY.public_check_parser != public_frames.PARSER:
        raise SystemExit("policy v5 names a public checker this replay does not run")
    identity = docker_worker.identity()
    frames = FrameChecks(identity)
    report = {"schema_version": "1.0", "kind": "DL043_V5_CONFIRM_REPLAY", "model_calls": 0,
              "policy": {"version_id": POLICY.version_id, "config_sha256": POLICY_SHA256},
              "frames_parser": public_frames.PARSER, "docker_image_id": identity["image_id"], "experiments": []}
    with TemporaryDirectory(prefix="aah-v5-confirm-") as temp:
        for experiment in args.experiment or EXPERIMENTS:
            root, decisions, skipped = Path(experiment), [], 0
            for run_dir in sorted((root / "runs").iterdir()):
                checks = rows(run_dir / "checks.jsonl", CheckResult)
                if not checks or any(c.parser_id != COUNTS_PARSER for c in checks):
                    skipped += 1
                    continue
                found = first_decision(run_dir, Path(temp) / root.name, frames)
                if found:
                    decisions.append(found)
            report["experiments"].append({"experiment": root.name, "skipped_runs": skipped,
                                          "v4": tally(decisions, "v4"), "v5": tally(decisions, "v5"),
                                          "decisions": decisions})
    report["frames_check_runs"] = frames.calls
    body = canonical_json_bytes(report)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(body)
    for item in report["experiments"]:
        print(item["experiment"], "skipped", item["skipped_runs"])
        print("  v4", json.dumps(item["v4"], ensure_ascii=False))
        print("  v5", json.dumps(item["v5"], ensure_ascii=False))
    print("sha256", sha256_bytes(body))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
