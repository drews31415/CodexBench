"""X0-a: replay stored Main runs through graph diagnosis with function-level public checks.

Model calls: 0. For each stored run whose public checks used ``main-unittest-counts-v1``, the
ledger is rebuilt twice in a scratch store from the stored evidence and snapshots:

* ``stored`` keeps the stored suite-level checks. It must reproduce every stored decision
  (trigger, strategy and, where a graph ran, its graph and trace IDs). This is the fidelity gate.
* ``frames`` re-runs each stored check on the same stored snapshot with ``public_frames``.
* ``frames-v2`` uses the same frame checks with the graph settings of the approved policy
  version ``configs/policy/aah-policy-v2.json`` (DL-033/034): unittest ``TestCase`` methods are
  test functions, and a directive may only target the task's public ``allowed_change_paths``
  (a best-score tie across files yields the common retry).

At every turn whose public checks raise a trigger, the script records what the flat diagnosis
and the graph policy (D/E) select on that common state, whatever the run's own condition was.
Only the first decision of a run has an unchanged history; later decisions follow turns that
received the original directive, so they are reported separately. This verifies the evidence
path, not recovery performance.
"""

import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

from aah.diagnosis.detector import detect
from aah.diagnosis.flat import diagnose
from aah.domain import (CheckResult, EvidenceRecord, SnapshotRef, canonical_json_bytes, load_policy_version, load_record,
                        sha256_bytes)
from aah.evidence.ledger import EvidenceLedger
from aah.graphs import service
from aah.recovery import controller
from aah.reporting.store import RunStore
from aah.runtime.observer import Observer
from aah.workspace.patch import digest_ref
from benchmarks.main_public import public_frames
from benchmarks.main_public.qualify import read_task


COUNTS_PARSER = "main-unittest-counts-v1"
CAPTURED_AT = "1970-01-01T00:00:00Z"
EXPERIMENTS = ("results/main-live/aah-main-emergency-v2", "results/main-live/aah-main-emergency-v1")
OUTPUT = Path("results/x0-graph-replay")
POLICY_V2_FILE = Path("configs/policy/aah-policy-v2.json")
POLICY_V2, POLICY_V2_SHA256 = load_policy_version(POLICY_V2_FILE)
RELATIONS = ("FAILS_AT", "TESTS_TARGET", "CHANGES", "READS", "CALLS", "TESTS", "IMPORTS")


def rows(path, kind):
    return [load_record(kind, line) for line in path.read_bytes().splitlines() if line.strip()] if path.exists() else []


def snapshot_ref(artifacts, snapshot_id):
    obj = json.loads((artifacts / digest_ref("snapshots", snapshot_id)).read_bytes())
    return SnapshotRef(obj["repo_id"], snapshot_id, obj["base_commit"], digest_ref("snapshots", snapshot_id),
                       CAPTURED_AT, obj["complete"])


class FrameChecks:
    """Re-run a stored check on its stored snapshot; IDs are derived so outputs are reproducible."""

    def __init__(self, identity):
        self.identity = identity
        self.runners = {}
        self.cache = {}
        self.calls = 0

    def __call__(self, task_id, run_id, old, snapshot, artifacts):
        key = (task_id, old.check_id, old.snapshot_id)
        if key not in self.cache:
            if task_id not in self.runners:
                self.runners[task_id] = public_frames.frames_runner(task_id, identity=self.identity)
            self.cache[key] = self.runners[task_id](snapshot, old.check_id, artifacts,
                                                    deadline=monotonic() + 120, turn_id=old.turn_id)
            self.calls += 1
        result = self.cache[key]
        ref = str(uuid5(NAMESPACE_URL, f"aah-x0/{run_id}/{old.check_result_id}/{public_frames.PARSER}"))
        return replace(result, check_result_id=ref, turn_id=old.turn_id)


def graph_counts(store, receipt):
    artifact = json.loads((store.root / "graphs" / f"{receipt['graph_id']}.json").read_bytes())
    edges = Counter(edge["relation"] for edge in artifact["edges"])
    unresolved = Counter(f"{row['relation']}:{row['reason']}" for row in artifact.get("unresolved", ()))
    return {"edges": {name: edges.get(name, 0) for name in RELATIONS}, "unresolved": dict(sorted(unresolved.items())),
            "status": artifact["status"]}


