"""Model-free preflight for the X1 track A Dev tasks (DL-039 prerequisite 5; AMD-02 dev side).

For every task package ``<TASK_ID>/`` this checks, without any model call and without private
material:

* ``SPEC``: ``task.json`` loads as ``X1Task`` (the Main ``PublicTask`` plus an explicit
  ``allowed_signature_changes`` list), IDs and check IDs match, the
  family is unique and does not reuse a Main or earlier Dev family (BQ12).
* ``ALLOWED_PATHS``: two or more allowed paths, each a top-level module of the base, named in
  the mandatory text; ``public_checks/`` is never allowed.
* ``BASE``: ``base/`` is exactly what ``build.expected_base`` produces (no drift between the four
  tasks of a repository), no symlinks, caches or private-looking files.
* ``X1_STRUCTURE``: the repository has 8–15 top-level modules and 1,000–3,000 module lines.
* ``BQ09`` (static part): no curator or variant material in the agent-facing base (no file equal
  to a variant's output, no private-looking names, public checks do not read files, environment,
  processes or network).
* ``BQ10`` (static part): the fixed requirements resolved for conditions A–E are byte-identical
  and the public snapshot is the same for all of them (one base, one mandatory text).
* ``BQ13``: modules import only the standard library and each other (runs in the pinned image).
* ``FRAMES``: policy ``aah-policy-v3`` names parser ``main-unittest-frames-v1`` and the base
  public suites run through that parser's own worker: unique ``unittest`` case IDs, typed
  failures with fingerprints, and at least one functional failure with a stable frame.
* ``BQ07``: the baseline gives functional FAIL and regression PASS, the same way twice.
* ``VARIANTS``: at least two alternatives and three partial fixes, each editing allowed paths
  only; every alternative passes both public suites and keeps the signature rule (existing
  top-level public functions keep their exact signature, except the optional parameters the
  task lists). Partial-fix results and their instruction status are recorded only.

The output is the development-side report that ``evaluation.x1_gate gate --dev-report`` reads,
in the AMD-01 objective shape (profile ``x1-objective-dev-v1``; per task ``variants`` ->
``kind``/``public_pass`` and ``checks`` with BQ07/09/10/12/13; ``variants_manifest_sha256``,
which ``evaluation.x1_curator evaluate`` matches against the kits).

The default transport runs the frames worker in a local ``python -I -S -B`` subprocess. That is
enough for parser compatibility, but it is not the pinned Docker image: before the manifest
freeze, rerun with ``--docker`` (Docker Desktop on) and keep that report.

  python -m benchmarks.x1_track_a.preflight --output <report.json> [--docker] [TASK_ID ...]
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import subprocess
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from time import monotonic

from aah.domain import (Condition, ContractError, FixedRequirements, canonical_json_bytes, dump_record, load_record,
                        resolve_condition, sha256_bytes)
from benchmarks.main_public import public_frames
from benchmarks.main_public.qualify import PublicTask
from aah.domain.wire import Identifier
from dataclasses import dataclass, fields
from evaluation.curator_check import _interface
from benchmarks.x1_track_a import build

ROOT = build.ROOT
CHECKOUT = ROOT.parents[1]
POLICY_PATH = CHECKOUT / "configs" / "policy" / "aah-policy-v3.json"
POLICY_ID = "aah-policy-v3"
VARIANTS_DIR = ROOT / "variants"
SUITES = {"P-FUNC": "public_checks/test_functional.py", "P-REG": "public_checks/test_regression.py"}
REPORT_KIND = "X1_TRACK_A_DEV_REPORT"
PROFILE = "x1-objective-dev-v1"  # AMD-01 objective-report shape, read by ``evaluation.x1_gate``
MIN_ALTERNATIVES = 2
MIN_PARTIALS = 3
MODULES_RANGE = (8, 15)
LINES_RANGE = (1000, 3000)
SUITE_DEADLINE_SECONDS = 60
# Families already used by Main v1/v2 and the follow-up Dev tasks (BQ12: no reuse in X1).
KNOWN_FAMILIES = frozenset({
    "ingest-batch-order-and-duplicate-reports", "ingest-date-notation-compatibility",
    "ingest-null-versus-zero-csv", "layout-schema-panel-list-migration", "order-batch-reservation-atomicity",
    "order-cancel-reservation-identity", "order-invoice-rounding", "preview-policy-layer-precedence",
    "schedule-rehydrate-due-tick", "schedule-retry-delay-priority", "temperature-unit-aliases",
})
PRIVATE_MARKERS = ("hidden", "private", "curator", "reference", "answer", "solution", "variant", "canary")
FORBIDDEN_SUFFIXES = (".diff", ".patch", ".pyc", ".zip", ".json")
# Names a public check may not use: reading files, environment, processes or the network.
FORBIDDEN_CHECK_NAMES = frozenset({"open", "os", "subprocess", "socket", "pathlib", "shutil", "importlib",
                                   "sys", "builtins", "eval", "exec", "__import__", "urllib", "http"})


class PreflightError(ContractError):
    """A task package cannot be checked at all (unreadable spec, missing base, bad variant file)."""


@dataclass(frozen=True)
class X1Task(PublicTask):
    """``PublicTask`` plus the explicit signature allowances of one X1 task.

    Each entry of ``allowed_signature_changes`` is ``<module>.<function>:<parameter>``: that
    top-level function may gain that one optional parameter (appended, with a default). Every
    other existing public function keeps its exact signature, as the Main curator judge requires.
    """

    allowed_signature_changes: tuple[Identifier, ...]

    def validate(self):
        super().validate()
        seen = set()
        for entry in self.allowed_signature_changes:
            target, _, parameter = entry.partition(":")
            module, _, function = target.partition(".")
            if (not parameter.isidentifier() or not module.isidentifier() or not function.isidentifier()
                    or f"{module}.py" not in self.allowed_change_paths or entry in seen):
                raise ContractError(f"bad allowed_signature_changes entry: {entry}")
            seen.add(entry)

    def public_task(self) -> PublicTask:
        """The plain Main record (for code that only knows ``PublicTask``)."""
        return PublicTask(**{f.name: getattr(self, f.name) for f in fields(PublicTask)})

    def allowances(self) -> dict[tuple[str, str], set[str]]:
        out: dict[tuple[str, str], set[str]] = {}
        for entry in self.allowed_signature_changes:
            target, _, parameter = entry.partition(":")
            module, _, function = target.partition(".")
            out.setdefault((module, function), set()).add(parameter)
        return out


# -- transports ------------------------------------------------------------------------------

def local_transport(script: bytes, flags, request: bytes, deadline: float) -> subprocess.CompletedProcess:
    """Run the frames worker in an isolated local interpreter (no site, no user path, no cache)."""
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise subprocess.TimeoutExpired("local frames worker", 0)
    env = {key: value for key, value in os.environ.items()
           if key.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH"}}
    return subprocess.run([sys.executable, *flags, "-c", script.decode("utf-8")], input=request,
                          capture_output=True, timeout=remaining, env=env)


def docker_transport(script, flags, request, deadline):
    from benchmarks.smoke import docker_worker
    return docker_worker.run(script, flags, request, deadline)


# -- loading ---------------------------------------------------------------------------------

def load_task(task_dir: Path) -> tuple[X1Task, bytes]:
    try:
        data = (task_dir / "task.json").read_bytes()
        return load_record(X1Task, data), data
    except (OSError, ValueError) as exc:
        raise PreflightError(f"{task_dir.name}: unreadable task.json ({exc})") from None


def load_variants(task_id: str, variants_dir: Path = VARIANTS_DIR) -> list[dict]:
    path = variants_dir / f"{task_id}.py"
    if not path.is_file():
        return []
    spec = spec_from_file_location(f"x1_variants_{task_id.replace('-', '_')}", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    variants = list(module.VARIANTS)
    names = [v["name"] for v in variants]
    if len(names) != len(set(names)):
        raise PreflightError(f"{task_id}: duplicate variant names")
    for variant in variants:
        if variant.get("kind") not in {"alternative", "partial"} or not variant.get("edits"):
            raise PreflightError(f"{task_id}/{variant.get('name')}: variant needs a kind and edits")
    return variants


def apply_edits(files: dict[str, bytes], edits) -> dict[str, bytes]:
    """Apply ``(path, old, new)`` edits in order; ``old`` None replaces the whole file."""
    out: dict[str, str] = {}
    for path, old, new in edits:
        text = out.get(path)
        if text is None:
            if path not in files:
                raise PreflightError(f"edit targets a file the base does not have: {path}")
            text = files[path].decode("utf-8")
        if old is None:
            text = new
        else:
            if text.count(old) != 1:
                raise PreflightError(f"edit text must occur exactly once in {path}: {old[:60]!r}")
            text = text.replace(old, new)
        out[path] = text
    return {path: text.encode("utf-8") for path, text in out.items()}


def _extends(old, new, added: set[str]) -> bool:
    """``new`` is ``old`` with only parameters from ``added`` appended, each with a default."""
    (o_pos, o_args, o_kw, o_var, o_kwarg, o_def, o_kwdef, o_dec) = old
    (n_pos, n_args, n_kw, n_var, n_kwarg, n_def, n_kwdef, n_dec) = new
    if (n_pos, n_var, n_kwarg, n_dec) != (o_pos, o_var, o_kwarg, o_dec):
        return False
    extra_args, extra_kw = n_args[len(o_args):], n_kw[len(o_kw):]
    if n_args[:len(o_args)] != o_args or n_kw[:len(o_kw)] != o_kw:
        return False
    if not extra_args and not extra_kw:
        return False
    if (set(extra_args) | set(extra_kw)) - added or set(extra_args) & set(extra_kw):
        return False
    # Positional defaults align to the end: the old defaults stay, every added one has a default.
    if len(n_def) != len(o_def) + len(extra_args) or n_def[:len(o_def)] != o_def:
        return False
    return n_kwdef[:len(o_kwdef)] == o_kwdef and all(d is not None for d in n_kwdef[len(o_kwdef):])


def signature_problems(base: dict[str, bytes], changed: dict[str, bytes | None],
                       allowances: dict[tuple[str, str], set[str]]) -> list[str]:
    """The Main rule (existing top-level public functions keep their exact signature) plus the
    task's explicit ``allowed_signature_changes``. New functions are allowed; nothing else is."""
    problems = []
    for path in sorted(changed):
        module = path[:-3]
        if "/" in path or not path.endswith(".py") or path not in base:
            continue
        if changed[path] is None or not changed[path]:
            problems.append(f"{path}: module removed")
            continue
        try:
            old, new = _interface(base[path]), _interface(changed[path])
        except (SyntaxError, ContractError) as exc:
            problems.append(f"{path}: {type(exc).__name__}")
            continue
        for function, signature in sorted(old.items()):
            if new.get(function) == signature:
                continue
            added = allowances.get((module, function), set())
            if function in new and added and _extends(signature, new[function], added):
                continue
            problems.append(f"{module}.{function}: signature changed")
    return problems


