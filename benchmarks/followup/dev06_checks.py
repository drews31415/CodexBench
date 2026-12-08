"""Controller-side DEV-06 public checks. The Docker worker receives neither tests nor expected results."""

import json
from dataclasses import dataclass
from math import isclose, isfinite
from pathlib import Path
import subprocess
from time import monotonic
from uuid import uuid4

from aah.domain import ApprovedCheckSpec, CheckResult, CheckStatus, ContractError, TestCaseResult, canonical_json_bytes, sha256_bytes
from aah.workspace import WorkspaceError, export_revision, read_snapshot_file
from aah.workspace.checks import PublicCheckRunner
from benchmarks.smoke import docker_worker

from . import dev06_worker


ROOT = Path(__file__).resolve().parents[2]
TASK = ROOT / "benchmarks/followup/DEV-06"
PROFILE = "dev06-public-docker-v1"
PARSER = "dev06-host-comparison-v1"
FLAGS = ("-I", "-S", "-B")
VECTORS = {
    "P-FUNC": (((100, "cElSiUs", "fahrenheit"), 212), ((32, "f", "kELVin"), 273.15)),
    "P-REG": (((0, "C", "F"), 32), ((273.15, "K", "C"), 0)),
}


@dataclass(frozen=True)
class PublicSource:
    task: dict
    task_sha256: str
    revision: str
    experiment_id: str
    draft_sha256: str
    limits: dict


def load_public_source(*, source_v2=False) -> PublicSource:
    plan_path = ROOT / "configs/followup/dev-checkpoint-pilot-draft.json"
    plan_bytes = plan_path.read_bytes()
    plan = json.loads(plan_bytes)
    asset = plan["families"]["DEV-06"]
    task_path, task_pin = TASK / "task.json", asset["public_task"]
    experiment_id, draft_digest = plan["experiment_id"], sha256_bytes(plan_bytes)
    if source_v2:
        revised_bytes = (ROOT / "configs/followup/dev06-source-v2-draft.json").read_bytes()
        revised = json.loads(revised_bytes)
        proposal = plan["dev06_single_source_proposal"]
        approved_scope = {key: proposal[key] for key in (
            "max_source_runs", "max_source_turns", "wall_ms", "additional_payment_krw")}
        if (revised["parent_draft"] != {"path": plan_path.relative_to(ROOT).as_posix(), "sha256": draft_digest}
                or (revised["task_id"], revised["condition"]) != ("DEV-06", "B")
                or revised["source_scope"] != approved_scope or revised["launchable"] is not False):
            raise ContractError("DEV-06 v2 draft is not bound to the public B source proposal")
        task_path, task_pin = TASK / "task-v2.json", revised["public_task"]
        experiment_id, draft_digest = revised["experiment_id"], sha256_bytes(revised_bytes)

    task_bytes = task_path.read_bytes()
    task = json.loads(task_bytes)
    task_digest = sha256_bytes(task_bytes)
    revision = export_revision(TASK / "base")
    selectors = task["public_checks"]
    if (task_pin != {"path": task_path.relative_to(ROOT).as_posix(), "sha256": task_digest}
            or revision != asset["baseline_revision"] or task["task_id"] != "DEV-06"
            or task["task_family_id"] != asset["family"] or set(selectors) != VECTORS.keys()
            or [selectors[kind] for kind in VECTORS] != asset["public_test_selectors"]):
        raise ContractError("DEV-06 public inputs no longer match the draft")
    return PublicSource(task, task_digest, revision, experiment_id, draft_digest, plan["proposed_limits"])


def _case(spec, test_id, observations, sources):
    if not isinstance(observations, list) or len(observations) != len(VECTORS[spec.kind]):
        raise ValueError("Invalid observation count")
    failure = None
    for observation, (_, expected) in zip(observations, VECTORS[spec.kind], strict=True):
        if not isinstance(observation, dict) or observation.keys() != {"value", "error_type", "frame"}:
            raise ValueError("Invalid observation")
        value, error, frame = (observation[key] for key in ("value", "error_type", "frame"))
        if error is None:
            if type(value) not in {int, float} or not isfinite(value) or frame is not None:
                raise ValueError("Invalid returned temperature")
            passed = isclose(value, expected, rel_tol=1e-6, abs_tol=1e-12)
        else:
            if value is not None or error not in {"ArithmeticError", "ZeroDivisionError", "OverflowError", "LookupError",
                                                   "KeyError", "IndexError", "TypeError", "ValueError", "NameError",
                                                   "UnboundLocalError", "RecursionError", "FloatingPointError"}:
                raise ValueError("Invalid candidate exception")
            passed = False
        location = None
        if isinstance(frame, dict) and frame.keys() == {"path", "line"}:
            path, line = frame["path"], frame["line"]
            if (isinstance(path, str) and path in sources and type(line) is int
                    and 1 <= line <= len(sources[path].splitlines())):
                location = {"path": path, "line": line, "sha256": sha256_bytes(sources[path])}
        if not passed and failure is None:
            kind = error or "AssertionError"
            message = f"Expected {expected!r}; observed {value!r}" if error is None else f"Public conversion raised {error}"
            stable = (location["path"], location["line"]) if location else None
            fingerprint = sha256_bytes(canonical_json_bytes((spec.check_id, test_id, kind, message, stable)))
            failure = TestCaseResult(test_id, CheckStatus.FAIL, kind, message, location, fingerprint)
    return failure or TestCaseResult(test_id, CheckStatus.PASS, None, None, None, None)


