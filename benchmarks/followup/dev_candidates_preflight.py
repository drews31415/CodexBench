"""Validate two public Dev candidates and replay their deliberate failures without a model."""

import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from aah.domain import (ApprovedCheckSpec, CheckResult, CheckStatus, Condition, FixedRequirements,
                        RepositoryRef, RunRequest, SessionMode, TestCaseResult, canonical_json_bytes,
                        load_record, resolve_condition, sha256_bytes)
from aah.domain.checkpoint import BranchRef, CheckpointRecord
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run
from aah.workspace import export_revision, read_snapshot_file
from aah.workspace.checks import PublicCheckRunner
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import read_tree

from benchmarks.smoke import docker_worker, s1
from . import dev_candidate_worker


ROOT = Path(__file__).resolve().parents[2]
FLAGS = ("-I", "-S", "-B")
TIMEOUT_MS = 15_000
PUBLIC_KINDS = ("P-FUNC", "P-REG")
EXPERIMENT = "followup-dev-candidates-20261207-draft"
LIMITS = Limits(360_000, 3, 2, 100, 15_000)
CONFIG = replace(s1.CONFIG, session_mode=SessionMode.NEW_SESSION)


def replace_once(source, old, new):
    if b"\r\n" in source:
        old = old.replace(b"\n", b"\r\n")
        new = new.replace(b"\n", b"\r\n")
    if source.count(old) != 1:
        raise ValueError("Public fixture source no longer matches the control")
    return source.replace(old, new, 1)


def controls(task_id, files):
    variants = {}
    if task_id == "DEV-07":
        path = "preview_policy.py"
        baseline = b"        if name in layer:\n            return layer[name]"
        reference = b"        value = layer.get(name)\n        if value is not None:\n            return value"
        alternative = b"        if name in layer and layer[name] is not None:\n            return layer[name]"
        partial = b"        if layer.get(name):\n            return layer[name]"
        for name, expression in (("reference", reference), ("alternative", alternative), ("partial", partial)):
            variants[name] = {path: replace_once(files[path], baseline, expression)}
    else:
        path = "layout.py"
        baseline = b"    return parse_current(document)"
        convert = b'        return parse_current({"version": 2, "columns": panels})\n'
        exact_version = b'    version = document.get("version")\n    if type(version) is int and version == 1'
        reference = exact_version + b':\n        panels = document.get("panels", ["overview"])\n'
        partial = exact_version + b' and document.get("panels"):\n        panels = document["panels"]\n'
        for name, expression in (("reference", reference), ("partial", partial)):
            variants[name] = {path: replace_once(files[path], baseline, expression + convert + baseline)}
        alternative = exact_version + (
            b':\n'
            b'        document = {"version": 2, "columns": document["panels"] if "panels" in document else ["overview"]}\n'
        )
        variants["alternative"] = {path: replace_once(files[path], baseline, alternative + baseline)}
    return {"baseline": {}, **variants}


def case_result(test_id, observed, files, modules):
    error = observed["error_type"]
    frames = observed["frames"]
    if error is None and frames == []:
        return TestCaseResult(test_id, CheckStatus.PASS, None, None, None, None)
    if not isinstance(error, str) or not error.isidentifier() or not isinstance(frames, list):
        raise ValueError(f"Invalid public test observation: {test_id}")
    location = None
    for frame in reversed(frames):
        path, line = frame["path"], frame["line"]
        if (path in modules and type(line) is int and 1 <= line <= len(files[path].splitlines())
                and frame["sha256"] == sha256_bytes(files[path])):
            location = frame
            break
    anchor = None if location is None else (location["path"], location["line"])
    fingerprint = sha256_bytes(canonical_json_bytes((test_id, error, anchor))) if anchor else None
    return TestCaseResult(test_id, CheckStatus.FAIL, error, None, location, fingerprint)


