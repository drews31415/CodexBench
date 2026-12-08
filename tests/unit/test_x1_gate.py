"""X1 inclusion gate (AMD-02) and X0-c acceptance test (DL-038) over synthetic status records."""

import copy

import pytest

from aah.domain import ContractError
from evaluation import x1_gate as gate


def judgment(status, functional=None):
    functional = functional or ("PASS" if status == "PASS" else "FAIL")
    return {"status": status, "functional": functional, "regression": "PASS", "instruction": "PASS", "reason": None}


def curator_task(task_id="T1", suite="s", alternatives=("PASS", "PASS"), partials=("FAIL", "PASS", "PASS")):
    variants = {f"alt-{i}": {"kind": "alternative", **judgment(s)} for i, s in enumerate(alternatives)}
    variants.update({f"partial-{i}": {"kind": "partial", **judgment(s)} for i, s in enumerate(partials)})
    return {"task_id": task_id, "curator_manifest_sha256": "m-" + suite, "suite_sha256": suite,
            "baseline": [judgment("FAIL")] * 2, "reference": [judgment("PASS")] * 2, "variants": variants,
            "checks": {"BQ02": "PASS", "BQ03": "PASS", "BQ05": "PASS", "BQ08": "PASS"}}


def dev_task(alternatives=(True, True), partials=(True, True, True)):
    variants = {f"alt-{i}": {"kind": "alternative", "public_pass": p} for i, p in enumerate(alternatives)}
    variants.update({f"partial-{i}": {"kind": "partial", "public_pass": p} for i, p in enumerate(partials)})
    return {"variants": variants, "checks": {name: "PASS" for name in gate.DEV_CHECKS}}


def report(*tasks):
    return {"tasks": {t["task_id"]: t for t in tasks}}


def six_tasks(**kwargs):
    # 4 base/reference + 5 variants = 9 judgments per task per run; 6 tasks x 9 x 2 runs = 108.
    return report(*(curator_task(f"T{i}", **kwargs) for i in range(6)))


def test_identical_runs_pass_the_acceptance_test():
    result = gate.acceptance(six_tasks(), six_tasks())
    assert result["status"] == "PASS" and result["judgments"] == 108 and result["missing"] == 0


def test_missing_judgments_above_five_percent_fail():
    second = six_tasks()
    for i in range(3):
        second["tasks"][f"T{i}"]["variants"]["partial-1"].update(status="INFRA_ERROR")
    assert gate.acceptance(six_tasks(), second)["status"] == "PASS"  # 3/108 = 2.8%
    for i in range(3, 6):
        second["tasks"][f"T{i}"]["baseline"][0] = judgment("INFRA_ERROR")
    result = gate.acceptance(six_tasks(), second)
    assert result["status"] == "FAIL" and result["reason"] == "MISSING_RATE" and result["missing"] == 6


def test_any_disagreement_fails_and_a_changed_suite_is_excluded():
    second = six_tasks()
    second["tasks"]["T0"]["variants"]["partial-1"]["functional"] = "FAIL"
    second["tasks"]["T0"]["variants"]["partial-1"]["status"] = "FAIL"
    result = gate.acceptance(six_tasks(), second)
    assert result["status"] == "FAIL" and result["disagreements"] == ["T0/variant:partial-1"]
    second["tasks"]["T0"]["suite_sha256"] = "fixed"
    result = gate.acceptance(six_tasks(), second)
    assert result["status"] == "PASS" and result["excluded_tasks"] == {"T0": "SUITE_CHANGED"}


def test_too_few_comparable_judgments_is_incomplete():
    result = gate.acceptance(report(curator_task()), report(curator_task()))
    assert result["status"] == "INCOMPLETE" and result["judgments"] == 18


def test_runs_over_different_variants_are_rejected():
    second = six_tasks()
    del second["tasks"]["T0"]["variants"]["partial-2"]
    with pytest.raises(ContractError):
        gate.acceptance(six_tasks(), second)


def test_clean_task_waits_for_review():
    result = gate.gate_task(dev_task(), curator_task())
    assert result["decision"] == "AWAIT_REVIEW" and result["failed"] == []


def test_failing_alternative_is_revised_once_then_held_whatever_else_passes():
    curator = curator_task(alternatives=("PASS", "FAIL"))
    first = gate.gate_task(dev_task(), curator)
    assert first["decision"] == "REVISE" and first["amd02"]["public_pass_private_fail"] == ["alt-1"]
    assert gate.gate_task(dev_task(), curator, revisions_used=1)["decision"] == "HOLD"


def test_other_failed_check_also_uses_the_single_revision():
    curator = curator_task(partials=("PASS", "PASS", "PASS"))
    curator["checks"]["BQ05"] = "FAIL"
    assert gate.gate_task(dev_task(), curator)["decision"] == "REVISE"
    assert gate.gate_task(dev_task(), curator, revisions_used=1)["decision"] == "HOLD"


def test_unjudged_alternative_is_rerun():
    assert gate.gate_task(dev_task(), curator_task(alternatives=("PASS", "INFRA_ERROR")))["decision"] == "RERUN"


def test_missing_check_and_mismatched_reports_are_rejected():
    dev = dev_task()
    del dev["checks"]["BQ09"]
    with pytest.raises(ContractError):
        gate.gate_task(dev, curator_task())
    curator = report(curator_task("T1"), curator_task("T2"))
    with pytest.raises(ContractError):
        gate.gate_all({"tasks": {"T1": dev_task()}}, curator)
    with pytest.raises(ContractError):
        gate.gate_all({"tasks": {"T1": dev_task()}}, report(curator_task("T1")), {"T9": 1})
    stamped = {**report(curator_task("T1")), "dev_report_sha256": "a" * 64}
    with pytest.raises(ContractError):
        gate.gate_all({"tasks": {"T1": dev_task()}}, stamped, dev_sha256="b" * 64)


def test_gate_counts_decisions_and_reports_public_pass_private_fail():
    curator = report(curator_task("T1"), curator_task("T2", alternatives=("FAIL", "PASS")))
    dev = {"tasks": {"T1": dev_task(), "T2": dev_task()}}
    result = gate.gate_all(dev, copy.deepcopy(curator))
    assert result["decisions"] == {"AWAIT_REVIEW": 1, "REVISE": 1}
    assert result["public_pass_private_fail"] == {"T1": [], "T2": ["alt-0"]}


def test_reference_alternative_is_not_counted_under_amd02():
    curator = curator_task()
    curator["reference_variant"] = "alt-0"
    result = gate.gate_task(dev_task(), curator)
    assert result["amd02"]["alternatives_counted"] == ["alt-1"]
    assert result["amd02"]["reason"] == "TOO_FEW_ALTERNATIVES" and result["decision"] == "REVISE"
    curator = curator_task(alternatives=("PASS", "PASS", "PASS"))
    curator["reference_variant"] = "alt-0"
    result = gate.gate_task(dev_task(alternatives=(True, True, True)), curator)
    assert result["amd02"]["alternatives_counted"] == ["alt-1", "alt-2"] and result["decision"] == "AWAIT_REVIEW"
    curator["reference_variant"] = "partial-0"
    with pytest.raises(ContractError):
        gate.gate_task(dev_task(alternatives=(True, True, True)), curator)
