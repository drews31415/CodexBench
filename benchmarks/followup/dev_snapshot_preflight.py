"""Check the proposed DEV-07/08 public snapshot runner without a model call."""

import argparse
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from aah.domain import canonical_json_bytes, sha256_bytes
from aah.workspace import WorkspaceManager, export_revision
from aah.workspace.patch import store_bytes
from benchmarks.smoke import docker_worker

from . import dev_candidates_preflight as fixture
from .dev_snapshot_checks import public_runner


def validate_snapshots(request, files, variants, check, output):
    task_id = request.task_id
    path, corrected = next(iter(variants["reference"].items()))
    test = next(path for path in files if path.startswith("tests/"))
    partial_result = ("PASS", "FAIL") if task_id == "DEV-07" else ("FAIL", "PASS")
    variants = (
        ("baseline", {}, ("FAIL", "PASS"), None),
        ("partial", variants["partial"], partial_result, None),
        ("previously_unlisted_patch", {path: corrected + b"\n# Public preflight variant\n"}, ("PASS", "PASS"), None),
        ("unsupported_import", {path: corrected + b"\nimport math\n"}, ("NOT_RUN",) * 2,
         "SUBMISSION_BOUNDARY_UNVERIFIED"),
        ("changed_public_test", {test: files[test] + b"\n# Submitted test edit\n"}, ("NOT_RUN",) * 2,
         "PUBLIC_TEST_CHANGED"),
        ("added_file", {"other.py": b"# Outside the submitted module set\n"}, ("NOT_RUN",) * 2,
         "CANDIDATE_FILE_SET_CHANGED"),
    )
    checks = []
    with TemporaryDirectory(prefix="aah-dev-snapshot-") as work:
        manager = WorkspaceManager(request.repository.source_path, Path(work) / "copies",
                                   output / request.run_id / "artifacts", quiescence_check=lambda _: True)
        handle = manager.prepare(request)
        try:
            for name, changes, expected, warning in variants:
                for file, raw in {**files, **changes}.items():
                    (handle.root / file).write_bytes(raw)
                snapshot = manager.snapshot(handle)
                outcomes = [check(snapshot, check_id, manager.artifact_root,
                                  deadline=monotonic() + fixture.TIMEOUT_MS / 1_000, turn_id=name)
                            for check_id in request.fixed.approved_check_ids]
                if (tuple(outcome.status.value for outcome in outcomes) != expected
                        or any(outcome.warnings != ((warning,) if warning else ()) for outcome in outcomes)):
                    raise ValueError(f"{task_id} {name} produced unexpected checks: {outcomes}")
                if any(case.frame is None for outcome in outcomes if outcome.status.value == "FAIL"
                       for case in outcome.test_cases):
                    raise ValueError(f"{task_id} {name} lost its failure location")
                checks.append({"variant": name, "snapshot_id": snapshot.snapshot_id, "checks": outcomes})
        finally:
            manager.cleanup(handle)
    if export_revision(request.repository.source_path) != request.repository.initial_commit:
        raise ValueError("Public baseline changed during snapshot verification")
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    identity = docker_worker.identity()
    candidates = {}
    for task_id in ("DEV-07", "DEV-08"):
        request, _, files, variants, _, _ = fixture.bind(task_id, identity)
        check, evidence = public_runner(task_id, identity=identity)
        request = replace(request, experiment_id=request.experiment_id + "-snapshot-runner",
                          config_hash=sha256_bytes(canonical_json_bytes(evidence)))
        evidence["snapshot_controls"] = validate_snapshots(request, files, variants, check, args.output_dir)
        variant, strategy = ("partial", "REVIEW_REGRESSION") if task_id == "DEV-07" else ("baseline", "RELOCALIZE")
        evidence["synthetic_replay"] = fixture.replay(
            replace(request, run_id=str(uuid4())), check, variants, args.output_dir,
            initial_variant=variant, typed_strategy=strategy)
        candidates[task_id] = evidence
        print(task_id, "six snapshot controls and four synthetic recovery branches verified", flush=True)
    artifact = {"schema_version": "1.0", "kind": "DEV_PUBLIC_SNAPSHOT_RUNNER_PREFLIGHT", "launchable": False,
                "model_calls": 0, "natural_checkpoints": 0, "candidates": candidates}
    path = f"preflight-{uuid4().hex}.json"
    store_bytes(args.output_dir, path, canonical_json_bytes(artifact))
    print(args.output_dir / path)


if __name__ == "__main__":
    main()