def bind(task_id, identity):
    directory = ROOT / "benchmarks/followup" / task_id
    task_bytes = (directory / "task.json").read_bytes()
    task = json.loads(task_bytes)
    base = directory / "base"
    revision = export_revision(base)
    files, _ = read_tree(base)
    files = {path: entry.data for path, entry in files.items()}
    worker = Path(dev_candidate_worker.__file__).read_bytes().replace(b"\r\n", b"\n")
    checker = Path(__file__).read_bytes().replace(b"\r\n", b"\n")
    environment = {"docker": identity, "worker_sha256": sha256_bytes(worker), "flags": FLAGS,
                   "checker_sha256": sha256_bytes(checker)}
    environment_hash = sha256_bytes(canonical_json_bytes(environment))
    named_cases = task["public_checks"]
    modules = task["modules"]
    test_path = named_cases["P-FUNC"].split("::")[0]
    if (task["task_id"] != task_id or set(named_cases) != set(PUBLIC_KINDS)
            or set(files) != {*modules, test_path}
            or any(case.split("::")[0] != test_path for case in named_cases.values())):
        raise ValueError(f"Public task files or tests differ from their declaration: {task_id}")
    mutations = controls(task_id, files)
    reviewed_inputs = [{**files, **patch} for patch in mutations.values()]

    def observe(candidate, kinds, deadline):
        if candidate not in reviewed_inputs:
            raise ValueError("This fixture runner accepts only the defined public control snapshots")
        cases = {kind: named_cases[kind].split("::")[1] for kind in kinds}
        request = canonical_json_bytes({"files": {path: data.decode("utf-8") for path, data in candidate.items()},
                                        "modules": modules, "test_path": test_path, "test_names": list(cases.values())})
        if len(request) > 32_768:
            raise ValueError("Public fixture payload is too large")
        result = docker_worker.run(worker, FLAGS, request, deadline)
        if result.returncode or len(result.stdout) > 16_384:
            raise ValueError("Public fixture worker did not return a bounded result")
        observed = json.loads(result.stdout)
        if observed.keys() != set(cases.values()):
            raise ValueError("Public fixture results differ from the registered tests")
        return {kind: case_result(named_cases[kind], observed[name], candidate, modules)
                for kind, name in cases.items()}

    specs = [ApprovedCheckSpec(
        check_id=f"{task_id}-{kind}", kind=kind, argv=("python", *FLAGS, "dev_candidate_worker.py"), cwd=".",
        timeout_ms=TIMEOUT_MS, parser_id="dev-candidate-fixture-frames-v1", required=True, check_version="1",
        environment_profile_id="dev-candidate-fixture-docker-v1",
        trusted_test_ref=(base / test_path).relative_to(ROOT).as_posix(), trusted_test_hash=sha256_bytes(files[test_path]),
    ) for kind in PUBLIC_KINDS]

    def check(snapshot, check_id, artifact_root, *, deadline, turn_id):
        def execute_snapshot(bound, spec, stop_at, active_turn):
            started = monotonic()
            if (bound.repo_id, bound.base_commit) != (task_id, revision):
                raise ValueError("Public fixture snapshot identity differs")
            candidate = {path: read_snapshot_file(artifact_root, bound, path) for path in files}
            case = observe(candidate, (spec.kind,), stop_at)[spec.kind]
            return CheckResult(
                str(uuid4()), spec.check_id, spec.check_definition_hash, active_turn, bound.snapshot_id,
                case.status, "TRUSTED_RUNNER", 0, round((monotonic() - started) * 1000),
                environment_hash, spec.parser_id, (case,), None, None, (),
            )
        return PublicCheckRunner(specs, environment_hash=environment_hash, execute=execute_snapshot).run_approved(
            snapshot, check_id, deadline, turn_id=turn_id)

    evidence = {
        "task": {"path": (directory / "task.json").relative_to(ROOT).as_posix(), "sha256": sha256_bytes(task_bytes)},
        "task_family_id": task["task_family_id"], "baseline_revision": revision, "environment": environment,
        "environment_hash": environment_hash, "public_check_hashes": {spec.check_id: spec.check_definition_hash for spec in specs},
    }
    fixed = FixedRequirements(task["task"], task["mandatory_text"], sha256_bytes(task["mandatory_text"].encode()),
                              "public-copy-only", tuple(spec.check_id for spec in specs))
    request = RunRequest(str(uuid4()), task_id, EXPERIMENT, RepositoryRef(task_id, base, revision),
                         fixed, resolve_condition(Condition.B), sha256_bytes(canonical_json_bytes(evidence)), "research")
    return request, evidence, files, mutations, observe, check


