"""Unit tests for the X1 track A curator batch (evaluation/x1_curator.py).

Everything runs on a synthetic task in pytest's tmp_path with the local ``python -I -S -B``
transport and a stand-in Docker identity; the suites below are written for that synthetic
task only (no real X1 private material exists or is read here).
"""

import json

import pytest

from aah.domain import ContractError
from benchmarks.x1_track_a import build, preflight
from evaluation import x1_curator, x1_gate
from test_x1_track_a_preflight import TASK_ID, make_task

IDENTITY = {"image": "stand-in", "digest": "sha256:" + "0" * 64}
CURATOR_FUNCTIONAL = b"""import unittest

from calc import scale


class Large(unittest.TestCase):
    def test_reaches_ninety(self):
        self.assertEqual(scale(30, 3), 90)


if __name__ == "__main__":
    unittest.main()
"""
CURATOR_REGRESSION = b"""import unittest

from calc import scale


class Floor(unittest.TestCase):
    def test_negative_is_zero(self):
        self.assertEqual(scale(-5, 3), 0)
        self.assertEqual(scale(2, 3), 6)


if __name__ == "__main__":
    unittest.main()
"""


@pytest.fixture
def small_repo_limits(monkeypatch):
    monkeypatch.setattr(preflight, "MODULES_RANGE", (2, 15))
    monkeypatch.setattr(preflight, "LINES_RANGE", (1, 3000))


@pytest.fixture
def setup(tmp_path, monkeypatch, small_repo_limits):
    paths = make_task(tmp_path)
    suite_doc, review_doc = tmp_path / "suite.md", tmp_path / "review.md"
    suite_doc.write_bytes(b"# suite instructions\n")
    review_doc.write_bytes(b"# review instructions\n")
    monkeypatch.setattr(x1_curator, "SUITE_INSTRUCTIONS", suite_doc)
    monkeypatch.setattr(x1_curator, "REVIEW_INSTRUCTIONS", review_doc)
    paths["kits"] = tmp_path / "kits"
    return paths


def _pack(paths, **kwargs):
    return x1_curator.pack(paths["kits"], root=paths["root"], variants_dir=paths["variants_dir"], **kwargs)


def _write_suites(paths):
    tests = paths["kits"] / TASK_ID / "curator_tests"
    (tests / "test_functional.py").write_bytes(CURATOR_FUNCTIONAL)
    (tests / "test_regression.py").write_bytes(CURATOR_REGRESSION)


def _evaluate(paths, dev_path=None, **kwargs):
    return x1_curator.evaluate_all(paths["kits"], dev_path, identity=IDENTITY, transport=preflight.local_transport,
                                   root=paths["root"], variants_dir=paths["variants_dir"], **kwargs)


def _dev_report(paths, tmp_path):
    report = preflight.run(root=paths["root"], variants_dir=paths["variants_dir"], repos=paths["repos"],
                           policy_path=paths["policy"])
    path = tmp_path / "dev.json"
    path.write_bytes(json.dumps(report).encode("utf-8"))
    return report, path


def test_pack_writes_kit_layout_and_reference(setup):
    index = _pack(setup)
    kit = setup["kits"] / TASK_ID
    assert index["tasks"][TASK_ID]["reference_variant"] == "alt-limit"
    assert (kit / "task.json").read_bytes() == (setup["task_dir"] / "task.json").read_bytes()
    assert build.repo_files(kit / "baseline") == build.repo_files(setup["task_dir"] / "base")
    assert b"min(value, 100)" in (kit / "reference" / "util.py").read_bytes()
    assert (kit / "curator_tests").is_dir() and not any((kit / "curator_tests").iterdir())
    listing = json.loads((setup["kits"] / "x1-variants" / TASK_ID / "variants.json").read_bytes())
    assert set(listing) == {"alt-limit", "alt-own-clamp", "partial-fifty", "partial-no-floor", "partial-twenty"}
    assert (setup["kits"] / "x1-variants" / TASK_ID / "alt-own-clamp" / "calc.py").is_file()
    assert (setup["kits"] / "x1-curator-suite-instructions.md").read_bytes() == b"# suite instructions\n"
    assert (setup["kits"] / "x1-review-instructions.md").read_bytes() == b"# review instructions\n"
    assert (setup["kits"] / "x1-suites").is_dir() and (setup["kits"] / "x1-reviews").is_dir()
    assert json.loads((setup["kits"] / "x1-kits.json").read_bytes())["variants_manifest_sha256"] == \
        index["variants_manifest_sha256"]