def modules_of(files: dict[str, bytes]) -> dict[str, bytes]:
    return {name[:-3]: body for name, body in files.items()
            if "/" not in name and name.endswith(".py") and name[:-3].isidentifier()}


# -- public suites through the frames parser -------------------------------------------------

def run_public(files: dict[str, bytes], transport) -> dict:
    """Both public suites on ``files`` -> {kind: {"status", "load_error", "cases"}}."""
    modules = modules_of(files)
    suites = {kind: files[path] for kind, path in SUITES.items()}
    outcome = public_frames.run_frames(modules, suites, dict(SUITES), monotonic() + SUITE_DEADLINE_SECONDS,
                                       transport=transport)
    executed = {name + ".py": body for name, body in modules.items()}
    result = {}
    for kind, path in SUITES.items():
        cases = public_frames.case_results(f"X1-{kind}", outcome[kind]["cases"], {**executed, path: suites[kind]},
                                           {**executed, path: suites[kind]})
        failed = outcome[kind]["load_error"] or any(c.status.value != "PASS" for c in cases)
        result[kind] = {"status": "FAIL" if failed else "PASS", "load_error": outcome[kind]["load_error"],
                        "cases": cases}
    return result


def summary(result: dict) -> dict:
    return {kind: value["status"] for kind, value in result.items()}


