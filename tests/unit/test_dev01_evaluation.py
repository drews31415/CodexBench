from uuid import uuid4

import pytest

from aah.domain import canonical_json_bytes, sha256_bytes
from evaluation import dev01
from evaluation.runner import EvaluationRequest


def test_dev01_suite_requires_external_pinned_string_cases(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    monkeypatch.setattr(dev01, "ROOT", checkout)
    row = {"input": ["\talpha\t"], "expected": "alpha"}
    fixture = {"schema_version": "1.0", "task_id": "DEV-01", "functional": [row], "regression": [row]}
    pinned = canonical_json_bytes(fixture)
    suite = tmp_path / "suite.json"
    suite.write_bytes(pinned)
    assert dev01.suite_bundle(suite, sha256_bytes(pinned)) == fixture
    with pytest.raises(ValueError, match="digest"):
        dev01.suite_bundle(suite, "0" * 64)
    misplaced = checkout / "suite.json"
    misplaced.write_bytes(pinned)
    with pytest.raises(ValueError, match="separate"):
        dev01.suite_bundle(misplaced, sha256_bytes(pinned))
    invalid = canonical_json_bytes({**fixture, "functional": [{"input": [1], "expected": "alpha"}]})
    suite.write_bytes(invalid)
    with pytest.raises(ValueError, match="Invalid DEV-01 case"):
        dev01.suite_bundle(suite, sha256_bytes(invalid))


def test_dev01_missing_patch_never_reads_a_suite(tmp_path, monkeypatch):
    def unexpected(*args):
        pytest.fail("A suite was loaded without a frozen patch")

    monkeypatch.setattr(dev01, "suite_bundle", unexpected)
    request = EvaluationRequest(str(uuid4()), "DEV-01", "base", "0" * 64, None)
    result = dev01.evaluate(request, tmp_path, tmp_path / "missing.json", "0" * 64)
    assert result.status == "NOT_EVALUABLE" and result.error_code == "NO_EVALUABLE_PATCH"
