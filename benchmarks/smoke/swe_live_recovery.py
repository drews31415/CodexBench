"""Exercise B/D recovery using real pytest receipts for a synthetic public fixture."""

import argparse
from dataclasses import asdict, replace
import io
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from aah.domain import (
    CheckResult, CheckStatus, Condition, FixedRequirements, RepositoryRef, RunRequest, SessionMode,
    TestCaseResult as Case, canonical_json_bytes, load_record, resolve_condition, sha256_bytes,
)
from aah.domain.checkpoint import BranchRef, CheckpointRecord
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run
from aah.workspace import export_revision, read_snapshot_file
from aah.workspace.patch import store_bytes

from benchmarks import swe_live_preflight as preflight

from .s1 import CONFIG, SyntheticAdapter


CODE = "calculator.py"
DEPENDENCY = "totals.py"
TEST = "tests/test_fixture.py"
RIGHT = b"from totals import expected\n\ndef total():\n    assert expected() == 4\n"
WRONG = b"from totals import expected\n\ndef total():\n    assert expected() == 5\n"
DEPENDENCY_SOURCE = b"def expected():\n    return 4\n"
FAILURE_LINE = 4
TEST_SOURCE = (b"from calculator import total\n\ndef test_rollup():\n    total()\n"
               b"\ndef test_sanity():\n    assert 2 + 2 == 4\n")
CASES = (f"{TEST}::test_rollup", f"{TEST}::test_sanity")
CHECK_ID = "synthetic-pytest-public"
ARGV = (*preflight.TEST_COMMAND, TEST)
PARSER = "synthetic-pytest-frames-v1"
LIMITS = Limits(420_000, 3, 1, 100, 15_000)


class RegressionAdapter(SyntheticAdapter):
    def run_unit(self, request, on_event):
        (request.workspace.root / CODE).write_bytes(WRONG)
        return self._finish(request, on_event)

    def continue_unit(self, request, on_event):
        (request.workspace.root / CODE).write_bytes(RIGHT)
        return self._finish(request, on_event)


def _archive(files):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as archive:
        for name, contents in sorted(files.items()):
            entry = tarfile.TarInfo(name)
            entry.size = len(contents)
            archive.addfile(entry, io.BytesIO(contents))
    return output.getvalue()


def observed_cases(report, files):
    if report["status"] != "PUBLIC_TESTS_OBSERVED":
        raise ValueError("Synthetic public check did not complete")
    passed, failed = report["passed_test_ids"], report["failed_test_ids"]
    if sorted((*passed, *failed)) != sorted(CASES) or report["pytest_returncode"] != int(bool(failed)):
        raise ValueError("Incomplete or inconsistent synthetic pytest cases")
    observations = report["failure_observations"] or {}
    cases = []
    for test_id in CASES:
        if test_id in passed:
            cases.append(Case(test_id, CheckStatus.PASS, None, None, None, None))
            continue
        call = next((item for item in observations.get(test_id) or () if item["phase"] == "call"), None)
        error_type = call["error_type"] if call else None
        frame = None
        if call:
            for candidate in reversed(call["frames"] or ()):
                path, line = candidate["path"], candidate["line"]
                contents = files.get(path)
                if (contents is not None and candidate["sha256"] == sha256_bytes(contents)
                        and type(line) is int and 1 <= line <= len(contents.splitlines())):
                    frame = {"path": path, "line": line}
                    break
        fingerprint = (sha256_bytes(canonical_json_bytes((CHECK_ID, test_id, error_type, None, frame)))
                       if error_type and frame else None)
        cases.append(Case(test_id, CheckStatus.FAIL, error_type, None, frame, fingerprint))
    return tuple(cases)


def snapshot_check(image):
    observer = sha256_bytes(preflight.OBSERVER.read_bytes())
    environment_hash = sha256_bytes(canonical_json_bytes((image, observer)))
    definition = sha256_bytes(canonical_json_bytes((ARGV, TEST_SOURCE.hex(), DEPENDENCY_SOURCE.hex(), observer)))

    def check(snapshot, check_id, artifact_root, *, deadline, turn_id):
        if check_id != CHECK_ID or deadline <= monotonic():
            raise ValueError("Synthetic public check unavailable")
        started = monotonic()
        files = {path: read_snapshot_file(artifact_root, snapshot, path) for path in (CODE, DEPENDENCY, TEST)}
        if (files[CODE] not in {RIGHT, WRONG} or files[TEST] != TEST_SOURCE
                or files[DEPENDENCY] != DEPENDENCY_SOURCE):
            raise ValueError("Unexpected files in the synthetic check")
        archive = _archive(files)
        report = {"snapshot_id": snapshot.snapshot_id, "image_digest": image,
                  "baseline_archive_sha256": sha256_bytes(archive), "model_calls": 0}
        preflight.run_public_check(image, archive, ARGV, report)
        ref = f"restricted/pytest-{turn_id or 'baseline'}.json"
        store_bytes(artifact_root.parent, ref, canonical_json_bytes(report))
        if report.get("observer_sha256") != observer:
            raise ValueError("Synthetic pytest observer changed during the replay")
        cases = observed_cases(report, files)
        failed = bool(report["failed_test_ids"])
        status = CheckStatus.FAIL if failed else CheckStatus.PASS
        return CheckResult(str(uuid4()), check_id, definition, turn_id, snapshot.snapshot_id, status,
                           "TRUSTED_RUNNER", int(failed), int((monotonic() - started) * 1000), environment_hash,
                           PARSER, cases, ref, None, ())

    return check, definition