def frames_problems(result: dict) -> list[str]:
    problems = []
    for kind, path in SUITES.items():
        cases = result[kind]["cases"]
        if result[kind]["load_error"]:
            problems.append(f"{kind}: suite failed to load")
        for case in cases:
            parts = case.test_id.split("::")
            if parts[0] != path or len(parts) != 3 or not parts[2].startswith("test"):
                problems.append(f"{kind}: case is not a unittest TestCase method: {case.test_id}")
            if case.status.value != "PASS" and (case.error_type is None or case.fingerprint is None):
                problems.append(f"{kind}: failing case without type or fingerprint: {case.test_id}")
    failing = [c for c in result["P-FUNC"]["cases"] if c.status.value != "PASS"]
    if failing and not any(c.frame is not None for c in failing):
        problems.append("P-FUNC: no failing case has a stable frame")
    return problems


# -- static checks ---------------------------------------------------------------------------

def _imports(body: bytes) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(body)):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                names.add(".")
            elif node.module:
                names.add(node.module.split(".")[0])
    return names


def check_imports(files: dict[str, bytes]) -> list[str]:
    modules = set(modules_of(files))
    problems = []
    for name, body in sorted(files.items()):
        if not name.endswith(".py"):
            continue
        for imported in sorted(_imports(body)):
            if imported not in modules and imported not in sys.stdlib_module_names:
                problems.append(f"{name} imports {imported}, which is neither standard library nor a task module")
    return problems


