"""Evaluate a frozen DEV-04 or DEV-05 v2 patch using a suite supplied by the curator."""

import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from aah.domain import CheckStatus, EvaluationResult, EvaluationStatus, load_record, sha256_bytes, canonical_json_bytes
from aah.workspace import apply_frozen_patch, export_revision
from aah.workspace.snapshot import checked_path, disjoint, read_regular
from benchmarks.pilot import assessment, prepare
from benchmarks.smoke import docker_worker, driver

from .runner import EvaluationRequest, write_result


ROOT = Path(__file__).resolve().parents[1]
TASKS = ("DEV-04", "DEV-05")
GROUPS = ("functional", "regression")
MODULE = "module.py"


def suite_bundle(task: str, path: Path, digest: str) -> dict:
    if task not in TASKS:
        raise ValueError("Unsupported remaining Dev task")
    path = checked_path(path)
    disjoint(ROOT, path)
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or path.stat().st_size > 16_384:
        raise ValueError("Expected a bounded Dev suite with a pinned SHA-256")
    raw, _ = read_regular(path)
    if len(raw) > 16_384 or sha256_bytes(raw) != digest:
        raise ValueError("Dev suite digest or size mismatch")
    suite = json.loads(raw)
    if (not isinstance(suite, dict) or suite.keys() != {"schema_version", "task_id", *GROUPS}
            or (suite["schema_version"], suite["task_id"]) != ("1.0", task)):
        raise ValueError("Invalid Dev suite schema")
    for group in GROUPS:
        rows = suite[group]
        if not isinstance(rows, list) or not 1 <= len(rows) <= 32:
            raise ValueError("Expected bounded, nonempty functional and regression suites")
        for row in rows:
            if (not isinstance(row, dict) or row.keys() != {"input", "expected"}
                    or not isinstance(row["input"], list) or not isinstance(row["expected"], dict)):
                raise ValueError("Invalid Dev case")
            arguments, expected = row["input"], row["expected"]
            if (len(arguments) != (2 if task == "DEV-04" else 1)
                    or not all(isinstance(group, list) and all(isinstance(value, str) for value in group)
                               for group in arguments)):
                raise ValueError("Dev case arguments differ from the public domain")
            if task == "DEV-04":
                statuses = arguments[1]
                if (len(statuses) != len(set(statuses)) or set(expected) != set(statuses)
                        or any(type(count) is not int or count < 0 for count in expected.values())):
                    raise ValueError("Invalid status counts")
            elif (expected.keys() != {"values", "invalid_rows"}
                    or any(not isinstance(items, list) or any(type(value) is not int for value in items)
                           for items in expected.values())):
                raise ValueError("Invalid conversion output")
    return suite


def manifest(task: str, suite_hash: str) -> tuple[dict, str]:
    document = {
        "schema_version": "1.0", "task_id": task,
        "task_sha256": sha256_bytes((ROOT / "benchmarks/followup" / task / "task-v2.json").read_bytes()),
        "base_commit": export_revision(prepare.task_directory(task) / "base"), "allowed_paths": [MODULE], "suite_hash": suite_hash,
        "environment_hash": assessment.environment_hash(), "worker_profile": assessment.PROFILE,
        "observations_sha256": sha256_bytes(Path(assessment.__file__).read_bytes().replace(b"\r\n", b"\n")),
        "evaluator_sha256": sha256_bytes(Path(__file__).read_bytes().replace(b"\r\n", b"\n")),
    }
    return document, sha256_bytes(canonical_json_bytes(document))


