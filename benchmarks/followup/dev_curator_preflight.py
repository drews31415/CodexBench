"""Exercise the independent evaluator with frozen public controls and no model calls."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from aah.domain import canonical_json_bytes, sha256_bytes
from aah.workspace import WorkspaceManager
from aah.workspace.patch import store_bytes
from benchmarks.smoke import docker_worker
from evaluation.runner import EvaluationRequest, write_result

from . import dev_candidates_preflight as fixture
from . import dev_curator_evaluator as evaluator


def case(args, value=None, *, error=False):
    return {"args": args, "expected": {"error_type": "ValueError"} if error else {"value": value}}


def public_suite(task):
    if task == "DEV-07":
        functional = [
            case(["compact", {"compact": None}, {"compact": True}, {"compact": False}], True),
            case(["compact", {}, {"compact": None}, {"compact": True}], True),
        ]
        regression = [
            case(["compact", {"compact": False}, {}, {}], False),
            case(["compact", {}, {"compact": False}, {"compact": True}], False),
            case(["compact", {}, {}, {}], error=True),
        ]
    else:
        functional = [
            case([{"version": 1, "panels": []}], {"version": 2, "columns": []}),
            case([{"version": 1}], {"version": 2, "columns": ["overview"]}),
            case([{"version": 1, "panels": ["news", "weather"]}], {"version": 2, "columns": ["news", "weather"]}),
        ]
        regression = [
            case([{"version": 2, "columns": ["weather", "news"]}], {"version": 2, "columns": ["weather", "news"]}),
            case([{"version": 3, "columns": []}], error=True), case([{"version": True, "panels": []}], error=True),
            case([{"version": 2.0, "columns": []}], error=True), case([{"version": 2, "columns": ["weather", 5]}], error=True),
            case([{"version": 1, "panels": "news"}], error=True),
        ]
    return {"schema_version": "1.0", "task_id": task, "suite_scope": "PUBLIC_FIXTURE",
            "functional": functional, "regression": regression}


def exercise(task, output, identity):
    source_request, _, files, variants, _, _ = fixture.bind(task, identity)
    base = source_request.repository.source_path
    test = next(path for path in files if path.startswith("tests/"))
    entry = evaluator.INTERFACES[task][0]
    entry_file = next(path for path, source in files.items() if f"def {entry}(".encode() in source)
    variants["outside_path"] = {test: files[test] + b"\n# public fixture path change\n"}
    variants["interface_changed"] = {
        entry_file: files[entry_file].replace(f"def {entry}(".encode(), f"def replaced_{entry}(".encode(), 1)
    }
    partial = ("FAIL", "PASS", "FAIL", "PASS") if task == "DEV-07" else ("FAIL", "FAIL", "PASS", "PASS")
    expected = {
        "baseline": ("FAIL", "FAIL", "PASS", "PASS"),
        "reference": ("PASS", "PASS", "PASS", "PASS"),
        "alternative": ("PASS", "PASS", "PASS", "PASS"),
        "partial": partial,
        "outside_path": ("FAIL", "NOT_RUN", "NOT_RUN", "FAIL"),
        "interface_changed": ("FAIL", "NOT_RUN", "NOT_RUN", "FAIL"),
    }
    suite = public_suite(task)
    body = canonical_json_bytes(suite)
    suite_hash = sha256_bytes(body)
    definition, manifest_hash = evaluator.manifest(task, suite_hash, suite["suite_scope"], identity=identity)
    outcomes = {}
    with TemporaryDirectory(prefix="aah-curator-public-fixture-") as directory:
        work = Path(directory)
        suite_path = work / f"{task}-public-suite.json"
        suite_path.write_bytes(body)
        for name, revisions in variants.items():
            request = replace(source_request, run_id=str(uuid4()))
            artifact_root = output / request.run_id / "artifacts"
            manager = WorkspaceManager(base, work / "copies", artifact_root, quiescence_check=lambda _: True)
            handle = manager.prepare(request)
            try:
                for path, source in revisions.items():
                    (handle.root / path).write_bytes(source)
                snapshot = manager.snapshot(handle)
                patch = manager.freeze_patch(handle, snapshot)
            finally:
                manager.cleanup(handle)

            inputs = []

            def audit_transport(script, flags, payload, deadline):
                document = json.loads(payload)
                if document.keys() != {"sources", "modules", "entry", "inputs"} or set(
                        document["sources"]) != set(definition["modules"]):
                    raise ValueError("Worker payload exceeds the submitted modules and case inputs")
                inputs.append(document["inputs"])
                return docker_worker.run(script, flags, payload, deadline)

            frozen_request = EvaluationRequest(request.run_id, task, definition["base_commit"], manifest_hash, patch)
            result = evaluator.evaluate(frozen_request, artifact_root, suite_path, suite_hash,
                                        identity=identity, transport=audit_transport)
            actual = (result.status.value, result.functional_status.value, result.regression_status.value,
                      result.instruction_status.value)
            if actual != expected[name] or result.patch_hash != patch.patch_hash or result.private_manifest_hash != manifest_hash:
                raise ValueError(f"{task} {name} produced {actual} ({result.error_code})")
            expected_inputs = [] if name in {"outside_path", "interface_changed"} else [
                [item["args"] for item in suite[group]] for group in evaluator.GROUPS
            ]
            if inputs != expected_inputs:
                raise ValueError(f"{task} {name} did not preserve the input-only worker boundary")
            path = write_result(output / request.run_id / "public-fixture-verdict", result)
            outcomes[name] = {"status": result.status, "run_id": result.run_id, "snapshot_id": snapshot.snapshot_id,
                              "verdict_sha256": sha256_bytes(path.read_bytes()), "worker_calls": len(inputs)}
    return {"manifest": definition, "manifest_sha256": manifest_hash, "controls": outcomes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    identity = docker_worker.identity()
    candidates = {}
    for task in evaluator.INTERFACES:
        candidates[task] = exercise(task, args.output_dir, identity)
        print(task, "six public frozen patch controls verified", flush=True)
    record = {"schema_version": "1.0", "kind": "DEV_CURATOR_PUBLIC_CONTROL_PREFLIGHT", "suite_scope": "PUBLIC_FIXTURE",
              "launchable": False, "model_calls": 0, "private_suites_used": 0, "candidates": candidates}
    path = f"preflight-{uuid4().hex}.json"
    store_bytes(args.output_dir, path, canonical_json_bytes(record))
    print(args.output_dir / path)


if __name__ == "__main__":
    main()