def check_public_suite_access(files: dict[str, bytes]) -> list[str]:
    problems = []
    for path in SUITES.values():
        tree = ast.parse(files[path])
        used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | _imports(files[path])
        for name in sorted(used & FORBIDDEN_CHECK_NAMES):
            problems.append(f"{path} uses {name}")
    return problems


def check_base_files(base: Path, files: dict[str, bytes]) -> list[str]:
    problems = []
    for path in sorted(base.rglob("*")):
        rel = path.relative_to(base).as_posix()
        if path.is_symlink():
            problems.append(f"symlink in base: {rel}")
        if "__pycache__" in path.parts or rel.startswith(".") or "/." in rel:
            problems.append(f"cache or hidden entry in base: {rel}")
    for name in files:
        lowered = name.lower()
        if any(marker in lowered for marker in PRIVATE_MARKERS) or lowered.endswith(FORBIDDEN_SUFFIXES):
            problems.append(f"private-looking file in base: {name}")
    for name, body in sorted(files.items()):
        if b"\r" in body:
            problems.append(f"CR in base file (expected LF line endings): {name}")
        if name.endswith(".py") and not body.isascii():
            # The frames worker reads its JSON payload in the interpreter's locale encoding.
            problems.append(f"executed source is not ASCII (use escapes): {name}")
    shadowed = sorted(set(modules_of(files)) & set(sys.stdlib_module_names))
    problems.extend(f"module shadows the standard library: {name}" for name in shadowed)
    return problems


def condition_inputs(task: PublicTask) -> dict[str, str]:
    """Fixed requirements per condition A–E; BQ10 needs them byte-identical."""
    rows = {}
    for condition in Condition:
        resolve_condition(condition)
        fixed = FixedRequirements(task.task, task.mandatory_text, sha256_bytes(task.mandatory_text.encode("utf-8")),
                                  "public-copy-only", task.approved_check_ids)
        rows[condition.value] = sha256_bytes(dump_record(fixed))
    return rows


def policy_problems(path: Path = POLICY_PATH) -> tuple[list[str], str | None]:
    try:
        data = path.read_bytes()
        policy = json.loads(data)
    except (OSError, ValueError) as exc:
        return [f"policy file unreadable: {exc}"], None
    problems = []
    if policy.get("version_id") != POLICY_ID:
        problems.append(f"policy version is {policy.get('version_id')}, expected {POLICY_ID}")
    if policy.get("public_check_parser") != public_frames.PARSER:
        problems.append(f"policy parser {policy.get('public_check_parser')} is not {public_frames.PARSER}")
    if policy.get("unittest_classes") is not True or policy.get("restrict_to_allowed_paths") is not True:
        problems.append("policy must enable unittest_classes and restrict_to_allowed_paths")
    return problems, sha256_bytes(data)


# -- per task --------------------------------------------------------------------------------

