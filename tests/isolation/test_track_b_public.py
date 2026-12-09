"""DL-044 B2: the curator's public tests become a deterministic public base commit, identical on the
host source and in the task container, and drive the repro (fails at base) and regression checks."""

import json
import os
from pathlib import Path
import subprocess
from time import monotonic
import uuid

import pytest

from aah.domain import CheckStatus, Condition, FixedRequirements, RepositoryRef, RunRequest, resolve_condition, sha256_bytes
from aah.runtime.container_checks import container_checks
from aah.runtime.container_exec import ContainerPlan
from aah.runtime.container_overlay import OverlayError, host_overlay
from aah.runtime.container_run import ContainerRun
from aah.workspace.manager import WorkspaceManager
from aah.workspace.snapshot import read_base
from benchmarks.track_b import public

from test_track_b_run import DOCKER


def test_all_curator_records_bind_to_the_registry():
    tasks = [public.load(c) for c in public.candidate_ids()]
    assert [t.candidate_id for t in tasks] == [f"SWELIVE-P0{i}" for i in (1, 3, 4, 5, 6, 7, 8, 9)]
    assert set(public.EXCLUDED) == {"SWELIVE-P02"}
    assert {t.source for t in tasks} == {"ISSUE_REPRO", "F2P_PROMOTED"}
    for task in tasks:
        repro, regression = task.checks
        assert repro.kind == "P-FUNC" and regression.kind == "P-REG" and list(task.overlay) == list(repro.selectors)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def test_host_overlay_is_deterministic_and_never_overwrites(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "a.py").write_text("x = 1\n")
    git(repo, "add", "a.py")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
    base = git(repo, "rev-parse", "HEAD")
    files = {"tests/new/test_x.py": b"def test_x():\n    assert True\n"}
    (same, first), (_, second) = host_overlay(repo, base, files), host_overlay(repo, base, files)
    assert same == base and first == second != base and git(repo, "rev-parse", f"{first}^") == base
    assert git(repo, "show", f"{first}:tests/new/test_x.py") == "def test_x():\n    assert True"
    with pytest.raises(OverlayError):
        host_overlay(repo, base, {"a.py": b"y = 2\n"})
    with pytest.raises(OverlayError):
        host_overlay(repo, base, {"../escape.py": b""})
    environment, public_commit = host_overlay(repo, base, files, {"a.py": b"x = 2\n"})
    assert git(repo, "rev-parse", f"{environment}^") == base and git(repo, "rev-parse", f"{public_commit}^") == environment
    assert git(repo, "show", f"{public_commit}:a.py") == "x = 2"
    with pytest.raises(OverlayError):  # environment files must already be tracked
        host_overlay(repo, base, files, {"b.py": b""})


def image_present(image):
    return subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode == 0