def replay(run_dir, scratch, mode, frames=None):
    manifest = json.loads((run_dir / "manifest.json").read_bytes())
    run_id, task_id = manifest["run_id"], manifest["task_id"]
    approved = tuple(manifest["approved_check_ids"])
    allowed = set(read_task(task_id)[1].allowed_change_paths)
    store = RunStore(scratch / mode / run_id, run_id)
    shutil.copytree(run_dir / "artifacts", store.root / "artifacts")
    artifacts = store.root / "artifacts"
    ledger = EvidenceLedger(store)
    observer = Observer(store, ledger)
    stored_checks = {c.check_result_id: c for c in rows(run_dir / "checks.jsonl", CheckResult)}
    records = sorted(rows(run_dir / "evidence.jsonl", EvidenceRecord), key=lambda r: r.sequence)
    snapshots, cursors, turn_snapshot, agreement = {}, {}, {}, []
    for record in records:
        if record.kind == "FAILURE":
            continue
        if record.kind == "TEST":
            old = stored_checks[record.payload["check_result_id"]]
            if old.snapshot_id not in snapshots:
                snapshots[old.snapshot_id] = snapshot_ref(artifacts, old.snapshot_id)
            check = old if mode == "stored" else frames(task_id, run_id, old, snapshots[old.snapshot_id], artifacts)
            if mode != "stored":
                agreement.append({"check_id": old.check_id, "turn_id": record.turn_id,
                                  "stored": old.status, "frames": check.status})
            observer.collect_check(check, record.turn_id)
            if record.turn_id != "baseline":
                turn_snapshot[record.turn_id] = snapshots[old.snapshot_id]
        else:
            ledger.append_batch((replace(record, sequence=0),))
        cursors[record.turn_id] = ledger.cursor

    decisions = []
    for turn_id, snapshot in turn_snapshot.items():
        view = ledger.view(cursors[turn_id])
        detection = detect(view, snapshot, turn_id, approved)
        row = {"turn_id": turn_id, "trigger_ids": [s.kind for s in detection.signals]}
        if detection.primary:
            history = {}
            for check in view.checks:
                history.setdefault(check.snapshot_id, snapshots[check.snapshot_id])
            flat = diagnose(detection, view, snapshot, approved)
            v2 = mode == "frames-v2"
            graph, receipt = service.update(snapshot, history, view, detection, approved=approved, store=store,
                                            unittest_classes=v2 and POLICY_V2.unittest_classes)
            restrict = v2 and POLICY_V2.restrict_to_allowed_paths
            strategy = controller.select(detection, graph, approved,
                                         changed_paths={r.payload["path"] for r in flat.changes},
                                         allowed_paths=allowed if restrict else None)
            row.update(strategy=strategy.strategy_id, targets=list(strategy.targets), fallback=strategy.fallback,
                       targets_allowed=all(t in allowed for t in strategy.targets) if strategy.targets else None,
                       graph_id=receipt["graph_id"], trace_id=receipt["trace_id"],
                       repository_count=len(receipt["repository_ids"]),
                       candidates=len(graph.candidates),
                       localized=sum(bool(c["localized"]) for c in graph.candidates),
                       alternatives=sum(bool(c["alternative"]) for c in graph.candidates),
                       changed_paths=sorted({r.payload["path"] for r in flat.changes}),
                       **graph_counts(store, receipt))
        decisions.append(row)
    return {"run_id": run_id, "task_id": task_id, "condition": manifest["condition"], "decisions": decisions,
            "check_agreement": agreement}