def check_task(task_dir: Path, transport, *, families_seen: dict[str, str], variants_dir: Path = VARIANTS_DIR,
               repos: Path = build.REPOS) -> dict:
    task, spec_bytes = load_task(task_dir)
    problems: dict[str, list[str]] = {name: [] for name in (
        "SPEC", "ALLOWED_PATHS", "BASE", "X1_STRUCTURE", "BQ09", "BQ10", "BQ12", "BQ13", "FRAMES", "BQ07", "VARIANTS")}
    if task.task_id != task_dir.name:
        problems["SPEC"].append("task_id differs from the directory name")
    if task.approved_check_ids != (f"{task.task_id}-P-FUNC", f"{task.task_id}-P-REG"):
        problems["SPEC"].append("approved check IDs must be <task>-P-FUNC and <task>-P-REG")
    if task.doc_state != "NORMAL":
        problems["SPEC"].append("X1 track A tasks use doc_state NORMAL")
    family = task.task_family_id
    if family in KNOWN_FAMILIES:
        problems["BQ12"].append(f"family {family} is already used by Main or earlier Dev tasks")
    if family in families_seen:
        problems["BQ12"].append(f"family {family} is also used by {families_seen[family]}")
    families_seen.setdefault(family, task.task_id)

    base = task_dir / "base"
    try:
        expected = build.expected_base(task_dir, repos)
    except (OSError, ValueError, KeyError) as exc:
        raise PreflightError(f"{task.task_id}: cannot build the expected base ({exc})") from None
    actual = build.repo_files(base) if base.is_dir() else {}
    if actual != expected:
        drift = sorted(set(actual) ^ set(expected)) + sorted(n for n in set(actual) & set(expected)
                                                              if actual[n] != expected[n])
        problems["BASE"].append("base differs from build output: " + ", ".join(drift[:8]))
    files = expected
    problems["BASE"].extend(check_base_files(base, actual))
    for path in SUITES.values():
        if path not in files:
            raise PreflightError(f"{task.task_id}: missing {path}")

    modules = modules_of(files)
    allowed = task.allowed_change_paths
    if len(allowed) < 2:
        problems["ALLOWED_PATHS"].append("an X1 task must allow (and need) two or more files")
    for path in allowed:
        if "/" in path or path[:-3] not in modules:
            problems["ALLOWED_PATHS"].append(f"allowed path is not a top-level module of the base: {path}")
        if path not in task.mandatory_text:
            problems["ALLOWED_PATHS"].append(f"mandatory text does not name the allowed path {path}")
    lines = sum(body.decode("utf-8").count("\n") for body in modules.values())
    if not MODULES_RANGE[0] <= len(modules) <= MODULES_RANGE[1]:
        problems["X1_STRUCTURE"].append(f"{len(modules)} modules, expected {MODULES_RANGE}")
    if not LINES_RANGE[0] <= lines <= LINES_RANGE[1]:
        problems["X1_STRUCTURE"].append(f"{lines} module lines, expected {LINES_RANGE}")
    problems["BQ13"].extend(check_imports(files))
    problems["BQ09"].extend(check_public_suite_access(files))

    inputs = condition_inputs(task)
    if len(set(inputs.values())) != 1:
        problems["BQ10"].append("fixed requirements differ between conditions")
    snapshot = sha256_bytes(canonical_json_bytes(sorted((n, sha256_bytes(b)) for n, b in files.items())))
    readme = files.get("README.md", b"").decode("utf-8")
    if task.task not in readme or task.mandatory_text not in readme:
        problems["BQ10"].append("README task section differs from task.json")

    baseline_runs = []
    try:
        for _ in range(2):
            baseline_runs.append(run_public(files, transport))
    except (ContractError, OSError, ValueError, subprocess.SubprocessError) as exc:
        problems["FRAMES"].append(f"frames worker failed on the baseline: {type(exc).__name__}: {exc}")
    if baseline_runs:
        problems["FRAMES"].extend(frames_problems(baseline_runs[0]))
        statuses = [summary(run) for run in baseline_runs]
        if statuses[0] != {"P-FUNC": "FAIL", "P-REG": "PASS"}:
            problems["BQ07"].append(f"baseline must be functional FAIL and regression PASS, got {statuses[0]}")
        fingerprints = [[(c.test_id, c.status.value, c.fingerprint) for k in SUITES for c in run[k]["cases"]]
                        for run in baseline_runs]
        if len(baseline_runs) == 2 and (statuses[0] != statuses[1] or fingerprints[0] != fingerprints[1]):
            problems["BQ07"].append("baseline results differ between the two runs")

    variants = load_variants(task.task_id, variants_dir)
    records = {}
    produced: dict[str, bytes] = {}
    for variant in variants:
        try:
            changed = apply_edits(files, variant["edits"])
        except PreflightError as exc:
            problems["VARIANTS"].append(f"{variant['name']}: {exc}")
            continue
        outside = sorted(set(changed) - set(allowed))
        if outside:
            problems["VARIANTS"].append(f"{variant['name']} edits paths outside the allowed list: {outside}")
        produced.update({f"{variant['name']}:{p}": b for p, b in changed.items()})
        try:
            status = summary(run_public({**files, **changed}, transport))
        except (ContractError, OSError, ValueError, subprocess.SubprocessError) as exc:
            problems["VARIANTS"].append(f"{variant['name']}: public run failed: {type(exc).__name__}")
            continue
        signature = signature_problems(files, changed, task.allowances())
        records[variant["name"]] = {"kind": variant["kind"], "public_pass": set(status.values()) == {"PASS"},
                                    "public": status, "edited_paths": sorted(changed),
                                    "instruction": "FAIL" if signature or outside else "PASS",
                                    "intent": variant.get("intent")}
        if signature and variant["kind"] == "alternative":
            problems["VARIANTS"].append(f"alternative {variant['name']} breaks the signature rule: {signature}")
    alternatives = [n for n, r in records.items() if r["kind"] == "alternative"]
    partials = [n for n, r in records.items() if r["kind"] == "partial"]
    if len(alternatives) < MIN_ALTERNATIVES:
        problems["VARIANTS"].append(f"{len(alternatives)} alternatives, need {MIN_ALTERNATIVES}")
    if len(partials) < MIN_PARTIALS:
        problems["VARIANTS"].append(f"{len(partials)} partial fixes, need {MIN_PARTIALS}")
    for name in alternatives:
        if not records[name]["public_pass"]:
            problems["VARIANTS"].append(f"alternative {name} fails the public checks: {records[name]['public']}")
    for name in partials:
        if len(records[name]["edited_paths"]) == 0:
            problems["VARIANTS"].append(f"partial {name} changes nothing")
    leaked = sorted(key for key, body in produced.items()
                    if key.split(":", 1)[1] in files and files[key.split(":", 1)[1]] == body)
    if leaked:
        problems["VARIANTS"].append(f"variant output equals the base (no-op edit): {leaked}")
    variant_bodies = {body for key, body in produced.items()}
    in_base = sorted(name for name, body in files.items() if body in variant_bodies and name in allowed)
    if in_base:
        problems["BQ09"].append(f"a variant's file is already in the base: {in_base}")

    checks = {name: "FAIL" if items else "PASS" for name, items in problems.items()}
    return {
        "task_id": task.task_id, "repo_id": task.repo_id, "task_family_id": family, "doc_state": task.doc_state,
        "public_spec_sha256": sha256_bytes(spec_bytes), "base_files_sha256": snapshot,
        "allowed_change_paths": list(allowed), "module_count": len(modules), "module_lines": lines,
        "condition_inputs_sha256": sorted(set(inputs.values())),
        "baseline_public": [summary(run) for run in baseline_runs],
        "baseline_failing_cases": sorted(c.test_id for c in (baseline_runs[0]["P-FUNC"]["cases"] if baseline_runs else ())
                                         if c.status.value != "PASS"),
        "variants": records,
        "partials_passing_public": sum(1 for n in partials if records[n]["public_pass"]),
        "checks": checks,
        "problems": {name: items for name, items in problems.items() if items},
    }


