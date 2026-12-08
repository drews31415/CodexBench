"""Evaluate DEV-07/08 frozen patches against a curator-supplied, pinned bundle."""

import argparse
import ast
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from aah.domain import CheckStatus, EvaluationResult, EvaluationStatus, canonical_json_bytes, load_record, sha256_bytes
from aah.workspace import apply_frozen_patch, export_revision
from aah.workspace.snapshot import checked_path, disjoint, read_regular
from benchmarks.smoke import docker_worker
from evaluation.runner import EvaluationRequest, write_result

from . import dev_curator_worker, dev_snapshot_worker


ROOT = Path(__file__).resolve().parents[2]
PUBLIC_DRAFT = ROOT / "configs/followup/dev07-dev08-review-draft.json"
INTERFACES = {
    "DEV-07": ("preview_enabled", ("name", "page", "profile", "defaults")),
    "DEV-08": ("load_layout", ("document",)),
}
GROUPS = ("functional", "regression")
FLAGS = ("-I", "-S", "-B")
TIMEOUT_MS = 15_000
PROFILE = "dev-curator-input-observer-v1"


class UnsupportedCandidate(ValueError):
    pass


def validate_case(task, case):
    if not isinstance(case, dict) or case.keys() != {"args", "expected"}:
        raise ValueError("Expected a curator case with arguments and one outcome")
    args, expected = case["args"], case["expected"]
    if not isinstance(args, list) or not isinstance(expected, dict):
        raise ValueError("Invalid curator case")
    if task == "DEV-07":
        if (len(args) != 4 or not isinstance(args[0], str)
                or not all(isinstance(group, dict) and all(value is None or type(value) is bool for value in group.values())
                           for group in args[1:])):
            raise ValueError("Preview policy arguments differ from the task")
    elif len(args) != 1 or not isinstance(args[0], dict):
        raise ValueError("Layout arguments differ from the task")
    if expected == {"error_type": "ValueError"}:
        return
    if expected.keys() != {"value"}:
        raise ValueError("Invalid curator case outcome")
    value = expected["value"]
    if task == "DEV-07" and type(value) is bool:
        return
    if (task == "DEV-08" and isinstance(value, dict) and value.keys() == {"version", "columns"}
            and type(value["version"]) is int and value["version"] == 2 and isinstance(value["columns"], list)
            and all(isinstance(column, str) for column in value["columns"])):
        return
    raise ValueError("Expected return value differs from the public contract")


def read_suite(task, path, digest):
    path = checked_path(path)
    disjoint(ROOT, path)
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or path.stat().st_size > 16_384:
        raise ValueError("Expected a bounded, pinned curator bundle")
    raw, _ = read_regular(path)
    if len(raw) > 16_384 or sha256_bytes(raw) != digest:
        raise ValueError("Curator bundle hash or size mismatch")
    suite = json.loads(raw)
    if (not isinstance(suite, dict) or suite.keys() != {"schema_version", "task_id", "suite_scope", *GROUPS}
            or (suite["schema_version"], suite["task_id"]) != ("1.0", task)
            or suite["suite_scope"] not in {"PUBLIC_FIXTURE", "CURATOR_RESTRICTED"}):
        raise ValueError("Unexpected curator suite identity or scope")
    canonical_json_bytes(suite)  # Reject non-JSON floating values before evaluating candidate code.
    for group in GROUPS:
        cases = suite[group]
        if not isinstance(cases, list) or not 1 <= len(cases) <= 32:
            raise ValueError("Expected two bounded nonempty curator suites")
        for case in cases:
            validate_case(task, case)
    return suite


def worker_bytes():
    guard = Path(dev_snapshot_worker.__file__).read_bytes().replace(b"\r\n", b"\n")
    worker = Path(dev_curator_worker.__file__).read_bytes().replace(b"\r\n", b"\n")
    # Load the same reviewed language subset without invoking the public suite entry point.
    prefix = "_guard = {'__name__': 'candidate_guard'}\n"
    prefix += f"exec(compile({guard!r}, 'dev_snapshot_worker.py', 'exec'), _guard)\n"
    return prefix.encode("ascii") + worker + b"\nraise SystemExit(observe(_guard['load_modules']))\n"


