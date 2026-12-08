"""Unit tests for the X1 track A model-free preflight (benchmarks/x1_track_a/preflight.py).

Synthetic tasks live in pytest's tmp_path; the real task packages are only read (no worker run
for them here). The frames-worker tests start a local ``python -I -S -B`` subprocess, as the
preflight itself does.
"""

import json
from pathlib import Path

import pytest

from aah.domain import Condition
from benchmarks.main_public import public_frames
from benchmarks.x1_track_a import build, preflight
from evaluation import amd02_gate, x1_gate

TASK_ID = "X1A-TINY-01"
REPO_ID = "X1-TINY"

UTIL = b"def clamp(value):\n    return max(0, min(value, 10))\n"
CALC = b"from util import clamp\n\n\ndef scale(value, factor):\n    return clamp(value * factor)\n"
FUNCTIONAL = b"""import unittest

from calc import scale


class Scale(unittest.TestCase):
    def test_large_values(self):
        self.assertEqual(scale(20, 2), 40)


if __name__ == "__main__":
    unittest.main()
"""
REGRESSION = b"""import unittest

from calc import scale


class Existing(unittest.TestCase):
    def test_small_values(self):
        self.assertEqual(scale(1, 2), 2)
        self.assertEqual(scale(-3, 2), 0)


if __name__ == "__main__":
    unittest.main()
"""
VARIANTS = '''VARIANTS = [
    {"name": "alt-limit", "kind": "alternative", "intent": "raise the limit",
     "edits": [("util.py", "min(value, 10)", "min(value, 100)")]},
    {"name": "alt-own-clamp", "kind": "alternative", "intent": "clamp in calc",
     "edits": [("calc.py", "    return clamp(value * factor)\\n", "    return max(0, min(value * factor, 100))\\n")]},
    {"name": "partial-fifty", "kind": "partial", "intent": "limit 50",
     "edits": [("util.py", "min(value, 10)", "min(value, 50)")]},
    {"name": "partial-no-floor", "kind": "partial", "intent": "drops the floor",
     "edits": [("util.py", "max(0, min(value, 10))", "min(value, 100)")]},
    {"name": "partial-twenty", "kind": "partial", "intent": "limit 20",
     "edits": [("util.py", "min(value, 10)", "min(value, 20)")]},
]
'''


def make_task(tmp_path: Path, *, variants: str = VARIANTS, family: str = "tiny-scale-limit") -> dict:
    root, repos, variants_dir = tmp_path / "tasks", tmp_path / "repos", tmp_path / "variants"
    repo = repos / REPO_ID
    repo.mkdir(parents=True)
    (repo / "README.md").write_bytes(b"# tiny\n")
    (repo / "util.py").write_bytes(UTIL)
    (repo / "calc.py").write_bytes(CALC)
    task_dir = root / TASK_ID
    checks = task_dir / "base" / "public_checks"
    checks.mkdir(parents=True)
    (checks / "test_functional.py").write_bytes(FUNCTIONAL)
    (checks / "test_regression.py").write_bytes(REGRESSION)
    spec = {"schema_version": "1.0", "task_id": TASK_ID, "repo_id": REPO_ID, "task_family_id": family,
            "doc_state": "NORMAL", "task": "Let scale reach 100.", "mandatory_text": "Change calc.py and util.py only.",
            "allowed_change_paths": ["calc.py", "util.py"],
            "approved_check_ids": [f"{TASK_ID}-P-FUNC", f"{TASK_ID}-P-REG"]}
    (task_dir / "task.json").write_text(json.dumps(spec), encoding="utf-8")
    build.build(task_dir, repos)
    variants_dir.mkdir()
    (variants_dir / f"{TASK_ID}.py").write_text(variants, encoding="utf-8")
    policy = tmp_path / "policy.json"
    policy.write_text(json.dumps({"version_id": preflight.POLICY_ID, "public_check_parser": public_frames.PARSER,
                                  "unittest_classes": True, "restrict_to_allowed_paths": True}), encoding="utf-8")
    return {"root": root, "repos": repos, "variants_dir": variants_dir, "task_dir": task_dir, "policy": policy}


@pytest.fixture
def small_repo_limits(monkeypatch):
    """The synthetic repository is far below the X1 size limits; relax them for these tests."""
    monkeypatch.setattr(preflight, "MODULES_RANGE", (2, 15))
    monkeypatch.setattr(preflight, "LINES_RANGE", (1, 3000))


# -- pure helpers ----------------------------------------------------------------------------

def test_apply_edits_replaces_exactly_once_and_chains():
    files = {"a.py": b"x = 1\ny = 2\n", "b.py": b"z = 3\n"}
    out = preflight.apply_edits(files, [("a.py", "x = 1", "x = 10"), ("a.py", "y = 2", "y = 20"),
                                        ("b.py", None, "z = 30\n")])
    assert out == {"a.py": b"x = 10\ny = 20\n", "b.py": b"z = 30\n"}
    assert files["a.py"] == b"x = 1\ny = 2\n"


