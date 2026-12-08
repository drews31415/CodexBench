from hashlib import sha256
import io
import json
from subprocess import CompletedProcess, TimeoutExpired
import tarfile

import pytest

from benchmarks.swe_live_preflight import REGISTRY, parse_test_summary, registered_inputs, verified_failure_frames
from benchmarks import swe_live_preflight


def test_summary_preserves_parameter_id_and_ignores_unregistered_tests():
    stdout = """PASSED tests/test_public.py::printed_by_a_test
================ short test summary info ================
PASSED tests/test_public.py::test_passes
FAILED tests/test_public.py::TestTask::test_fails[first - second] - AssertionError: expected [1]
FAILED tests/test_other.py::test_unregistered
"""
    assert parse_test_summary(stdout, {"tests/test_public.py"}) == {
        "FAILED": ["tests/test_public.py::TestTask::test_fails[first - second]"],
        "PASSED": ["tests/test_public.py::test_passes"],
    }
    assert parse_test_summary(stdout, {"tests/test_public.py::TestTask::test_fails"}) == {
        "FAILED": ["tests/test_public.py::TestTask::test_fails[first - second]"],
        "PASSED": [],
    }


def test_summary_preserves_missing_observation():
    assert parse_test_summary("FAILED tests/test_public.py::printed_by_a_test", {"tests/test_public.py"}) == {
        "FAILED": [], "PASSED": [],
    }


def test_registered_check_cannot_add_pytest_options():
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    for candidate in registry["candidates"]:
        registered_inputs(candidate)
    candidate = registry["candidates"][0]
    candidate["public_check_argv"].append("--override-ini=addopts=-x")
    with pytest.raises(ValueError, match="registered baseline test files"):
        registered_inputs(candidate)


def test_test_id_with_teardown_error_is_observed_once():
    stdout = """================ short test summary info ================
PASSED tests/test_public.py::test_both
ERROR tests/test_public.py::test_both - RuntimeError: teardown failed
ERROR tests/test_collection.py - ImportError: missing dependency
"""
    assert parse_test_summary(stdout, {"tests/test_public.py", "tests/test_collection.py"}) == {
        "FAILED": ["tests/test_public.py::test_both"], "PASSED": [],
    }


def test_frames_are_bound_to_the_archived_file_content_and_line():
    source = b"def calculate():\n    return 0\n"
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        member = tarfile.TarInfo("app.py")
        member.size = len(source)
        archive.addfile(member, io.BytesIO(source))
    frame = {"path": "app.py", "line": 2, "sha256": sha256(source).hexdigest()}
    first = "tests/test_public.py::test_first"
    missing = "tests/test_public.py::test_missing"
    records = [{"test_id": first, "phase": "call", "error_type": "AssertionError", "frames": [
        frame, dict(frame, sha256="0" * 64), dict(frame, line=3), dict(frame, path="../app.py"),
    ]}]
    assert verified_failure_frames(records, [first, missing], buffer.getvalue()) == {
        first: [{"phase": "call", "error_type": "AssertionError", "frames": [frame]}], missing: None,
    }


def test_start_timeout_removes_the_known_container(monkeypatch):
    commands = []
    cid = "1" * 64

    def docker(*args, **kwargs):
        commands.append(args)
        if args[1] == "create":
            return CompletedProcess(args, 0, cid.encode(), b"")
        if args[1] == "start":
            assert args[-1] == cid and kwargs["input_data"] == b"fixture"
            raise TimeoutExpired(args, 120)
        return CompletedProcess(args, 0, b"", b"")

    monkeypatch.setattr(swe_live_preflight, "docker", docker)
    with pytest.raises(TimeoutExpired):
        swe_live_preflight.run_container("image", "/bin/true", (), input_data=b"fixture")
    assert commands[2] == ("container", "rm", "-f", cid)
    assert commands[3][:2] == ("container", "ls")


@pytest.mark.parametrize(("target", "nested", "error"), [
    ("icon.svg", False, None),
    ("../icon.svg", False, "sibling file"),
    ("missing.svg", False, "not a regular file"),
    ("icon.svg", True, "nested under a symlink"),
])
def test_archive_only_accepts_symlinks_to_regular_sibling_files(target, nested, error):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        member = tarfile.TarInfo("images/alias.svg")
        member.type = tarfile.SYMTYPE
        member.linkname = target
        archive.addfile(member)
        archive.addfile(tarfile.TarInfo("images/icon.svg"))
        if nested:
            archive.addfile(tarfile.TarInfo("images/alias.svg/child"))
    if error:
        with pytest.raises(ValueError, match=error):
            swe_live_preflight.verify_archive(buffer.getvalue(), {})
    else:
        swe_live_preflight.verify_archive(buffer.getvalue(), {})