def stored_decisions(run_dir):
    path = run_dir / "interventions.jsonl"
    events = [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []
    return [e for e in events if e["event"] == "DECIDED"]


def fidelity(run_dir, replayed):
    """The stored-check replay must reproduce each stored DECIDED event in order."""
    triggered = [d for d in replayed["decisions"] if d["trigger_ids"]]
    stored = stored_decisions(run_dir)
    problems = []
    for index, event in enumerate(stored):
        if index >= len(triggered):
            problems.append("missing_decision")
            continue
        mine = triggered[index]
        if mine["trigger_ids"] != event["trigger_ids"] or mine["strategy"] != event["strategy"]:
            problems.append("trigger_or_strategy")
        graph = event.get("graph")
        if graph and (graph["graph_id"], graph["trace_id"]) != (mine["graph_id"], mine["trace_id"]):
            problems.append("graph_identity")
    return {"stored_decisions": len(stored), "graph_identities_compared": sum(bool(e.get("graph")) for e in stored),
            "problems": problems}


def summarize(runs):
    first = [run["frames"]["first"] for run in runs if run["frames"]["first"]]
    stored_first = [run["stored"]["first"] for run in runs if run["stored"]["first"]]
    agreement = [row for run in runs for row in run["frames"]["check_agreement"]]

    def tally(decisions):
        typed = [d for d in decisions if d["strategy"] != "GENERIC_RETRY"]
        return {"decision_states": len(decisions),
                "strategies": dict(sorted(Counter(d["strategy"] for d in decisions).items())),
                "typed": len(typed),
                "with_fails_at": sum(d["edges"]["FAILS_AT"] > 0 for d in decisions),
                "with_tests_target": sum(d["edges"]["TESTS_TARGET"] > 0 for d in decisions),
                "with_localized_candidate": sum(d["localized"] > 0 for d in decisions),
                "typed_targets_outside_allowed_paths": sum(d["targets_allowed"] is False for d in typed),
                "fallbacks": dict(sorted(Counter(d["fallback"] for d in decisions if d["fallback"]).items())),
                "triggers": dict(sorted(Counter("+".join(d["trigger_ids"]) for d in decisions).items()))}

    return {"runs": len(runs),
            "fidelity_problems": sum(len(run["fidelity"]["problems"]) for run in runs),
            "stored_decisions_reproduced": sum(run["fidelity"]["stored_decisions"] for run in runs),
            "graph_identities_compared": sum(run["fidelity"]["graph_identities_compared"] for run in runs),
            "check_status_agreement": {"compared": len(agreement),
                                       "same": sum(r["stored"] == r["frames"] for r in agreement)},
            "first_decision": {"stored_counts_checks": tally(stored_first), "frames_checks": tally(first),
                               "frames_checks_policy_v2": tally([run["frames-v2"]["first"] for run in runs
                                                                 if run["frames-v2"]["first"]])},
            "later_decisions_frames": tally([d for run in runs for d in run["frames"]["later"]]),
            "later_decisions_frames_policy_v2": tally([d for run in runs for d in run["frames-v2"]["later"]])}


def analyse(experiment, scratch, frames):
    root = Path(experiment)
    runs = []
    for run_dir in sorted((root / "runs").iterdir()):
        checks = rows(run_dir / "checks.jsonl", CheckResult)
        if not checks or any(c.parser_id != COUNTS_PARSER for c in checks):
            continue
        result = {}
        for mode in ("stored", "frames", "frames-v2"):
            replayed = replay(run_dir, scratch, mode, frames)
            triggered = [d for d in replayed["decisions"] if d["trigger_ids"]]
            result[mode] = {"first": triggered[0] if triggered else None, "later": triggered[1:],
                            "check_agreement": replayed["check_agreement"]}
            if mode == "stored":
                result["fidelity"] = fidelity(run_dir, replayed)
        runs.append({"run_id": run_dir.name, "task_id": replayed["task_id"], "condition": replayed["condition"],
                     **result})
    return {"experiment": root.name, "summary": summarize(runs), "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", action="append", help="stored experiment directory (repeatable)")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    from benchmarks.smoke import docker_worker

    identity = docker_worker.identity()
    if POLICY_V2.public_check_parser != public_frames.PARSER:
        raise SystemExit("policy v2 names a public checker this replay does not run")
    frames = FrameChecks(identity)
    report = {"schema_version": "1.0", "kind": "X0A_GRAPH_REPLAY", "model_calls": 0,
              "frames_parser": public_frames.PARSER, "frames_worker_sha256": public_frames.WORKER_SHA256,
              "policy_v2": {"version_id": POLICY_V2.version_id, "config_sha256": POLICY_V2_SHA256},
              "docker_image_id": identity["image_id"], "experiments": []}
    with TemporaryDirectory(prefix="aah-x0-replay-") as temp:
        for experiment in args.experiment or EXPERIMENTS:
            report["experiments"].append(analyse(experiment, Path(temp) / Path(experiment).name, frames))
    report["frames_check_runs"] = frames.calls
    body = canonical_json_bytes(report)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "x0a-graph-replay.json").write_bytes(body)
    for item in report["experiments"]:
        print(item["experiment"], json.dumps(item["summary"], ensure_ascii=False))
    print("sha256", sha256_bytes(body))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