def public_runner(*, transport=None, identity=None, source_v2=False, draft_sha256=None):
    source = load_public_source(source_v2=source_v2)
    if draft_sha256 is not None and source.draft_sha256 != draft_sha256:
        raise ContractError("DEV-06 public runner draft differs from the source request")
    task, revision = source.task, source.revision
    worker = Path(dev06_worker.__file__).read_bytes().replace(b"\r\n", b"\n")
    checker = Path(__file__).read_bytes().replace(b"\r\n", b"\n")
    environment = sha256_bytes(canonical_json_bytes((identity if identity is not None else docker_worker.identity(), FLAGS,
                                                     sha256_bytes(worker), sha256_bytes(checker))))
    specs = [ApprovedCheckSpec(
        check_id=f"DEV-06-{kind}", kind=kind, argv=("python", *FLAGS, "dev06_worker.py"), cwd=".",
        timeout_ms=15_000, parser_id=PARSER, required=True, check_version="1", environment_profile_id=PROFILE,
        trusted_test_ref="benchmarks/followup/dev06_checks.py", trusted_test_hash=sha256_bytes(checker),
    ) for kind in VECTORS]
    run_worker = transport or docker_worker.run

    def check(snapshot, check_id, artifact_root, *, deadline, turn_id):
        def execute(bound, spec, stop_at, active_turn):
            started = monotonic()
            cases, warnings, exit_code = (), (), None
            try:
                if (bound.repo_id, bound.base_commit, bound.complete) != ("DEV-06", revision, True):
                    raise ContractError("DEV-06 snapshot identity mismatch")
                sources = {path: read_snapshot_file(artifact_root, bound, path) for path in dev06_worker.ENTRIES}
                if any(len(source) > 8192 for source in sources.values()):
                    return unavailable(spec, bound, active_turn, started, CheckStatus.NOT_RUN, "CANDIDATE_TOO_LARGE")
                payload = canonical_json_bytes({"sources": {path: code.decode("utf-8") for path, code in sources.items()},
                                                "inputs": [inputs for inputs, _ in VECTORS[spec.kind]]})
                if stop_at <= monotonic():
                    raise TimeoutError("Public check deadline expired")
                receipt = run_worker(worker, FLAGS, payload, stop_at)
                if receipt.returncode == 2:
                    return unavailable(spec, bound, active_turn, started, CheckStatus.NOT_RUN, "SUBMISSION_BOUNDARY_UNVERIFIED")
                if receipt.returncode != 0 or len(receipt.stdout) > 4096:
                    raise ValueError("Invalid DEV-06 Docker receipt")
                case = _case(spec, task["public_checks"][spec.kind], json.loads(receipt.stdout), sources)
                status, cases, exit_code = case.status, (case,), receipt.returncode
            except docker_worker.CleanupUnconfirmed:
                raise
            except (subprocess.TimeoutExpired, TimeoutError):
                status, warnings = CheckStatus.TIMEOUT, ("DEV06_WORKER_TIMEOUT",)
            except (ContractError, WorkspaceError, OSError, ValueError, OverflowError, subprocess.SubprocessError):
                status, warnings = CheckStatus.INFRA_ERROR, ("DEV06_PUBLIC_CHECK_UNAVAILABLE",)
            return CheckResult(str(uuid4()), spec.check_id, spec.check_definition_hash, active_turn, bound.snapshot_id,
                               status, "TRUSTED_RUNNER" if exit_code == 0 else "UNVERIFIED_OBSERVATION", exit_code,
                               int((monotonic() - started) * 1000), environment, PARSER, cases, None, None, warnings)

        def unavailable(spec, bound, active_turn, started, status, warning):
            return CheckResult(str(uuid4()), spec.check_id, spec.check_definition_hash, active_turn, bound.snapshot_id,
                               status, "UNVERIFIED_OBSERVATION", None, int((monotonic() - started) * 1000),
                               environment, PARSER, (), None, None, (warning,))

        return PublicCheckRunner(specs, environment_hash=environment, execute=execute).run_approved(
            snapshot, check_id, deadline, turn_id=turn_id)

    return check
