"""Curator-side DEV-06 frozen-patch evaluator. The curator provides the restricted suite."""

import argparse
import json
from math import isclose, isfinite
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from aah.domain import CheckStatus, EvaluationResult, EvaluationStatus, canonical_json_bytes, load_record, sha256_bytes
from aah.workspace import WorkspaceError, apply_frozen_patch, export_revision
from aah.workspace.snapshot import checked_path, disjoint, read_regular
from benchmarks.followup import dev06_worker
from benchmarks.smoke import docker_worker

from .runner import EvaluationRequest, write_result


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "benchmarks/followup/DEV-06/base"
FLAGS = ("-I", "-S", "-B")
GROUPS = ("functional", "regression")
PROFILE = "dev06-curator-docker-v1"
FILES = ("temperature.py", "unit_factors.py")
UNITS = {"c", "f", "k", "celsius", "fahrenheit", "kelvin"}


def suite_bundle(path, digest):
    path = checked_path(path)
    disjoint(ROOT, path)
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or path.stat().st_size > 16_384:
        raise ValueError("Expected a bounded curator suite with a pinned SHA-256")
    raw, _ = read_regular(path)
    if sha256_bytes(raw) != digest:
        raise ValueError("Curator suite hash mismatch")
    suite = json.loads(raw)
    if (not isinstance(suite, dict) or suite.keys() != {"schema_version", "task_id", *GROUPS}
            or (suite["schema_version"], suite["task_id"]) != ("1.0", "DEV-06")):
        raise ValueError("Expected the DEV-06 curator suite schema")
    for kind in GROUPS:
        cases = suite[kind]
        if not isinstance(cases, list) or not 1 <= len(cases) <= 32:
            raise ValueError("Expected bounded functional and regression suites")
        for case in cases:
            if not isinstance(case, dict) or case.keys() != {"input", "expected"}:
                raise ValueError("Invalid DEV-06 evaluation vector")
            args = case["input"]
            if (not isinstance(args, list) or len(args) != 3 or type(args[0]) not in {int, float}
                    or not isfinite(args[0]) or type(case["expected"]) not in {int, float}
                    or not isfinite(case["expected"])
                    or any(not isinstance(unit, str) or not unit.isascii() or unit.lower() not in UNITS for unit in args[1:])):
                raise ValueError("Invalid temperature evaluation vector")
    return suite


def manifest(suite_hash, identity, worker):
    environment = sha256_bytes(canonical_json_bytes((PROFILE, identity, FLAGS, sha256_bytes(worker))))
    payload = {"schema_version": "1.0", "task_id": "DEV-06", "base_commit": export_revision(BASE),
               "allowed_paths": FILES, "suite_hash": suite_hash, "environment_hash": environment,
               "evaluator_sha256": sha256_bytes(Path(__file__).read_bytes().replace(b"\r\n", b"\n"))}
    return payload, sha256_bytes(canonical_json_bytes(payload))


