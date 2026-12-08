import json
from pathlib import Path
import subprocess
import sys
from time import monotonic
from uuid import uuid4

import pytest

from aah.domain import Condition, ContractError, FixedRequirements, RepositoryRef, RunRequest, resolve_condition, sha256_bytes
from aah.workspace import WorkspaceManager, export_revision
from benchmarks.followup import dev06_checks, dev06_worker


@pytest.fixture
def workspace(tmp_path):
    base = dev06_checks.TASK / "base"
    task = json.loads((base.parent / "task.json").read_bytes())
    instructions = task["mandatory_text"]
    fixed = FixedRequirements(task["task"], instructions, sha256_bytes(instructions.encode()), "public-copy-only",
                              ("DEV-06-P-FUNC", "DEV-06-P-REG"))
    request = RunRequest(str(uuid4()), "DEV-06", None, RepositoryRef("DEV-06", base, export_revision(base)), fixed,
                         resolve_condition(Condition.B), sha256_bytes(b"fixture"), "user")
    manager = WorkspaceManager(base, tmp_path / "work", tmp_path / "artifacts", quiescence_check=lambda _: True)
    handle = manager.prepare(request)
    try:
        yield manager, handle
    finally:
        assert manager.cleanup(handle).confirmed


@pytest.mark.parametrize("source_v2", [False, True])
def test_public_comparison_reads_only_pinned_module_paths(workspace, source_v2):
    manager, handle = workspace

    def observe(script, flags, payload, deadline):
        request = json.loads(payload)
        assert request.keys() == {"sources", "inputs"}
        assert request["sources"].keys() == {"temperature.py", "unit_factors.py"}
        assert len(request["inputs"]) == 2
        return subprocess.run([sys.executable, *flags, "-c", script.decode("utf-8")], input=payload,
                              capture_output=True, timeout=min(deadline - monotonic(), 4))

    (handle.root / "tests/test_unit_names.py").write_text("raise AssertionError('untrusted test')\n", encoding="utf-8")
    (handle.root / "extra.py").write_text("raise AssertionError('untrusted module')\n", encoding="utf-8")
    snapshot = manager.snapshot(handle)
    source = dev06_checks.load_public_source(source_v2=source_v2)
    check = dev06_checks.public_runner(transport=observe, identity={"test": True}, source_v2=source_v2,
                                       draft_sha256=source.draft_sha256)
    failed, passed = [check(snapshot, key, manager.artifact_root, deadline=monotonic() + 10, turn_id="fixture")
                      for key in ("DEV-06-P-FUNC", "DEV-06-P-REG")]
    assert (failed.status, passed.status) == ("FAIL", "PASS")
    assert failed.test_cases[0].frame == {"path": "unit_factors.py", "line": 9,
                                         "sha256": sha256_bytes((handle.root / "unit_factors.py").read_bytes())}


def test_v2_public_runner_rejects_v1_draft_binding():
    before = dev06_checks.load_public_source()
    after = dev06_checks.load_public_source(source_v2=True)
    assert before.task["public_checks"] == after.task["public_checks"]
    assert before.revision == after.revision
    assert before.task_sha256 != after.task_sha256
    with pytest.raises(ContractError, match="public runner draft differs"):
        dev06_checks.public_runner(identity={"test": True}, source_v2=True, draft_sha256=before.draft_sha256)


def test_unsupported_candidate_is_unobserved(workspace):
    manager, handle = workspace

    def unsupported(*_):
        return subprocess.CompletedProcess([], 2, b"", b"")

    check = dev06_checks.public_runner(transport=unsupported, identity={"test": True})
    result = check(manager.snapshot(handle), "DEV-06-P-FUNC", manager.artifact_root,
                   deadline=monotonic() + 10, turn_id="fixture")
    assert result.status == "NOT_RUN" and result.test_cases == ()
    assert result.source_class == "UNVERIFIED_OBSERVATION"


def test_worker_import_is_limited_to_the_declared_helper():
    source = (Path(dev06_checks.TASK) / "base/temperature.py").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="declared helper"):
        dev06_worker.candidate_tree("temperature.py", source.replace("from unit_factors import scale_and_offset",
                                                                    "from decimal import Decimal"))