@pytest.mark.parametrize("edits", [
    [("a.py", "missing", "x")],
    [("a.py", "1", "x")],
    [("c.py", None, "x")],
])
def test_apply_edits_rejects_absent_ambiguous_or_unknown_targets(edits):
    with pytest.raises(preflight.PreflightError):
        preflight.apply_edits({"a.py": b"v = 1\nw = 1\n"}, edits)


def test_base_file_checks_flag_cr_non_ascii_private_names_and_shadowing(tmp_path):
    base = tmp_path / "base"
    (base / "__pycache__").mkdir(parents=True)
    (base / ".hidden").write_bytes(b"")
    files = {"ok.py": b"x = 1\n", "crlf.py": b"x = 1\r\n", "accent.py": "s = 'é'\n".encode("utf-8"),
             "reference_patch.py": b"", "notes.diff": b"", "json.py": b"", "README.md": "é\n".encode("utf-8")}
    problems = preflight.check_base_files(base, files)
    text = "\n".join(problems)
    assert "cache or hidden entry in base: .hidden" in text and "cache or hidden entry in base: __pycache__" in text
    assert "CR in base file (expected LF line endings): crlf.py" in problems
    assert "executed source is not ASCII (use escapes): accent.py" in problems
    assert "private-looking file in base: reference_patch.py" in problems
    assert "private-looking file in base: notes.diff" in problems
    assert "module shadows the standard library: json" in problems
    assert not any("README.md" in p or "ok.py" in p for p in problems)


def test_public_suite_access_and_imports():
    clean = {"public_checks/test_functional.py": b"import unittest\nfrom calc import scale\n",
             "public_checks/test_regression.py": b"import unittest\n", "calc.py": b"import math\n"}
    assert preflight.check_public_suite_access(clean) == []
    assert preflight.check_imports(clean) == []
    leaky = dict(clean)
    leaky["public_checks/test_functional.py"] = b"import os\nopen('x')\n"
    leaky["calc.py"] = b"import requests\nfrom . import util\n"
    assert preflight.check_public_suite_access(leaky) == ["public_checks/test_functional.py uses open",
                                                          "public_checks/test_functional.py uses os"]
    assert preflight.check_imports(leaky) == [
        "calc.py imports ., which is neither standard library nor a task module",
        "calc.py imports requests, which is neither standard library nor a task module"]


def test_condition_inputs_are_identical_for_every_condition(tmp_path):
    paths = make_task(tmp_path)
    task, _ = preflight.load_task(paths["task_dir"])
    rows = preflight.condition_inputs(task)
    assert set(rows) == {condition.value for condition in Condition}
    assert len(set(rows.values())) == 1


def test_policy_problems(tmp_path):
    paths = make_task(tmp_path)
    assert preflight.policy_problems(paths["policy"])[0] == []
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"version_id": "aah-policy-v2", "public_check_parser": "other",
                               "unittest_classes": False}), encoding="utf-8")
    problems, digest = preflight.policy_problems(bad)
    assert len(problems) == 3 and digest is not None
    assert preflight.policy_problems(tmp_path / "missing.json")[1] is None


def test_known_families_cover_main_families():
    main = {"ingest-batch-order-and-duplicate-reports", "ingest-date-notation-compatibility",
            "ingest-null-versus-zero-csv", "layout-schema-panel-list-migration", "order-batch-reservation-atomicity",
            "order-cancel-reservation-identity", "order-invoice-rounding", "preview-policy-layer-precedence",
            "schedule-rehydrate-due-tick", "schedule-retry-delay-priority", "temperature-unit-aliases"}
    assert main <= preflight.KNOWN_FAMILIES


# -- the real task packages (read only, no worker runs) -------------------------------------

def test_real_packages_are_complete_and_consistent():
    dirs = build.task_dirs(preflight.ROOT)
    assert len(dirs) == 24
    families = set()
    repos = {}
    for task_dir in dirs:
        task, _ = preflight.load_task(task_dir)
        assert task.task_id == task_dir.name
        assert task.task_family_id not in preflight.KNOWN_FAMILIES
        families.add(task.task_family_id)
        repos.setdefault(task.repo_id, []).append(task.task_id)
        assert len(task.allowed_change_paths) >= 2
        assert len(set(preflight.condition_inputs(task).values())) == 1
        assert build.repo_files(task_dir / "base") == build.expected_base(task_dir), f"{task_dir.name} drifted"
        variants = preflight.load_variants(task.task_id)
        kinds = [variant["kind"] for variant in variants]
        assert kinds.count("alternative") >= 2 and kinds.count("partial") >= 3
        for variant in variants:
            assert {path for path, _, _ in variant["edits"]} <= set(task.allowed_change_paths)
    assert len(families) == 24
    assert len(repos) == 6 and all(len(ids) == 4 for ids in repos.values())