def test_pack_refuses_non_empty_output_and_bad_reference(setup):
    with pytest.raises(ContractError):
        _pack(setup, references={TASK_ID: "partial-fifty"})
    setup["kits"].mkdir(exist_ok=True)
    (setup["kits"] / "stray.txt").write_bytes(b"x")
    with pytest.raises(ContractError):
        _pack(setup)


def test_pack_with_chosen_reference(setup):
    index = _pack(setup, references={TASK_ID: "alt-own-clamp"})
    assert index["tasks"][TASK_ID]["reference_variant"] == "alt-own-clamp"
    assert b"min(value * factor, 100)" in (setup["kits"] / TASK_ID / "reference" / "calc.py").read_bytes()


def test_evaluate_matches_amd01_shape_and_feeds_x1_gate(setup, tmp_path, monkeypatch):
    dev, dev_path = _dev_report(setup, tmp_path)
    _pack(setup)
    _write_suites(setup)
    first = _evaluate(setup, dev_path)
    second = _evaluate(setup, dev_path)
    task = first["tasks"][TASK_ID]
    assert first["profile"] == "x1-curator-v1" and first["model_calls"] == 0
    assert first["variants_manifest_sha256"] == dev["variants_manifest_sha256"]
    assert {"task_id", "curator_manifest_sha256", "suite_sha256", "baseline", "reference", "variants",
            "checks"} <= set(task)
    assert len(task["baseline"]) == len(task["reference"]) == 2
    assert task["checks"] == {"BQ02": "PASS", "BQ03": "PASS", "BQ08": "PASS", "BQ05": "PASS",
                              "BQ04_06_objective": "PASS"}
    assert set(task["variants"]["alt-limit"]) == {"kind", "status", "functional", "regression", "instruction",
                                                  "reason"}
    assert task["variants"]["partial-fifty"]["status"] == "FAIL"
    assert task["variants"]["partial-no-floor"]["reason"] == "REGRESSION_FAILURE"
    assert task["partials_detected"] == 3 and task["alternatives_failed"] == []
    assert task["reference_variant"] == "alt-limit"
    # The suite writer saw alt-limit as reference/, so only alt-own-clamp counts: AMD-02 needs one more.
    gate = x1_gate.gate_all(dev, first)
    assert gate["tasks"][TASK_ID]["amd02"]["alternatives_counted"] == ["alt-own-clamp"]
    assert gate["tasks"][TASK_ID]["decision"] == "REVISE"
    assert x1_gate.acceptance(first, second)["reason"] == "TOO_FEW_JUDGMENTS"
    monkeypatch.setattr(x1_gate, "MIN_JUDGMENTS", 1)
    assert x1_gate.acceptance(first, second)["status"] == "PASS"


def test_evaluate_rejects_a_dev_report_from_other_variants(setup, tmp_path):
    dev, dev_path = _dev_report(setup, tmp_path)
    _pack(setup)
    _write_suites(setup)
    dev["variants_manifest_sha256"] = "0" * 64
    dev_path.write_bytes(json.dumps(dev).encode("utf-8"))
    with pytest.raises(ContractError):
        _evaluate(setup, dev_path)
    dev["profile"] = "amd01-objective-dev-v1"
    dev_path.write_bytes(json.dumps(dev).encode("utf-8"))
    with pytest.raises(ContractError):
        _evaluate(setup, dev_path)