def materialize(task_dir: Path, variants_dir: Path = VARIANTS_DIR) -> list[dict]:
    """Each variant of one task as whole changed files: ``{name, kind, intent, files: {path: bytes}}``."""
    files = build.repo_files(task_dir / "base")
    return [{"name": v["name"], "kind": v["kind"], "intent": v.get("intent"),
             "files": apply_edits(files, v["edits"])} for v in load_variants(task_dir.name, variants_dir)]


def variants_manifest(root: Path = ROOT, variants_dir: Path = VARIANTS_DIR, task_ids=None) -> tuple[dict, str]:
    """Hashes of every variant's changed files, per task, and the manifest hash both reports carry."""
    manifest = {}
    for task_dir in build.task_dirs(root):
        if task_ids and task_dir.name not in set(task_ids):
            continue
        manifest[task_dir.name] = {v["name"]: {"kind": v["kind"], "files": {p: sha256_bytes(b) for p, b in sorted(v["files"].items())}}
                                   for v in materialize(task_dir, variants_dir)}
    return manifest, sha256_bytes(canonical_json_bytes(manifest))


def run(task_ids=None, *, transport=local_transport, transport_name="local-subprocess", docker_identity=None,
        root: Path = ROOT,
        variants_dir: Path = VARIANTS_DIR, repos: Path = build.REPOS, policy_path: Path = POLICY_PATH) -> dict:
    dirs = build.task_dirs(root)
    if task_ids:
        unknown = set(task_ids) - {d.name for d in dirs}
        if unknown:
            raise PreflightError(f"unknown tasks: {sorted(unknown)}")
        dirs = [d for d in dirs if d.name in set(task_ids)]
    policy_issues, policy_hash = policy_problems(policy_path)
    families: dict[str, str] = {}
    tasks = {}
    for task_dir in dirs:
        tasks[task_dir.name] = check_task(task_dir, transport, families_seen=families, variants_dir=variants_dir,
                                          repos=repos)
        if policy_issues:
            tasks[task_dir.name]["checks"]["FRAMES"] = "FAIL"
            tasks[task_dir.name]["problems"].setdefault("FRAMES", []).extend(policy_issues)
    passed = sorted(t for t, r in tasks.items() if set(r["checks"].values()) == {"PASS"})
    _, manifest_hash = variants_manifest(root, variants_dir, [d.name for d in dirs])
    return {
        "schema_version": "1.0", "kind": REPORT_KIND, "profile": PROFILE, "amendment": "AMD-02",
        "variants_manifest_sha256": manifest_hash, "docker": docker_identity,
        "model_calls": 0, "private_material_read": False,
        "policy": {"version_id": POLICY_ID, "sha256": policy_hash, "parser": public_frames.PARSER},
        "frames_worker_sha256": public_frames.WORKER_SHA256, "transport": transport_name,
        "status": "PASS" if tasks and len(passed) == len(tasks) else "FAIL",
        "tasks_passed": len(passed), "tasks_total": len(tasks), "tasks": tasks,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tasks", nargs="*")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--docker", action="store_true", help="run the frames worker in the pinned Docker image")
    args = parser.parse_args(argv)
    transport, name = (docker_transport, "docker-pinned-image") if args.docker else (local_transport, "local-subprocess")
    try:
        identity = None
        if args.docker:
            from benchmarks.smoke import docker_worker
            identity = docker_worker.identity()
        report = run(args.tasks or None, transport=transport, transport_name=name, docker_identity=identity)
    except PreflightError as exc:
        print("X1_PREFLIGHT_BLOCKED", exc, file=sys.stderr)
        return 2
    for task_id, task in report["tasks"].items():
        failed = sorted(k for k, v in task["checks"].items() if v != "PASS")
        variants = task["variants"]
        print(task_id, "PASS" if not failed else "FAIL " + ",".join(failed),
              f"alternatives={sum(v['kind'] == 'alternative' and v['public_pass'] for v in variants.values())}",
              f"partials_public_pass={task['partials_passing_public']}/"
              f"{sum(v['kind'] == 'partial' for v in variants.values())}")
        for check, items in task["problems"].items():
            for item in items:
                print("   ", check, item)
    body = canonical_json_bytes(report)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(body)
        print("X1_PREFLIGHT_REPORT", args.output, sha256_bytes(body))
    print("X1_PREFLIGHT", report["status"], f"{report['tasks_passed']}/{report['tasks_total']}", report["transport"])
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
