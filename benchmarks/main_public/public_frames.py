"""Function-level public checks for Main public tasks (NEXT_EXPERIMENT_PLAN X0-a).

The Main v2 runner (``public_runner``, parser ``main-unittest-counts-v1``) reports one
suite-level case per check, so no test ID or traceback location reaches the graph. This
runner keeps the same pinned suites, module isolation and Docker worker, and reports each
unittest case with its error type, a bounded normalized message and the traceback frames
inside a submitted module or a pinned suite. A frame is kept only when the bytes the worker
executed are the bytes of that path in the checked snapshot.

``public_runner`` and ``evaluation.source_suites`` are unchanged; Main v2 hashes still hold.
"""

from __future__ import annotations

import json
import re
import subprocess
from time import monotonic
from uuid import uuid4

from aah.domain import (ApprovedCheckSpec, CheckResult, CheckStatus, ContractError, TestCaseResult,
                        canonical_json_bytes, sha256_bytes)
from aah.workspace import WorkspaceError, read_snapshot_file
from aah.workspace.checks import PublicCheckRunner
from benchmarks.main_public import public_runner
from benchmarks.smoke import docker_worker


PROFILE = "main-public-docker-frames-v1"
PARSER = "main-unittest-frames-v1"
TIMEOUT_MS = public_runner.TIMEOUT_MS
FLAGS = ("-I", "-S", "-B")
MESSAGE_LIMIT = 300
OUTPUT_LIMIT = 65_536
WORKER = """\
import importlib.abc, importlib.util, json, sys, traceback, types, unittest

payload = json.load(sys.stdin)
sources, paths, suites = payload["modules"], payload["paths"], payload["suites"]
if set(sources) & (sys.modules.keys() | sys.stdlib_module_names):
    raise ValueError("task module shadows a Python runtime module")
LIMIT = payload["message_limit"]
KNOWN = set(paths.values()) | set(payload["suite_paths"].values())

class SourceLoader(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in sources:
            return importlib.util.spec_from_loader(fullname, self, origin=paths[fullname])

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        module.__file__ = module.__spec__.origin
        exec(compile(sources[module.__name__], module.__file__, "exec"), module.__dict__)

def failure(exc):
    frames = [[frame.f_code.co_filename, line] for frame, line in traceback.walk_tb(exc.__traceback__)]
    if isinstance(exc, SyntaxError) and isinstance(exc.filename, str) and type(exc.lineno) is int:
        frames.append([exc.filename, exc.lineno])
    frames = [frame for frame in frames if frame[0] in KNOWN]
    kind = type(exc)
    name = kind.__qualname__ if kind.__module__ == "builtins" else kind.__module__ + "." + kind.__qualname__
    try:
        text = str(exc)
    except Exception:
        text = "<unprintable>"
    return {"error_type": name, "message": text[:LIMIT], "frames": frames[-8:]}

class Collector(unittest.TestResult):
    def __init__(self, path):
        super().__init__()
        self.path, self.found = path, {}

    def _id(self, test):
        if isinstance(test, unittest.TestCase):
            return self.path + "::" + type(test).__qualname__.replace(".", "::") + "::" + test._testMethodName
        return self.path + "::<fixture>::" + str(test)

    @property
    def cases(self):
        return list(self.found.values())

    def _add(self, test, status, detail=None):
        # The first failure of a test is kept; subtest failures roll up into their parent test.
        key = self._id(test)
        if key not in self.found or status == "FAIL" and self.found[key]["status"] == "PASS":
            self.found[key] = {"test_id": key, "status": status, **(detail or {})}

    def addSuccess(self, test):
        self._add(test, "PASS")

    def addFailure(self, test, err):
        self._add(test, "FAIL", failure(err[1]))

    addError = addFailure

    def addSubTest(self, test, subtest, err):
        if err is not None:
            detail = failure(err[1])
            detail["message"] = (subtest._subDescription() + " " + (detail["message"] or ""))[:LIMIT]
            self._add(test, "FAIL", detail)

    def addSkip(self, test, reason):
        self._add(test, "FAIL", {"error_type": "unittest.SkipTest", "message": str(reason)[:LIMIT], "frames": []})

    def addExpectedFailure(self, test, err):
        self._add(test, "FAIL", {"error_type": "unittest.ExpectedFailure", "message": None, "frames": []})

    def addUnexpectedSuccess(self, test):
        self._add(test, "FAIL", {"error_type": "unittest.UnexpectedSuccess", "message": None, "frames": []})

sys.meta_path.insert(0, SourceLoader())
observed = {}
for kind, suite_path in sorted(payload["suite_paths"].items()):
    for name in sources:
        sys.modules.pop(name, None)
    suite = types.ModuleType(kind)
    try:
        exec(compile(suites[kind], suite_path, "exec"), suite.__dict__)
    except BaseException as exc:
        observed[kind] = {"load_error": True, "cases": [
            {"test_id": suite_path + "::<module>", "status": "FAIL", **failure(exc)}]}
        continue
    result = Collector(suite_path)
    unittest.defaultTestLoader.loadTestsFromModule(suite).run(result)
    observed[kind] = {"load_error": False, "cases": result.cases}
print(json.dumps(observed))
"""
WORKER_SHA256 = sha256_bytes(WORKER.encode("utf-8"))
_ADDRESS = re.compile(r"0x[0-9a-fA-F]{4,}")