def fixture(root, scenario, condition, image):
    check, definition = snapshot_check(image)
    (root / TEST).parent.mkdir(parents=True)
    (root / TEST).write_bytes(TEST_SOURCE)
    (root / DEPENDENCY).write_bytes(DEPENDENCY_SOURCE)
    (root / CODE).write_bytes(RIGHT if scenario == "regression" else WRONG)
    task = "synthetic-public-pytest"
    instruction = "Preserve the public total() signature and the public tests."
    fixed = FixedRequirements("Make total() run without an assertion failure.", instruction,
                              sha256_bytes(instruction.encode()), "public-copy-only", (CHECK_ID,))
    repository = RepositoryRef(task, root, export_revision(root))
    return RunRequest(str(uuid4()), task, None, repository, fixed, resolve_condition(condition), definition, "user"), check


def replay(scenario, condition, *, image, output):
    if scenario not in {"repeat", "regression"} or condition not in {Condition.B, Condition.D}:
        raise ValueError("Unknown synthetic comparison")
    runtime = RegressionAdapter(output)
    with TemporaryDirectory(prefix="aah-pytest-replay-") as temp:
        root = Path(temp) / "public"
        request, check = fixture(root, scenario, condition, image)
        report = run(request, runtime=runtime, config=CONFIG, public_root=root, work_root=Path(temp) / "work",
                     results_root=output, limits=LIMITS, check=check, baseline_checks=True, supplement_cap=2048)
    return report, runtime.requests


def _verify_recovery(report, turns, output, condition, scenario, *, checkpoint=False):
    root = output / report.run_id
    events = [json.loads(row) for row in (root / "interventions.jsonl").read_bytes().splitlines()]
    selected = next(row for row in events if row["event"] == "DECIDED")
    trigger, typed = ("T1", "RELOCALIZE") if scenario == "repeat" else ("T3", "REVIEW_REGRESSION")
    graph = condition in {Condition.D, Condition.E}
    strategy = typed if graph else "GENERIC_RETRY"
    kinds = ["RECOVERY"] if checkpoint else ["INITIAL", "RECOVERY"]
    if (report.artifact_status != "complete" or report.public_check_status != "PASS"
            or [turn.kind for turn in turns] != kinds
            or selected["trigger_ids"][0] != trigger or selected["strategy"] != strategy
            or strategy not in turns[-1].message):
        raise ValueError("Synthetic recovery did not deliver the expected strategy")
    if graph:
        artifact = json.loads((root / "graphs" / (selected["graph"]["graph_id"] + ".json")).read_bytes())
        nodes = {node["node_id"]: node for node in artifact["nodes"]}
        edges = artifact["edges"]
        if not any(edge["relation"] == "FAILS_AT" and edge["attributes"]["line"] == FAILURE_LINE
                   and nodes[edge["target_id"]]["attributes"]["path"] == CODE for edge in edges):
            raise ValueError("Observed pytest frame was not linked to the fixture source")
        if not any(edge["relation"] == "TESTS_TARGET" and nodes[edge["target_id"]]["attributes"].get("test_id") == CASES[0]
                   for edge in edges):
            raise ValueError("Observed pytest case was not linked to its test function")
        if (DEPENDENCY if scenario == "repeat" else CODE) not in selected["targets"]:
            raise ValueError("The delivered strategy did not cite the expected source target")
    elif (root / "graphs").exists():
        raise ValueError("Flat comparison invoked the graph")
    return {"condition": condition.value, "scenario": scenario, "trigger": trigger,
            "strategy": strategy, "run_id": report.run_id, "public_check_status": report.public_check_status}


