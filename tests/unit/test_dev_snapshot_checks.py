from subprocess import TimeoutExpired
from time import monotonic

import pytest

from aah.domain import CheckStatus
from aah.workspace import WorkspaceManager
from benchmarks.followup.dev_candidates_preflight import bind
from benchmarks.followup.dev_snapshot_checks import public_runner
from benchmarks.smoke.docker_worker import CleanupUnconfirmed


def fixture_snapshot(tmp_path):
    identity = {"fixture": "identity"}
    request, _, files, _, _, _ = bind("DEV-07", identity)
    manager = WorkspaceManager(request.repository.source_path, tmp_path / "work", tmp_path / "artifacts")
    return identity, request, files, manager, manager.prepare(request)


def test_changed_public_test_is_rejected_before_docker(tmp_path):
    identity, request, files, manager, workspace = fixture_snapshot(tmp_path)
    test = next(path for path in files if path.startswith("tests/"))
    (workspace.root / test).write_bytes(files[test] + b"\n# edited test\n")

    def unexpected_transport(*args):
        pytest.fail("Edited public test reached Docker")

    check, _ = public_runner(request.task_id, identity=identity, transport=unexpected_transport)
    result = check(manager.snapshot(workspace), "DEV-07-P-FUNC", manager.artifact_root,
                   deadline=monotonic() + 5, turn_id=None)
    assert result.status == CheckStatus.NOT_RUN
    assert result.warnings == ("PUBLIC_TEST_CHANGED",)
    assert result.test_cases == ()


def test_worker_timeout_and_unconfirmed_cleanup_have_distinct_outcomes(tmp_path):
    identity, request, _, manager, workspace = fixture_snapshot(tmp_path)
    snapshot = manager.snapshot(workspace)

    def run_with(error):
        def failed_worker(*args):
            raise error

        check, _ = public_runner(request.task_id, identity=identity, transport=failed_worker)
        return check(snapshot, "DEV-07-P-FUNC", manager.artifact_root, deadline=monotonic() + 5, turn_id=None)

    result = run_with(TimeoutExpired("public fixture worker", 5))
    assert result.status == CheckStatus.TIMEOUT
    assert result.warnings == ("DEV_PUBLIC_WORKER_TIMEOUT",)
    assert result.exit_code is None
    with pytest.raises(CleanupUnconfirmed, match="fixture worker cleanup"):
        run_with(CleanupUnconfirmed("fixture worker cleanup"))