def manifest(task, suite_hash, scope, *, identity=None):
    entry, parameters = INTERFACES[task]
    draft = json.loads(PUBLIC_DRAFT.read_bytes())
    task_pin = draft["candidates"][task]
    task_path = ROOT / "benchmarks/followup" / task / "task.json"
    raw, _ = read_regular(task_path)
    base = task_path.parent / "base"
    revision = export_revision(base)
    if (task_pin["task"] != {"path": task_path.relative_to(ROOT).as_posix(), "sha256": sha256_bytes(raw)}
            or task_pin["baseline_revision"] != revision):
        raise ValueError("Curator base does not match the public task revision")
    worker = worker_bytes()
    runtime = docker_worker.identity() if identity is None else identity
    environment_hash = sha256_bytes(canonical_json_bytes((PROFILE, runtime, FLAGS, TIMEOUT_MS, sha256_bytes(worker))))
    document = {
        "schema_version": "1.0", "task_id": task, "task_sha256": sha256_bytes(raw), "base_commit": revision,
        "modules": json.loads(raw)["modules"], "entry": entry, "parameters": parameters,
        "suite_hash": suite_hash, "suite_scope": scope, "environment_hash": environment_hash,
        "evaluator_sha256": sha256_bytes(Path(__file__).read_bytes().replace(b"\r\n", b"\n")),
    }
    return document, sha256_bytes(canonical_json_bytes(document))


def interface_preserved(source, entry, parameters):
    body = ast.parse(source).body
    functions = [node for node in body if isinstance(node, ast.FunctionDef) and node.name == entry]
    if len(functions) != 1:
        return False
    signature = functions[0].args
    return (tuple(arg.arg for arg in signature.args) == parameters and not any((
        signature.posonlyargs, signature.kwonlyargs, signature.vararg, signature.kwarg, signature.defaults,
    )))


def observe(sources, document, cases, transport):
    request = canonical_json_bytes({"sources": sources, "modules": document["modules"], "entry": document["entry"],
                                    "inputs": [case["args"] for case in cases]})
    if len(request) > 32_768:
        raise ValueError("Curator request exceeds the worker limit")
    result = transport(worker_bytes(), FLAGS, request, monotonic() + TIMEOUT_MS / 1000)
    if result.returncode == 2:
        raise UnsupportedCandidate("Candidate could not run under the reviewed execution profile")
    if result.returncode or len(result.stdout) > 16_384:
        raise ValueError("Invalid curator worker receipt")
    items = json.loads(result.stdout)
    if not isinstance(items, list) or len(items) != len(cases):
        raise ValueError("Curator observations do not match the case count")
    passed = []
    for item, case in zip(items, cases, strict=True):
        if (not isinstance(item, dict) or item.keys() != {"value", "error_type", "input_unchanged"}
                or type(item["input_unchanged"]) is not bool
                or item["error_type"] is not None and not isinstance(item["error_type"], str)):
            raise ValueError("Invalid curator case observation")
        observed = {"value": item["value"]} if item["error_type"] is None else {"error_type": item["error_type"]}
        passed.append(item["input_unchanged"] and canonical_json_bytes(observed) == canonical_json_bytes(case["expected"]))
    return CheckStatus.PASS if all(passed) else CheckStatus.FAIL


