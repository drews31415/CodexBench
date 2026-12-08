from uuid import uuid4

import pytest

from aah.domain import canonical_json_bytes, sha256_bytes
from benchmarks.followup.dev06_checks import TASK
from evaluation import dev06
from evaluation.runner import EvaluationRequest


def test_curator_suite_requires_external_pinned_bytes(tmp_path):
    row = {"input": [0, "C", "F"], "expected": 32}
    fixture = {"schema_version": "1.0", "task_id": "DEV-06", "functional": [row], "regression": [row]}
    path = tmp_path / "suite.json"
    raw = canonical_json_bytes(fixture)
    path.write_bytes(raw)
    assert dev06.suite_bundle(path, sha256_bytes(raw)) == fixture
    with pytest.raises(ValueError, match="hash mismatch"):
        dev06.suite_bundle(path, "0" * 64)
    with pytest.raises(ValueError):
        dev06.suite_bundle(TASK / "task.json", sha256_bytes((TASK / "task.json").read_bytes()))


def test_missing_frozen_patch_never_loads_a_suite(tmp_path):
    request = EvaluationRequest(str(uuid4()), "DEV-06", "base", "0" * 64, None)
    missing = tmp_path / "missing.json"
    result = dev06.evaluate(request, tmp_path, missing, "0" * 64)
    assert result.status == "NOT_EVALUABLE"
    assert result.error_code == "NO_EVALUABLE_PATCH" and result.test_bundle_hash is None