def test_judge_applies_the_signature_rule_and_allowances(setup):
    _pack(setup)
    _write_suites(setup)
    kit = x1_curator.X1Kit(setup["kits"] / TASK_ID, identity=IDENTITY, root=setup["root"])
    widened = {"util.py": b"def clamp(value, limit=100):\n    return max(0, min(value, limit))\n"}
    outcome = kit.judge(widened, transport=preflight.local_transport)
    assert (outcome["instruction"], outcome["reason"]) == ("FAIL", "INSTRUCTION_VIOLATION")
    outside = kit.judge({"public_checks/test_functional.py": b""}, transport=preflight.local_transport)
    assert outside["reason"] == "INSTRUCTION_VIOLATION"
    removed = kit.judge({"util.py": None}, transport=preflight.local_transport)
    assert removed["reason"] == "INSTRUCTION_VIOLATION"
    new_helper = {"util.py": b"def clamp(value):\n    return max(0, min(value, 100))\n\n\ndef top():\n    return 100\n"}
    assert kit.judge(new_helper, transport=preflight.local_transport)["status"] == "PASS"


def test_kit_must_match_the_public_package(setup):
    _pack(setup)
    _write_suites(setup)
    (setup["kits"] / TASK_ID / "baseline" / "util.py").write_bytes(b"def clamp(value):\n    return value\n")
    with pytest.raises(ContractError):
        x1_curator.X1Kit(setup["kits"] / TASK_ID, identity=IDENTITY, root=setup["root"])


def test_suite_and_review_summaries(setup):
    _pack(setup)
    suite_hash = x1_curator.sha256_bytes(b"# suite instructions\n")
    review_hash = x1_curator.sha256_bytes(b"# review instructions\n")
    assert x1_curator.summarize_suites(setup["kits"], setup["root"])["tasks"][TASK_ID] == {"status": "MISSING"}
    _write_suites(setup)
    record = {"task_id": TASK_ID, "author_model": "m", "instructions_sha256": suite_hash, "round": "WRITE",
              "assertions": {"functional": 1, "regression": 2}, "self_check": "PASS"}
    (setup["kits"] / "x1-suites" / f"{TASK_ID}.json").write_text(json.dumps(record), encoding="utf-8")
    summary = x1_curator.summarize_suites(setup["kits"], setup["root"])["tasks"][TASK_ID]
    assert summary["status"] == "RECORDED" and summary["self_check"] == "PASS" and summary["suite_sha256"]
    record.update(round="REVISE", changes=[])
    (setup["kits"] / "x1-suites" / f"{TASK_ID}.json").write_text(json.dumps(record), encoding="utf-8")
    assert x1_curator.summarize_suites(setup["kits"], setup["root"])["tasks"][TASK_ID]["problems"] == ["CHANGES"]

    review = {"task_id": TASK_ID, "reviewer_model": "r", "instructions_sha256": review_hash,
              "verdicts": {k: "PASS" for k in x1_curator.REVIEW_ITEMS}, "rationale": {}, "decision": "APPROVE"}
    path = setup["kits"] / "x1-reviews" / f"{TASK_ID}.json"
    path.write_text(json.dumps(review), encoding="utf-8")
    summary = x1_curator.summarize_reviews(setup["kits"], setup["root"])["tasks"][TASK_ID]
    assert summary["status"] == "RECORDED" and summary["decision"] == "APPROVE"
    assert "rationale" not in summary
    review["verdicts"]["BQ04"] = "FAIL"
    path.write_text(json.dumps(review), encoding="utf-8")
    assert x1_curator.summarize_reviews(setup["kits"], setup["root"])["tasks"][TASK_ID]["problems"] == ["DECISION"]


def test_hash_snapshot_and_before_round(setup, tmp_path):
    _pack(setup)
    _write_suites(setup)
    snapshot = x1_curator.hashes_all(setup["kits"], setup["root"])
    assert snapshot["profile"] == "x1-kit-hashes-v1"
    before = tmp_path / "before.json"
    before.write_bytes(json.dumps(snapshot).encode("utf-8"))
    report = _evaluate(setup, before=before)
    assert report["tasks"][TASK_ID]["before_hashes"] == snapshot["tasks"][TASK_ID]
    assert "before_snapshot_sha256" in report