@DOCKER
@pytest.mark.parametrize("candidate_id", public.candidate_ids())
def test_public_base_matches_and_repro_fails_while_regression_passes(tmp_path, candidate_id):
    from aah.runtime.container_slot import export_source
    task = public.load(candidate_id)
    if not image_present(task.image):
        pytest.skip(f"{task.image} is not pulled")
    source = tmp_path / "public" / "source"
    upstream = export_source(task.image, source)
    assert upstream == task.upstream_base
    found = public.environment(task)
    environment, commit = host_overlay(source, upstream, task.overlay, found)
    plan = ContainerPlan(f"t{uuid.uuid4().hex[:10]}", task.image, "python:3.12-slim",
                         Path(os.environ["AAH_CODEX_LINUX_BIN"]))
    with ContainerRun(plan, overlay=(upstream, task.overlay, found)) as run:
        container_commit = run.base_commit
        confirmed = run.close()
    assert container_commit == commit and confirmed

    base, image_base = read_base(source, commit), read_base(source, environment)
    request = RunRequest(str(uuid.uuid4()), task.candidate_id, "track-b-public-test", RepositoryRef(candidate_id.lower(), source, commit),
                         FixedRequirements(task.candidate_id, "probe", sha256_bytes(b"probe"), "track-b",
                                           tuple(c.check_id for c in task.checks)),
                         resolve_condition(Condition.A), "0" * 64, "research")
    manager = WorkspaceManager(source, tmp_path / "work", tmp_path / "artifacts", quiescence_check=lambda _: True)
    handle = manager.prepare(request)
    check, _ = container_checks(task.image, base, task.checks, repo_id=candidate_id.lower(), base_commit=commit, image_base=image_base)
    snapshot = manager.snapshot(handle)
    results = {c.check_id: check(snapshot, c.check_id, manager.artifact_root, deadline=monotonic() + 900, turn_id=None)
               for c in task.checks}
    repro, regression = results[f"{task.candidate_id}-repro"], results[f"{task.candidate_id}-regression"]
    print(json.dumps({k: {"status": v.status, "cases": len(v.test_cases), "warnings": v.warnings,
                          "failed": sum(c.status == CheckStatus.FAIL for c in v.test_cases)} for k, v in results.items()}))
    assert repro.status == CheckStatus.FAIL and repro.test_cases  # the public failure B2 was made for
    assert regression.status == CheckStatus.PASS and regression.test_cases
    assert manager.cleanup(handle).confirmed


def test_allowed_paths_rule_excludes_tests():
    for path in ("conans/test/x.py", "sqllineage/tests/a.py", "pkg/test_a.py", "pkg/a_test.py", "pkg/conftest.py"):
        assert public.is_test(path)
    for path in ("sqllineage/core/parser.py", "conan/api/model.py", "sphinx/testing_util.py"):
        assert not public.is_test(path)


def test_issue_export_must_match_its_record(tmp_path, monkeypatch):
    import hashlib
    monkeypatch.setattr(public, "PUBLIC", tmp_path)
    text = "Title\n\nBody with ünïcode\n"
    good = {"candidate_id": "SWELIVE-P01", "dataset_revision": public.DATASET_REVISION, "problem_statement": text,
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
    path = tmp_path / "SWELIVE-P01.issue.json"
    with pytest.raises(public.ContractError):
        public.issue("SWELIVE-P01")  # missing
    path.write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
    assert public.issue("SWELIVE-P01") == text
    for bad in ({**good, "sha256": "0" * 64}, {**good, "patch": "x"}, {**good, "dataset_revision": "x"}):
        path.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(public.ContractError):
            public.issue("SWELIVE-P01")


def test_code_mode_host_is_mounted_in_the_client_only(tmp_path):
    from aah.runtime.container_exec import CODE_MODE_HOST
    host = tmp_path / "codex-code-mode-host"
    plan = ContainerPlan("tcm", "img@sha256:" + "0" * 64, "client", tmp_path / "codex", code_mode_host=host)
    assert f"{host}:{CODE_MODE_HOST}:ro" in plan.client_argv(("true",))
    assert not any(CODE_MODE_HOST in arg for arg in plan.executor_argv())
    from aah.runtime.container_exec import RIPGREP
    rg = tmp_path / "rg"
    plan = ContainerPlan("tcm", "img@sha256:" + "0" * 64, "client", tmp_path / "codex", ripgrep=rg)
    assert f"{rg}:{RIPGREP}:ro" in plan.executor_argv() and not any(RIPGREP in a for a in plan.client_argv(("true",)))


def test_agent_error_events_are_reported(tmp_path):
    from benchmarks.track_b.dev_live import agent_errors
    (tmp_path / "restricted").mkdir()
    (tmp_path / "restricted" / "a.json").write_text(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}}))
    assert agent_errors(tmp_path) == []
    (tmp_path / "restricted" / "b.json").write_text(json.dumps({"type": "item.completed", "item": {"type": "error", "message": "host missing"}}))
    assert agent_errors(tmp_path) == ["host missing"]