class FixtureAdapter(s1.SyntheticAdapter):
    def __init__(self, output, changes):
        super().__init__(output)
        self.changes = changes

    def run_unit(self, request, on_event):
        for path, contents in self.changes.items():
            (request.workspace.root / path).write_bytes(contents)
        return self._finish(request, on_event)

    def continue_unit(self, request, on_event):
        return self.run_unit(request, on_event)


def validate_controls(task_id, files, mutations, observe):
    expected_partial = ("PASS", "FAIL") if task_id == "DEV-07" else ("FAIL", "PASS")
    matrix = (("baseline", ("FAIL", "PASS"), 2), ("reference", ("PASS", "PASS"), 2),
              ("alternative", ("PASS", "PASS"), 1), ("partial", expected_partial, 1))
    evidence = []
    for variant, expected, repetitions in matrix:
        for repetition in range(1, repetitions + 1):
            cases = observe({**files, **mutations[variant]}, PUBLIC_KINDS, monotonic() + TIMEOUT_MS / 1000)
            actual = tuple(cases[kind].status.value for kind in PUBLIC_KINDS)
            if actual != expected or any(case.status == CheckStatus.FAIL and case.frame is None for case in cases.values()):
                raise ValueError(f"Unexpected public {variant} result for {task_id}: {actual}")
            evidence.append({"variant": variant, "repetition": repetition, "checks": cases})
    return evidence