def normalize_message(text: str | None) -> str | None:
    """Fixed rule: CRLF to LF, memory addresses masked, trailing space trimmed. Values are kept."""
    if text is None:
        return None
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return _ADDRESS.sub("0x?", "\n".join(line.rstrip() for line in lines))[:MESSAGE_LIMIT] or None


def environment_record(identity: dict) -> dict:
    return {"docker": identity, "flags": FLAGS, "worker": WORKER_SHA256, "parser": PARSER}


def run_frames(modules: dict[str, bytes], suites: dict[str, bytes], suite_paths: dict[str, str],
               deadline: float, *, transport=None) -> dict:
    """Return ``{kind: {"load_error": bool, "cases": [...]}}``; raise ContractError for a bad worker."""
    transport = transport or docker_worker.run
    payload = canonical_json_bytes({
        "modules": {name: body.decode("utf-8-sig") for name, body in modules.items()},
        "paths": {name: name + ".py" for name in modules},
        "suites": {kind: body.decode("utf-8-sig") for kind, body in suites.items()},
        "suite_paths": suite_paths, "message_limit": MESSAGE_LIMIT,
    })
    if deadline <= monotonic():
        raise TimeoutError("suite deadline already passed")
    result = transport(WORKER.encode("utf-8"), FLAGS, payload, deadline)
    if result.returncode or len(result.stdout) > OUTPUT_LIMIT:
        raise ContractError("Docker frames worker did not return bounded results")
    records = json.loads(result.stdout)
    if not isinstance(records, dict) or records.keys() != suites.keys():
        raise ContractError("Docker frames worker returned invalid suite results")
    for kind, item in records.items():
        cases = item.get("cases") if isinstance(item, dict) else None
        if (not isinstance(cases, list) or type(item.get("load_error")) is not bool
                or any(not isinstance(c, dict) or c.get("status") not in ("PASS", "FAIL")
                       or not isinstance(c.get("test_id"), str) for c in cases)):
            raise ContractError("Docker frames worker returned malformed cases")
        if not cases:
            raise ContractError(f"{kind}: approved suite ran no tests")
        if len({c["test_id"] for c in cases}) != len(cases):
            raise ContractError(f"{kind}: duplicate test IDs")
    return records


def stable_frame(frames, executed: dict[str, bytes], snapshot_files: dict[str, bytes | None]) -> dict | None:
    """Deepest frame whose executed bytes are the snapshot's bytes at that path, line in range."""
    for path, line in reversed(frames or ()):
        body = executed.get(path)
        if (body is None or snapshot_files.get(path) != body or type(line) is not int
                or not 1 <= line <= len(body.splitlines())):
            continue
        return {"path": path, "line": line}
    return None


def case_results(check_id: str, cases: list, executed: dict[str, bytes],
               snapshot_files: dict[str, bytes | None]) -> tuple[TestCaseResult, ...]:
    rows = []
    for case in sorted(cases, key=lambda c: c["test_id"]):
        if case["status"] == "PASS":
            rows.append(TestCaseResult(case["test_id"], CheckStatus.PASS, None, None, None, None))
            continue
        error_type = case.get("error_type") if isinstance(case.get("error_type"), str) else None
        message = normalize_message(case.get("message") if isinstance(case.get("message"), str) else None)
        frame = stable_frame(case.get("frames"), executed, snapshot_files)
        fingerprint = sha256_bytes(canonical_json_bytes((check_id, case["test_id"], error_type, message, frame)))
        rows.append(TestCaseResult(case["test_id"], CheckStatus.FAIL, error_type, message, frame, fingerprint))
    return tuple(rows)