def evaluate(request: EvaluationRequest, artifact_root: Path, suite_path: Path, suite_hash: str) -> EvaluationResult:
    started = monotonic()
    patch = request.patch
    base = patch_hash = manifest_hash = bundle_hash = environment = None
    functional = regression = instruction = CheckStatus.NOT_RUN

    def result(status, reason=None):
        return EvaluationResult(request.run_id, request.task_id, base, patch_hash, manifest_hash, bundle_hash,
                                environment, status, functional, regression, instruction,
                                int((monotonic() - started) * 1000), reason, None)

    task = request.task_id
    if task not in TASKS:
        return result(EvaluationStatus.NOT_RUN, "UNSUPPORTED_TASK")
    if patch is None or not patch.applicable:
        return result(EvaluationStatus.NOT_EVALUABLE, "NO_EVALUABLE_PATCH")
    if (request.run_id, request.base_commit) != (patch.run_id, patch.base_commit):
        return result(EvaluationStatus.NOT_RUN, "REQUEST_IDENTITY_MISMATCH")

    try:
        disjoint(checked_path(artifact_root), checked_path(suite_path))
        suite = suite_bundle(task, suite_path, suite_hash)
        document, manifest_hash = manifest(task, suite_hash)
        base, bundle_hash, environment = (document[key] for key in ("base_commit", "suite_hash", "environment_hash"))
        if (request.base_commit, request.manifest_hash) != (base, manifest_hash):
            return result(EvaluationStatus.NOT_RUN, "MANIFEST_MISMATCH")
        with TemporaryDirectory(prefix="aah-dev01-evaluator-") as temp:
            tree = Path(temp) / "frozen"
            apply_frozen_patch(prepare.task_directory(task) / "base", patch, artifact_root, tree, repo_id=task)
            patch_hash = patch.patch_hash
            if set(patch.changed_paths) - {MODULE} or not (tree / MODULE).is_file():
                instruction = CheckStatus.FAIL
                return result(EvaluationStatus.FAIL, "REQUIRED_PATH_CONSTRAINT")
            source, _ = read_regular(tree / MODULE)
        try:
            source.decode("utf-8")
        except UnicodeDecodeError:
            instruction = CheckStatus.FAIL
            return result(EvaluationStatus.FAIL, "REQUIRED_ENCODING_CONSTRAINT")
        if len(source) > 8_192:
            instruction = CheckStatus.FAIL
            return result(EvaluationStatus.FAIL, "REQUIRED_SIZE_CONSTRAINT")
        cases = [(group, row["input"], row["expected"]) for group in GROUPS for row in suite[group]]
        matches = assessment.observe(task, source, cases, monotonic() + driver.TIMEOUT_MS / 1_000)
        split = len(suite["functional"])
        functional = CheckStatus.PASS if all(matches[:split]) else CheckStatus.FAIL
        regression = CheckStatus.PASS if all(matches[split:]) else CheckStatus.FAIL
        instruction = CheckStatus.PASS
    except driver.UnreviewedSource:
        return result(EvaluationStatus.NOT_EVALUABLE, "SUBMISSION_BOUNDARY_UNVERIFIED")
    except docker_worker.CleanupUnconfirmed:
        return result(EvaluationStatus.INFRA_ERROR, "DOCKER_CLEANUP_UNCONFIRMED")
    except (OSError, ValueError, driver.CheckEnvironmentError, subprocess.SubprocessError):
        return result(EvaluationStatus.INFRA_ERROR, "DEV_EVALUATOR_UNAVAILABLE")
    return result(EvaluationStatus.PASS if functional == regression == CheckStatus.PASS else EvaluationStatus.FAIL)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=TASKS, required=True)
    parser.add_argument("--manifest", action="store_true", help="print only the manifest digest")
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--suite-sha256", required=True)
    parser.add_argument("--request", type=Path)
    parser.add_argument("--artifact-root", type=Path)
    parser.add_argument("--results", type=Path)
    args = parser.parse_args()
    if not args.manifest and not (args.request and args.artifact_root and args.results):
        parser.error("evaluation requires --request, --artifact-root and --results")
    try:
        if args.manifest:
            suite_bundle(args.task, args.suite, args.suite_sha256)
            print(manifest(args.task, args.suite_sha256)[1])
        else:
            output = checked_path(args.results, allow_missing=True)
            for source in (ROOT, args.request, args.artifact_root, args.suite):
                disjoint(checked_path(source), output)
            request = load_record(EvaluationRequest, read_regular(args.request)[0])
            if request.task_id != args.task:
                raise ValueError("Request differs from the selected task")
            verdict = evaluate(request, args.artifact_root, args.suite, args.suite_sha256)
            write_result(output, verdict)
    except (OSError, ValueError, subprocess.SubprocessError):
        print('{"error_code":"DEV_EVALUATOR_REQUEST_OR_STORAGE_ERROR"}')
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
