"""DL-044 B1: track B public checks run on snapshots in a fresh network-free task container."""

import json
import os
from pathlib import Path
import subprocess
from time import monotonic
import uuid

import pytest

from aah.domain import CheckStatus, Condition, FixedRequirements, RepositoryRef, RunRequest, resolve_condition, sha256_bytes
from aah.runtime.container_checks import PytestCheck, _cases, container_checks
from aah.workspace.manager import WorkspaceManager
from aah.workspace.snapshot import read_base

from test_track_b_run import DOCKER

JUNIT = b"""<?xml version="1.0"?><testsuites><testsuite>
<testcase classname="tests.core.test_models" name="test_ok"/>
<testcase classname="tests.core.test_models" name="test_bad"><failure message="AssertionError: 1 != 2&#10;more" type="AssertionError">tests/core/test_models.py:3: in test_bad
    f()
/testbed/pkg/mod.py:2: in f
    assert 1 == 2
/usr/lib/python3/x.py:9: in g
E   AssertionError</failure></testcase>
<testcase classname="tests.core.test_models" name="test_skip"><skipped message="x"/></testcase>
</testsuite></testsuites>"""


def test_junit_cases_map_to_pass_fail_and_not_run():
    files = {"tests/core/test_models.py": b"a\nb\nc\n", "pkg/mod.py": b"x\ny\n"}
    cases = {c.test_id.rsplit("::", 1)[1]: c for c in _cases(JUNIT, "c1", files.get)}
    assert cases["test_ok"].status == CheckStatus.PASS
    assert cases["test_bad"].status == CheckStatus.FAIL and cases["test_bad"].error_type == "AssertionError"
    assert cases["test_bad"].message == "AssertionError: 1 != 2" and cases["test_bad"].fingerprint
    assert cases["test_bad"].frame == {"path": "pkg/mod.py", "line": 2}  # deepest frame inside the snapshot
    assert cases["test_skip"].status == CheckStatus.NOT_RUN
    assert _cases(b"  ") == ()


def test_unpinned_image_and_unknown_trusted_path_are_refused():
    from aah.domain import ContractError
    check = PytestCheck("c1", "P-REG", ("tests/x.py",), ("tests/x.py",))
    with pytest.raises(ContractError):
        container_checks("python:3.12", {}, [check], repo_id="r", base_commit="0" * 40)
    with pytest.raises(ContractError):
        container_checks("img@sha256:" + "0" * 64, {}, [check], repo_id="r", base_commit="0" * 40)


@DOCKER
def test_snapshot_checks_pass_fail_and_refuse_changed_public_tests(tmp_path):
    from aah.runtime.container_slot import export_source
    image = os.environ["AAH_TRACK_B_TASK_IMAGE"]
    source = tmp_path / "public" / "source"
    commit = export_source(image, source)
    base = read_base(source, commit)
    request = RunRequest(str(uuid.uuid4()), "track-b-p01", "track-b-check-test", RepositoryRef("p01", source, commit),
                         FixedRequirements("track-b-p01", "probe", sha256_bytes(b"probe"), "track-b", ("p01-core",)),
                         resolve_condition(Condition.A), "0" * 64, "research")
    manager = WorkspaceManager(source, tmp_path / "work", tmp_path / "artifacts", quiescence_check=lambda _: True)
    handle = manager.prepare(request)
    spec = PytestCheck("p01-core", "P-REG", ("tests/core",), ("tests/core/test_models.py",), timeout_ms=240_000)
    check, evidence = container_checks(image, base, [spec], repo_id="p01", base_commit=commit)
    observed = {}

    def run(label):
        snapshot = manager.snapshot(handle)
        result = check(snapshot, "p01-core", manager.artifact_root, deadline=monotonic() + 300, turn_id=None)
        observed[label] = {"status": result.status, "cases": len(result.test_cases), "warnings": result.warnings,
                           "frames": sorted({json.dumps(dict(c.frame)) for c in result.test_cases if c.frame})[:3],
                           "failed": sorted(c.test_id for c in result.test_cases if c.status == CheckStatus.FAIL)[:3]}
        return result

    baseline = run("baseline")
    module = handle.root / "sqllineage" / "core" / "models.py"
    original = module.read_bytes()
    module.write_bytes(original + b"\nraise RuntimeError('aah: broken on purpose')\n")
    broken = run("broken_source")
    module.write_bytes(original)
    test_file = handle.root / "tests" / "core" / "test_models.py"
    test_file.write_bytes(b"raise RuntimeError('aah: an agent edit must never run')\n")
    tampered = run("edited_public_test")
    test_file.unlink()
    removed = run("deleted_public_test")
    test_file.write_bytes(base["tests/core/test_models.py"].data)
    (handle.root / "README.md").unlink()
    deleted = run("deleted_other_file")
    print(json.dumps({"observed": observed, "environment_hash": evidence["environment_hash"]}, default=str))
    assert baseline.status == CheckStatus.PASS and baseline.source_class == "TRUSTED_RUNNER" and len(baseline.test_cases) >= 20
    assert broken.status == CheckStatus.FAIL and broken.test_cases
    assert any(c.frame and c.frame["path"] == "sqllineage/core/models.py" for c in broken.test_cases)
    for restored in (tampered, removed):  # the pinned public test runs; the edit is only recorded
        assert restored.status == CheckStatus.PASS and restored.warnings == ("PUBLIC_TEST_RESTORED",)
        assert len(restored.test_cases) == len(baseline.test_cases)
    assert deleted.status == CheckStatus.PASS
    assert subprocess.run(["docker", "ps", "-a", "-q", "--filter", "name=aah-check-"],
                          capture_output=True, text=True).stdout.strip() == ""
    assert manager.cleanup(handle).confirmed
