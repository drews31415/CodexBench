"""AMD-02 (DL-035): a failing alternative blocks inclusion; no review exemption."""

import pytest

from aah.domain import ContractError
from evaluation import amd02_gate as gate


def records(alternatives, partials=("FAIL", "PASS", "PASS")):
    """``alternatives``: (public_pass, private_status) pairs."""
    public, private = {}, {}
    for i, (passed, status) in enumerate(alternatives):
        public[f"alt-{i}"] = {"kind": "alternative", "public_pass": passed}
        private[f"alt-{i}"] = {"kind": "alternative", "status": status}
    for i, status in enumerate(partials):
        public[f"partial-{i}"] = {"kind": "partial", "public_pass": True}
        private[f"partial-{i}"] = {"kind": "partial", "status": status}
    return public, private


def test_all_alternatives_passing_is_an_admission_candidate():
    result = gate.bq04_06(*records([(True, "PASS"), (True, "PASS")]))
    assert result["status"] == "PASS" and gate.next_step(result, 0) == "ADMIT_CANDIDATE"


def test_s02_shape_fails_where_amd01_asked_for_review():
    """Two public-passing alternatives, one failing the private checks (AAH-S02 at inclusion)."""
    result = gate.bq04_06(*records([(True, "PASS"), (True, "FAIL")]))
    assert result["status"] == "FAIL" and result["reason"] == "ALTERNATIVE_FAILS_PRIVATE_CHECKS"
    assert result["public_pass_private_fail"] == ["alt-1"]
    assert gate.next_step(result, 0) == "REVISE" and gate.next_step(result, 1) == "HOLD"


def test_only_public_passing_alternatives_count():
    result = gate.bq04_06(*records([(True, "PASS"), (False, "FAIL")]))
    assert result["status"] == "FAIL" and result["reason"] == "TOO_FEW_ALTERNATIVES"
    assert result["alternatives_counted"] == ["alt-0"]


def test_unjudged_alternative_is_rerun_not_filled_in():
    result = gate.bq04_06(*records([(True, "PASS"), (True, "INFRA_ERROR")]))
    assert result["status"] == "INCOMPLETE" and gate.next_step(result, 0) == "RERUN"


def test_mismatched_records_and_limits_are_rejected():
    public, private = records([(True, "PASS"), (True, "PASS")])
    with pytest.raises(ContractError):
        gate.bq04_06(public, {k: v for k, v in private.items() if k != "alt-0"})
    with pytest.raises(ContractError):
        gate.bq04_06(public, {**private, "alt-0": {"kind": "partial", "status": "PASS"}})
    result = gate.bq04_06(public, private)
    with pytest.raises(ContractError):
        gate.next_step(result, 2)
    with pytest.raises(ContractError):
        gate.next_step({**result, "gate_version": "amd01"}, 0)
