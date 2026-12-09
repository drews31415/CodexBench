"""DL-044: the curator-side track B evaluator on a synthetic kit (made-up hidden tests and gold patch,
no dataset content). Calibration keeps only tests that behave as required; a correct submission
passes, a wrong one fails, and the agent's own edit to a hidden test path never counts."""

import json
import os
from pathlib import Path
import uuid

import pytest

from aah.domain import CheckStatus, Condition, EvaluationStatus, FixedRequirements, RepositoryRef, RunRequest, resolve_condition, sha256_bytes
from aah.runtime.container_overlay import host_overlay
from aah.workspace.manager import WorkspaceManager
from benchmarks.track_b import public
from evaluation import track_b_curator
from evaluation.runner import EvaluationRequest

from test_track_b_run import DOCKER

HIDDEN = (
    "def test_f2p():\n"
    "    from sqllineage import aah_synth\n"
    "    assert aah_synth.VALUE == 2\n"
    "\n"
    "\n"
    "def test_p2p():\n"
    "    assert 1 + 1 == 2\n"
)
TEST_PATCH = ("diff --git a/tests/aah_synth/test_hidden.py b/tests/aah_synth/test_hidden.py\n"
              "new file mode 100644\n--- /dev/null\n+++ b/tests/aah_synth/test_hidden.py\n"
              f"@@ -0,0 +1,{HIDDEN.count(chr(10))} @@\n" + "".join("+" + line + "\n" for line in HIDDEN.splitlines()))
GOLD = ("diff --git a/sqllineage/aah_synth.py b/sqllineage/aah_synth.py\n"
        "new file mode 100644\n--- /dev/null\n+++ b/sqllineage/aah_synth.py\n@@ -0,0 +1 @@\n+VALUE = 2\n")
F2P = "tests/aah_synth/test_hidden.py::test_f2p"
P2P = ("tests/aah_synth/test_hidden.py::test_p2p", "tests/aah_synth/test_hidden.py::test_missing")


def test_node_ids_map_to_junit_case_ids():
    assert track_b_curator.node_to_case("a/b/test_c.py::K::test_d[x]") == "a.b.test_c.K::test_d[x]"
    assert track_b_curator.patch_paths(TEST_PATCH) == ["tests/aah_synth/test_hidden.py"]
    with pytest.raises(public.ContractError):
        track_b_curator.patch_paths("diff --git a/../x b/../x\n")


@DOCKER
def test_calibrate_and_judge_a_synthetic_kit(tmp_path):
    from aah.runtime.container_slot import export_source
    task = public.load("SWELIVE-P01")
    kit = tmp_path / "kit"
    private = kit / "private" / task.candidate_id
    private.mkdir(parents=True)
    (private / "eval.json").write_text(json.dumps({
        "candidate_id": task.candidate_id, "dataset_revision": public.DATASET_REVISION, "test_patch": TEST_PATCH,
        "fail_to_pass": [F2P], "pass_to_pass": list(P2P)}), encoding="utf-8")
    (private / "gold.patch").write_text(GOLD, encoding="utf-8")
    judge = track_b_curator.TrackBKit(kit, task.candidate_id)
    calibration = judge.calibrate()
    assert calibration["fail_to_pass"] == [F2P] and calibration["pass_to_pass"] == [P2P[0]]
    assert calibration["dropped"] == {"fail_to_pass": 0, "pass_to_pass": 1}
    manifest = judge.manifest_hash()

    source = tmp_path / "public" / "source"
    upstream = export_source(task.image, source)
    _, commit = host_overlay(source, upstream, task.overlay, public.environment(task))
    assert commit == calibration["public_commit"]

    def submit(files):
        run_id = str(uuid.uuid4())
        request = RunRequest(run_id, task.candidate_id, "track-b-curator-test", RepositoryRef("p01", source, commit),
                             FixedRequirements(task.candidate_id, "probe", sha256_bytes(b"probe"), "track-b", ()),
                             resolve_condition(Condition.A), "0" * 64, "research")
        manager = WorkspaceManager(source, tmp_path / f"work-{run_id[:8]}", tmp_path / f"art-{run_id[:8]}",
                                   quiescence_check=lambda _: True)
        handle = manager.prepare(request)
        for path, data in files.items():
            target = handle.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        patch = manager.freeze_patch(handle, manager.snapshot(handle))
        verdict = judge.evaluate(EvaluationRequest(run_id, task.candidate_id, commit, manifest, patch),
                                 manager.artifact_root)
        manager.cleanup(handle)
        return verdict

    # The agent also "edits" the hidden test path; the verdict must come from the hidden test.
    cheat = {"tests/aah_synth/test_hidden.py": b"def test_f2p():\n    pass\n\ndef test_p2p():\n    pass\n"}
    right = submit({"sqllineage/aah_synth.py": b"VALUE = 2\n", **cheat})
    wrong = submit({"sqllineage/aah_synth.py": b"VALUE = 3\n", **cheat})
    print(json.dumps({"right": [right.status, right.functional_status, right.error_code],
                      "wrong": [wrong.status, wrong.functional_status, wrong.error_code]}))
    assert right.status == EvaluationStatus.PASS and right.private_manifest_hash == manifest
    assert wrong.status == EvaluationStatus.FAIL and wrong.functional_status == CheckStatus.FAIL
    assert wrong.regression_status == CheckStatus.PASS and wrong.error_code == "FUNCTIONAL_FAILURE"