def frames_runner(task_id: str, *, identity: dict | None = None, transport=None):
    """Workflow ``check`` callback with the same approved check IDs as ``public_runner``."""
    pinned = public_runner.definition(task_id, identity=identity)
    task = pinned["task"]
    environment = sha256_bytes(canonical_json_bytes(environment_record(
        identity if identity is not None else docker_worker.identity())))
    kinds = {check_id: check_id.rsplit("-", 2)[-2] + "-" + check_id.rsplit("-", 1)[-1]
             for check_id in task.approved_check_ids}
    if set(kinds.values()) != set(public_runner.SUITES):
        raise ContractError("approved public check IDs do not map to the pinned public suites")
    specs = [ApprovedCheckSpec(
        check_id=check_id, kind=kind, argv=("python", *FLAGS, "main-public-frames-worker"), cwd=".",
        timeout_ms=TIMEOUT_MS, parser_id=PARSER, required=True, check_version="2", environment_profile_id=PROFILE,
        trusted_test_ref=f"benchmarks/main_public/{task_id}/base/{public_runner.SUITES[kind]}",
        trusted_test_hash=pinned["suite_sha256"][kind],
    ) for check_id, kind in sorted(kinds.items())]

    def run_public(snapshot, check_id, artifact_root, *, deadline, turn_id):
        def execute(bound, spec, stop_at, active_turn):
            started = monotonic()
            cases, warnings, exit_code, status = (), (), None, CheckStatus.INFRA_ERROR
            try:
                if (bound.repo_id, bound.base_commit) != (task.repo_id, pinned["revision"]):
                    raise ContractError("public check snapshot identity mismatch")
                suite_path = public_runner.SUITES[spec.kind]

                def snapshot_file(path):
                    try:
                        return read_snapshot_file(artifact_root, bound, path)
                    except WorkspaceError:
                        return None

                modules = {name: snapshot_file(name + ".py") for name in pinned["modules"]}
                if any(body is None for body in modules.values()):
                    status, warnings, exit_code = CheckStatus.FAIL, ("SUBMITTED_MODULE_MISSING",), 0
                    cases = (TestCaseResult(spec.check_id + "::<modules>", CheckStatus.FAIL, "ModuleMissing", None,
                                            None, sha256_bytes(canonical_json_bytes(
                                                (spec.check_id, "SUBMITTED_MODULE_MISSING")))),)
                else:
                    suite = pinned["suites"][spec.kind]
                    outcome = run_frames(modules, {spec.kind: suite}, {spec.kind: suite_path}, stop_at,
                                         transport=transport)[spec.kind]
                    executed = {name + ".py": body for name, body in modules.items()}
                    executed[suite_path] = suite
                    snapshot_files = {**executed, suite_path: snapshot_file(suite_path)}
                    cases = case_results(spec.check_id, outcome["cases"], executed, snapshot_files)
                    failed = outcome["load_error"] or any(c.status != CheckStatus.PASS for c in cases)
                    status, exit_code = (CheckStatus.FAIL if failed else CheckStatus.PASS), 0
                    if outcome["load_error"]:
                        warnings = ("SUBMITTED_MODULE_IMPORT_ERROR",)
                    if snapshot_files[suite_path] != suite:
                        warnings = (*warnings, "PUBLIC_SUITE_DIFFERS_FROM_SNAPSHOT")
            except docker_worker.CleanupUnconfirmed:
                raise
            except (subprocess.TimeoutExpired, TimeoutError):
                status, warnings, cases = CheckStatus.TIMEOUT, ("PUBLIC_WORKER_TIMEOUT",), ()
            except (ContractError, OSError, ValueError, subprocess.SubprocessError):
                status, warnings, cases = CheckStatus.INFRA_ERROR, ("PUBLIC_CHECK_ENVIRONMENT_ERROR",), ()
            return CheckResult(str(uuid4()), spec.check_id, spec.check_definition_hash, active_turn,
                               bound.snapshot_id, status, "TRUSTED_RUNNER" if exit_code == 0 else "UNVERIFIED_OBSERVATION",
                               exit_code, int((monotonic() - started) * 1000), environment, spec.parser_id,
                               cases, None, None, warnings)

        return PublicCheckRunner(specs, environment_hash=environment, execute=execute).run_approved(
            snapshot, check_id, deadline, turn_id=turn_id)

    run_public.environment_hash = environment
    run_public.suite_sha256 = pinned["suite_sha256"]
    return run_public