def json_lines(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def replay(request, check, mutations, output, *, initial_variant, typed_strategy):
    expected_trigger = "T3" if request.task_id == "DEV-07" else "T1"
    failed_path = "preview.py" if expected_trigger == "T3" else "layout_schema.py"
    with TemporaryDirectory(prefix="aah-dev-candidate-") as temp:
        kwargs = dict(config=CONFIG, public_root=request.repository.source_path, work_root=Path(temp) / "work",
                      results_root=output, check=check, supplement_cap=2048)
        source_adapter = FixtureAdapter(output, mutations[initial_variant])
        source = run(request, runtime=source_adapter, limits=LIMITS, capture_checkpoint=True, baseline_checks=True, **kwargs)
        source_dir = output / source.run_id
        if (source.artifact_status != "complete" or source.public_check_status != "FAIL"
                or source.recoveries_reserved or [turn.kind for turn in source_adapter.requests] != ["INITIAL"]):
            raise ValueError(f"Public source did not stop at a checkpoint: {source.stop_reason} {source.warnings}")
        checkpoint_bytes = (source_dir / "checkpoint.json").read_bytes()
        checkpoint = load_record(CheckpointRecord, checkpoint_bytes)
        if checkpoint.trigger_ids[0] != expected_trigger:
            raise ValueError(f"Expected {expected_trigger} for {request.task_id}, got {checkpoint.trigger_ids}")
        digest = sha256_bytes(checkpoint_bytes)
        remaining = asdict(checkpoint.remaining_limits)
        history = (source_dir / "checks.jsonl").read_bytes().splitlines()
        branches = []
        for condition in (Condition.B, Condition.C, Condition.D, Condition.E):
            branch = BranchRef(source.run_id, checkpoint.checkpoint_id, digest, f"branch-{condition.value}")
            branch_request = replace(request, run_id=str(uuid4()), policies=resolve_condition(condition))
            adapter = FixtureAdapter(output, mutations["reference"])
            report = run(branch_request, runtime=adapter, limits=Limits(**remaining), branch=branch, **kwargs)
            directory = output / report.run_id
            decided = next(row for row in json_lines(directory / "interventions.jsonl") if row["event"] == "DECIDED")
            contexts = json_lines(directory / "context.jsonl")
            checks = (directory / "checks.jsonl").read_bytes().splitlines()
            graph = condition in {Condition.D, Condition.E}
            expected_policy = "DCC" if condition in {Condition.C, Condition.E} else "DEFAULT"
            strategy = typed_strategy if graph else "GENERIC_RETRY"
            if (report.artifact_status != "complete" or report.public_check_status != "PASS"
                    or [turn.kind for turn in adapter.requests] != ["RECOVERY"]
                    or adapter.requests[0].session_ref is not None or strategy not in adapter.requests[0].message
                    or decided["trigger_ids"][0] != expected_trigger or decided["strategy"] != strategy
                    or (directory / "graphs").exists() != graph or checks[:-len(PUBLIC_KINDS)] != history
                    or json.loads((directory / "manifest.json").read_bytes())["limits"] != remaining
                    or len(contexts) != 1 or (contexts[0]["stage"], contexts[0]["policy"]) != ("RECOVERY", expected_policy)):
                raise ValueError(f"Unexpected restored {condition.value} branch for {request.task_id}: {decided}")
            fallback = None
            if graph:
                graph_receipt = decided["graph"]
                artifact = json.loads((directory / "graphs" / (graph_receipt["graph_id"] + ".json")).read_bytes())
                nodes = {node["node_id"]: node for node in artifact["nodes"]}
                edges = artifact["edges"]
                if (not any(edge["relation"] == "FAILS_AT"
                            and nodes[edge["target_id"]]["attributes"]["path"] == failed_path for edge in edges)
                        or not any(edge["relation"] == "TESTS_TARGET" for edge in edges)):
                    raise ValueError(f"Graph is missing observed failure or test links for {request.task_id}")
                fallback = graph_receipt.get("fallback_reason")
                if (strategy == "GENERIC_RETRY") != (fallback == "INSUFFICIENT_TYPED_EVIDENCE"):
                    raise ValueError(f"Unexpected graph fallback for {request.task_id}: {fallback}")
            branches.append({"run_id": report.run_id, "condition": condition.value, "strategy": strategy,
                             "fallback_reason": fallback, "targets": decided["targets"],
                             "recovery_context": expected_policy, "public_status": report.public_check_status})
        return {"source_run_id": source.run_id, "checkpoint_id": checkpoint.checkpoint_id, "checkpoint_sha256": digest,
                "snapshot_id": checkpoint.snapshot.snapshot_id, "common_history_hash": checkpoint.common_history_hash,
                "trigger": expected_trigger, "initial_variant": initial_variant, "failure_path": failed_path,
                "remaining_limits": remaining, "branches": branches}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    identity = docker_worker.identity()
    candidates = {}
    for task_id in ("DEV-07", "DEV-08"):
        request, evidence, files, mutations, observe, check = bind(task_id, identity)
        evidence["controls"] = validate_controls(task_id, files, mutations, observe)
        evidence["synthetic_replays"] = [
            replay(request, check, mutations, args.output_dir, initial_variant="partial",
                   typed_strategy="REVIEW_REGRESSION" if task_id == "DEV-07" else "GENERIC_RETRY")
        ]
        if task_id == "DEV-08":
            evidence["synthetic_replays"].append(
                replay(replace(request, run_id=str(uuid4())), check, mutations, args.output_dir,
                       initial_variant="baseline", typed_strategy="RELOCALIZE")
            )
        candidates[task_id] = evidence
        print(task_id, "public controls verified;", len(evidence["synthetic_replays"]), "B/C/D/E replays", flush=True)
    record = {"schema_version": "1.0", "kind": "SYNTHETIC_DEV_CANDIDATE_PREFLIGHT", "experiment_id": EXPERIMENT,
              "launchable": False, "model_calls": 0, "natural_checkpoints": 0, "candidates": candidates}
    path = f"preflight-{uuid4().hex}.json"
    store_bytes(args.output_dir, path, canonical_json_bytes(record))
    print(args.output_dir / path)


if __name__ == "__main__":
    main()
