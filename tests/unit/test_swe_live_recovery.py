import pytest

from aah.domain import CheckStatus, sha256_bytes
from benchmarks.smoke import swe_live_recovery as recovery


def receipt(frame):
    failed, passed = recovery.CASES
    return {"status": "PUBLIC_TESTS_OBSERVED", "pytest_returncode": 1,
            "passed_test_ids": [passed], "failed_test_ids": [failed],
            "failure_observations": {failed: [{"phase": "call", "error_type": "AssertionError", "frames": [frame]}]}}


def test_synthetic_receipt_requires_source_version_and_line():
    files = {recovery.CODE: recovery.WRONG, recovery.TEST: recovery.TEST_SOURCE}
    frame = {"path": recovery.CODE, "line": recovery.FAILURE_LINE, "sha256": sha256_bytes(recovery.WRONG)}
    failed, passed = recovery.observed_cases(receipt(frame), files)
    assert failed.frame == {"path": recovery.CODE, "line": recovery.FAILURE_LINE} and failed.fingerprint
    assert passed.status == CheckStatus.PASS and passed.frame is None

    for stale in (dict(frame, sha256=sha256_bytes(recovery.RIGHT)), dict(frame, line=9), dict(frame, path="../calculator.py")):
        unlocated, _ = recovery.observed_cases(receipt(stale), files)
        assert unlocated.status == CheckStatus.FAIL and unlocated.frame is None and unlocated.fingerprint is None


def test_incomplete_case_set_cannot_become_a_check_receipt():
    report = receipt({})
    report["passed_test_ids"].clear()
    with pytest.raises(ValueError, match="Incomplete"):
        recovery.observed_cases(report, {})
