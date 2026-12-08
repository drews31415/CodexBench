import pytest

from aah.domain import CheckStatus, sha256_bytes
from benchmarks.followup.dev_candidates_preflight import bind, case_result
from benchmarks.smoke import docker_worker


def test_unreviewed_source_cannot_reach_fixture_worker(monkeypatch):
    def unexpected_worker(*args, **kwargs):
        pytest.fail("The fixture worker received an unreviewed snapshot")

    monkeypatch.setattr(docker_worker, "run", unexpected_worker)
    _, _, files, _, observe, _ = bind("DEV-08", {"fixture": "identity"})
    edited = {**files, "layout.py": files["layout.py"] + b"\n# unreviewed edit\n"}

    with pytest.raises(ValueError, match="defined public control snapshots"):
        observe(edited, ("P-FUNC",), 100)


def test_mismatched_frame_hash_is_kept_as_an_unlocated_failure():
    files = {"layout_schema.py": b"raise ValueError\n"}
    observation = {
        "error_type": "ValueError",
        "frames": [{"path": "layout_schema.py", "line": 1, "sha256": "a" * 64}],
    }
    test_id = "tests/test_layout.py::test_v1_migrates_empty_missing_and_populated_panels"

    unverified = case_result(test_id, observation, files, ("layout_schema.py",))
    observation["frames"][0]["sha256"] = sha256_bytes(files["layout_schema.py"])
    verified = case_result(test_id, observation, files, ("layout_schema.py",))

    assert unverified.status == verified.status == CheckStatus.FAIL
    assert unverified.frame is None and unverified.fingerprint is None
    assert verified.frame["path"] == "layout_schema.py" and verified.fingerprint