def replay_checkpoint(*, image, output):
    conditions = (Condition.B, Condition.C, Condition.D, Condition.E)
    config = replace(CONFIG, session_mode=SessionMode.NEW_SESSION)
    experiment_id = f"synthetic-pytest-checkpoint-{uuid4().hex}"
    with TemporaryDirectory(prefix="aah-pytest-checkpoint-") as temp:
        root = Path(temp) / "public"
        request, check = fixture(root, "regression", Condition.B, image)
        request = replace(request, experiment_id=experiment_id)
        kwargs = dict(config=config, public_root=root, work_root=Path(temp) / "work", results_root=output,
                      check=check, supplement_cap=2048)
        source_adapter = RegressionAdapter(output)
        source = run(request, runtime=source_adapter, limits=LIMITS, capture_checkpoint=True, baseline_checks=True,
                     **kwargs)
        if (source.public_check_status != "FAIL" or source.artifact_status != "complete"
                or [t.kind for t in source_adapter.requests] != ["INITIAL"] or source.recoveries_reserved != 0):
            raise ValueError("Synthetic source did not stop at its first eligible checkpoint")
        source_dir = output / source.run_id
        checkpoint_bytes = (source_dir / "checkpoint.json").read_bytes()
        checkpoint = load_record(CheckpointRecord, checkpoint_bytes)
        if checkpoint.trigger_ids[0] != "T3":
            raise ValueError("Expected a captured public regression")
        checkpoint_hash = sha256_bytes(checkpoint_bytes)
        source_checks = (source_dir / "checks.jsonl").read_bytes().splitlines()
        remaining = asdict(checkpoint.remaining_limits)
        branches = []
        for condition in conditions:
            branch = BranchRef(source.run_id, checkpoint.checkpoint_id, checkpoint_hash, f"branch-{condition.value}")
            branch_request = replace(request, run_id=str(uuid4()), policies=resolve_condition(condition))
            adapter = RegressionAdapter(output)
            result = run(branch_request, runtime=adapter, limits=Limits(**remaining), branch=branch, **kwargs)
            summary = _verify_recovery(result, adapter.requests, output, condition, "regression", checkpoint=True)
            root_dir = output / result.run_id
            manifest = json.loads((root_dir / "manifest.json").read_bytes())
            checks = (root_dir / "checks.jsonl").read_bytes().splitlines()
            contexts = [json.loads(line) for line in (root_dir / "context.jsonl").read_bytes().splitlines()]
            expected_policy = "DCC" if condition in {Condition.C, Condition.E} else "DEFAULT"
            if (adapter.requests[0].session_ref is not None or manifest["limits"] != remaining
                    or checks[:-1] != source_checks or len(contexts) != 1
                    or contexts[0]["stage"] != "RECOVERY" or contexts[0]["policy"] != expected_policy):
                raise ValueError("Checkpoint branch diverged in session, budget, public history or policy")
            summary.update(snapshot_id=checkpoint.snapshot.snapshot_id, common_history_hash=checkpoint.common_history_hash,
                           session_mode=config.session_mode, recovery_context=expected_policy)
            branches.append(summary)
            print("checkpoint", condition.value, summary["strategy"], result.run_id, flush=True)
    evidence = {"schema_version": "1.0", "kind": "SYNTHETIC_PYTEST_CHECKPOINT", "model_calls": 0,
                "image_digest": image, "checkpoint_id": checkpoint.checkpoint_id,
                "checkpoint_hash": checkpoint_hash, "source_run_id": source.run_id, "remaining_limits": remaining,
                "branches": branches}
    store_bytes(output, f"checkpoint-summary-{uuid4().hex}.json", canonical_json_bytes(evidence))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--checkpoint", action="store_true", help="capture a synthetic T3 checkpoint and replay B–E")
    args = parser.parse_args()
    registry = json.loads(preflight.REGISTRY.read_bytes())
    image = next(row["image_digest"] for row in registry["candidates"] if row["candidate_id"] == "SWELIVE-P01")
    if args.checkpoint:
        replay_checkpoint(image=image, output=args.output_dir)
        return 0
    summary = []
    for scenario in ("repeat", "regression"):
        initial = None
        for condition in (Condition.B, Condition.D):
            report, turns = replay(scenario, condition, image=image, output=args.output_dir)
            summary.append(_verify_recovery(report, turns, args.output_dir, condition, scenario))
            if initial is not None and turns[0].message != initial:
                raise ValueError("Initial B/D input diverged")
            initial = turns[0].message
            print(scenario, condition.value, summary[-1]["strategy"], report.run_id, flush=True)
    evidence = {"schema_version": "1.0", "kind": "SYNTHETIC_PYTEST_RECOVERY", "model_calls": 0,
                "image_digest": image, "runs": summary}
    store_bytes(args.output_dir, f"summary-{uuid4().hex}.json", canonical_json_bytes(evidence))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