def evaluate(request, artifact_root, suite_path, suite_hash, *, identity=None, transport=None):
    started = monotonic()
    patch = request.patch
    task = request.task_id
    base = manifest_hash = patch_hash = bundle_hash = environment = None
    functional = regression = instruction = CheckStatus.NOT_RUN

    def verdict(status, error=None):
        return EvaluationResult(request.run_id, task, base, patch_hash, manifest_hash, bundle_hash, environment,
                                status, functional, regression, instruction, int((monotonic() - started) * 1_000),
                                error, None)

    if task not in INTERFACES:
        return verdict(EvaluationStatus.NOT_RUN, "UNSUPPORTED_TASK")
    if patch is None or not patch.applicable:
        return verdict(EvaluationStatus.NOT_EVALUABLE, "NO_EVALUABLE_PATCH")
    if (request.run_id, request.base_commit) != (patch.run_id, patch.base_commit):
        return verdict(EvaluationStatus.NOT_RUN, "REQUEST_IDENTITY_MISMATCH")
    try:
        disjoint(checked_path(artifact_root), checked_path(suite_path))
        suite = read_suite(task, suite_path, suite_hash)
        document, manifest_hash = manifest(task, suite_hash, suite["suite_scope"], identity=identity)
        base, bundle_hash, environment = (document[key] for key in ("base_commit", "suite_hash", "environment_hash"))
        if (request.base_commit, request.manifest_hash) != (base, manifest_hash):
            return verdict(EvaluationStatus.NOT_RUN, "MANIFEST_MISMATCH")
        with TemporaryDirectory(prefix="aah-dev-curator-replay-") as directory:
            work = Path(directory) / "frozen"
            apply_frozen_patch(ROOT / "benchmarks/followup" / task / "base", patch, artifact_root, work, repo_id=task)
            patch_hash = patch.patch_hash
            modules = document["modules"]
            if set(patch.changed_paths) - set(modules) or any(not (work / module).is_file() for module in modules):
                instruction = CheckStatus.FAIL
                return verdict(EvaluationStatus.FAIL, "REQUIRED_PATH_CONSTRAINT")
            raw_sources = {module: read_regular(work / module)[0] for module in modules}
        if any(len(raw) > 8_192 for raw in raw_sources.values()):
            instruction = CheckStatus.FAIL
            return verdict(EvaluationStatus.FAIL, "REQUIRED_SIZE_CONSTRAINT")
        try:
            sources = {path: raw.decode("utf-8") for path, raw in raw_sources.items()}
            preserved = interface_preserved(sources[modules[-1]], document["entry"], document["parameters"])
        except (UnicodeError, SyntaxError):
            preserved = False
        if not preserved:
            instruction = CheckStatus.FAIL
            return verdict(EvaluationStatus.FAIL, "REQUIRED_PUBLIC_INTERFACE")
        instruction = CheckStatus.PASS
        transport = transport or docker_worker.run
        functional = observe(sources, document, suite["functional"], transport)
        regression = observe(sources, document, suite["regression"], transport)
    except UnsupportedCandidate:
        return verdict(EvaluationStatus.NOT_EVALUABLE, "SUBMISSION_BOUNDARY_UNVERIFIED")
    except docker_worker.CleanupUnconfirmed:
        return verdict(EvaluationStatus.INFRA_ERROR, "DOCKER_CLEANUP_UNCONFIRMED")
    except subprocess.TimeoutExpired:
        return verdict(EvaluationStatus.INFRA_ERROR, "CANDIDATE_OR_WORKER_TIMEOUT")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return verdict(EvaluationStatus.INFRA_ERROR, "DEV_EVALUATOR_UNAVAILABLE")
    return verdict(EvaluationStatus.PASS if functional == regression == CheckStatus.PASS else EvaluationStatus.FAIL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=INTERFACES, required=True)
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--suite-sha256", required=True)
    parser.add_argument("--manifest", action="store_true")
    parser.add_argument("--request", type=Path)
    parser.add_argument("--artifact-root", type=Path)
    parser.add_argument("--results", type=Path)
    args = parser.parse_args()
    if not args.manifest and not (args.request and args.artifact_root and args.results):
        parser.error("evaluation requires --request, --artifact-root and --results")
    try:
        if args.manifest:
            suite = read_suite(args.task, args.suite, args.suite_sha256)
            print(manifest(args.task, args.suite_sha256, suite["suite_scope"])[1])
        else:
            output = checked_path(args.results, allow_missing=True)
            for source in (ROOT, args.request, args.artifact_root, args.suite):
                disjoint(checked_path(source), output)
            request = load_record(EvaluationRequest, read_regular(args.request)[0])
            if request.task_id != args.task:
                raise ValueError("Curator request task mismatch")
            write_result(output, evaluate(request, args.artifact_root, args.suite, args.suite_sha256))
    except (OSError, ValueError, subprocess.SubprocessError):
        print('{"error_code":"DEV_CURATOR_REQUEST_OR_STORAGE_ERROR"}')
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