def evaluate(request, artifact_root, suite_path, suite_hash, *, identity=None, transport=None):
    started = monotonic()
    patch = request.patch
    patch_hash = base = manifest_hash = bundle_hash = environment = None
    functional = regression = instruction = CheckStatus.NOT_RUN

    def result(status, reason=None):
        return EvaluationResult(request.run_id, request.task_id, base, patch_hash, manifest_hash, bundle_hash,
                                environment, status, functional, regression, instruction,
                                int((monotonic() - started) * 1000), reason, None)

    if request.task_id != "DEV-06":
        return result(EvaluationStatus.NOT_RUN, "UNSUPPORTED_TASK")
    if patch is None or not patch.applicable:
        return result(EvaluationStatus.NOT_EVALUABLE, "NO_EVALUABLE_PATCH")
    try:
        if (request.run_id, request.base_commit) != (patch.run_id, patch.base_commit):
            return result(EvaluationStatus.NOT_RUN, "REQUEST_IDENTITY_MISMATCH")
        disjoint(checked_path(artifact_root), checked_path(suite_path))
        suite = suite_bundle(suite_path, suite_hash)
        worker = Path(dev06_worker.__file__).read_bytes().replace(b"\r\n", b"\n")
        document, manifest_hash = manifest(suite_hash, identity if identity is not None else docker_worker.identity(), worker)
        base, environment, bundle_hash = (document[key] for key in ("base_commit", "environment_hash", "suite_hash"))
        if (request.base_commit, request.manifest_hash) != (base, manifest_hash):
            return result(EvaluationStatus.NOT_RUN, "MANIFEST_MISMATCH")
        with TemporaryDirectory(prefix="aah-dev06-evaluator-") as folder:
            tree = Path(folder) / "frozen"
            apply_frozen_patch(BASE, patch, artifact_root, tree, repo_id="DEV-06")
            patch_hash = patch.patch_hash
            if set(patch.changed_paths) - set(FILES) or not all((tree / name).is_file() for name in FILES):
                instruction = CheckStatus.FAIL
                return result(EvaluationStatus.FAIL, "REQUIRED_PATH_CONSTRAINT")
            sources = {name: read_regular(tree / name)[0] for name in FILES}
        vectors = [row for kind in GROUPS for row in suite[kind]]
        if any(len(source) > 8192 for source in sources.values()):
            return result(EvaluationStatus.NOT_EVALUABLE, "SUBMISSION_BOUNDARY_UNVERIFIED")
        payload = canonical_json_bytes({"sources": {name: value.decode("utf-8") for name, value in sources.items()},
                                        "inputs": [row["input"] for row in vectors]})
        receipt = (transport or docker_worker.run)(worker, FLAGS, payload, monotonic() + 15)
        if receipt.returncode == 2:
            return result(EvaluationStatus.NOT_EVALUABLE, "SUBMISSION_BOUNDARY_UNVERIFIED")
        if receipt.returncode or len(receipt.stdout) > 16_384:
            raise ValueError("Invalid DEV-06 evaluation worker response")
        observations = json.loads(receipt.stdout)
        if (not isinstance(observations, list) or len(observations) != len(vectors)
                or any(not isinstance(row, dict) or row.keys() != {"value", "error_type", "frame"}
                       for row in observations)):
            raise ValueError("Invalid DEV-06 evaluation result shape")
        matches = []
        for case, row in zip(vectors, observations, strict=True):
            value, error, frame = row["value"], row["error_type"], row["frame"]
            if error is None:
                if type(value) not in {int, float} or not isfinite(value) or frame is not None:
                    raise ValueError("Invalid returned temperature")
                matches.append(isclose(value, case["expected"], rel_tol=1e-6, abs_tol=1e-12))
            else:
                if not isinstance(error, str) or not error or value is not None or (frame is not None and not isinstance(frame, dict)):
                    raise ValueError("Invalid candidate exception receipt")
                matches.append(False)
        split = len(suite["functional"])
        functional = CheckStatus.PASS if all(matches[:split]) else CheckStatus.FAIL
        regression = CheckStatus.PASS if all(matches[split:]) else CheckStatus.FAIL
        instruction = CheckStatus.PASS
    except docker_worker.CleanupUnconfirmed:
        return result(EvaluationStatus.INFRA_ERROR, "DOCKER_CLEANUP_UNCONFIRMED")
    except WorkspaceError:
        return result(EvaluationStatus.INFRA_ERROR, "EVALUATION_INPUT_UNVERIFIED")
    except (OSError, ValueError, OverflowError, subprocess.SubprocessError):
        return result(EvaluationStatus.INFRA_ERROR, "DEV06_EVALUATOR_UNAVAILABLE")
    return result(EvaluationStatus.PASS if functional == regression == CheckStatus.PASS else EvaluationStatus.FAIL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", action="store_true", help="print the curator manifest without evaluating a patch")
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--suite-sha256", required=True)
    parser.add_argument("--request", type=Path)
    parser.add_argument("--artifact-root", type=Path)
    parser.add_argument("--results", type=Path)
    args = parser.parse_args()
    if args.manifest:
        suite_bundle(args.suite, args.suite_sha256)
        worker = Path(dev06_worker.__file__).read_bytes().replace(b"\r\n", b"\n")
        document, digest = manifest(args.suite_sha256, docker_worker.identity(), worker)
        print(canonical_json_bytes({**document, "manifest_sha256": digest}).decode("utf-8"))
        return 0
    if not (args.request and args.artifact_root and args.results):
        parser.error("evaluation requires --request, --artifact-root and --results")
    output = checked_path(args.results, allow_missing=True)
    disjoint(ROOT, output)
    disjoint(checked_path(args.artifact_root), output)
    request = load_record(EvaluationRequest, read_regular(checked_path(args.request))[0])
    verdict = evaluate(request, args.artifact_root, args.suite, args.suite_sha256)
    write_result(output, verdict)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