# -- the frames worker on a synthetic task ---------------------------------------------------

def test_check_task_passes_a_good_synthetic_task(tmp_path, small_repo_limits):
    paths = make_task(tmp_path)
    result = preflight.check_task(paths["task_dir"], preflight.local_transport, families_seen={},
                                  variants_dir=paths["variants_dir"], repos=paths["repos"])
    assert result["problems"] == {}
    assert set(result["checks"].values()) == {"PASS"}
    assert result["baseline_public"] == [{"P-FUNC": "FAIL", "P-REG": "PASS"}] * 2
    assert result["baseline_failing_cases"] == ["public_checks/test_functional.py::Scale::test_large_values"]
    assert {name: v["public_pass"] for name, v in result["variants"].items()} == {
        "alt-limit": True, "alt-own-clamp": True, "partial-fifty": True, "partial-no-floor": False,
        "partial-twenty": False}
    assert result["partials_passing_public"] == 1


def test_check_task_without_relaxed_limits_fails_the_structure_check(tmp_path):
    paths = make_task(tmp_path)
    result = preflight.check_task(paths["task_dir"], preflight.local_transport, families_seen={},
                                  variants_dir=paths["variants_dir"], repos=paths["repos"])
    assert result["checks"]["X1_STRUCTURE"] == "FAIL"
    assert result["checks"]["BQ07"] == "PASS"


def test_check_task_detects_drift_reuse_and_bad_variants(tmp_path, small_repo_limits):
    bad_variants = VARIANTS.replace('("util.py", "min(value, 10)", "min(value, 100)")',
                                    '("public_checks/test_functional.py", "40", "10")')
    paths = make_task(tmp_path, variants=bad_variants, family="order-invoice-rounding")
    (paths["task_dir"] / "base" / "util.py").write_bytes(UTIL + b"# edited by hand\n")
    seen = {}
    result = preflight.check_task(paths["task_dir"], preflight.local_transport, families_seen=seen,
                                  variants_dir=paths["variants_dir"], repos=paths["repos"])
    assert result["checks"]["BASE"] == "FAIL"
    assert result["checks"]["BQ12"] == "FAIL"
    assert result["checks"]["VARIANTS"] == "FAIL"
    assert any("outside the allowed list" in p for p in result["problems"]["VARIANTS"])
    assert seen == {"order-invoice-rounding": TASK_ID}


def test_run_report_feeds_the_x1_gate(tmp_path, small_repo_limits):
    paths = make_task(tmp_path)
    report = preflight.run(transport=preflight.local_transport, root=paths["root"],
                           variants_dir=paths["variants_dir"], repos=paths["repos"], policy_path=paths["policy"])
    assert (report["kind"], report["status"], report["model_calls"], report["private_material_read"]) == (
        preflight.REPORT_KIND, "PASS", 0, False)
    assert report["policy"]["parser"] == public_frames.PARSER
    assert report["frames_worker_sha256"] == public_frames.WORKER_SHA256
    dev = report["tasks"][TASK_ID]
    curator = {"variants": {name: {"kind": v["kind"], "status": "PASS"} for name, v in dev["variants"].items()},
               "checks": {name: "PASS" for name in x1_gate.CURATOR_CHECKS}}
    decision = x1_gate.gate_task(dev, curator)
    assert decision["amd02"]["status"] == "PASS" and decision["decision"] == "AWAIT_REVIEW"
    curator["variants"]["alt-limit"]["status"] = "FAIL"
    assert x1_gate.gate_task(dev, curator)["amd02"]["reason"] == "ALTERNATIVE_FAILS_PRIVATE_CHECKS"
    public = {name: {"kind": v["kind"], "public_pass": v["public_pass"]} for name, v in dev["variants"].items()}
    assert amd02_gate.bq04_06(public, curator["variants"])["public_pass_private_fail"] == ["alt-limit"]


def test_run_rejects_unknown_tasks_and_flags_a_bad_policy(tmp_path, small_repo_limits):
    paths = make_task(tmp_path)
    with pytest.raises(preflight.PreflightError):
        preflight.run(["X1A-NOPE-01"], root=paths["root"], variants_dir=paths["variants_dir"], repos=paths["repos"],
                      policy_path=paths["policy"])
    report = preflight.run(root=paths["root"], variants_dir=paths["variants_dir"], repos=paths["repos"],
                           policy_path=tmp_path / "missing.json")
    assert report["status"] == "FAIL"
    assert report["tasks"][TASK_ID]["checks"]["FRAMES"] == "FAIL"
