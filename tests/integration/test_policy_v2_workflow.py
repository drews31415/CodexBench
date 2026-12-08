"""Policy version v2 (DL-032–034) on the workflow path; v1 stays the byte-identical default."""

import json
from pathlib import Path

import pytest

from aah.domain import POLICY_V1, Condition, ContractError, PolicyVersion, load_policy_version
from aah.graphs import service
from benchmarks.main_public import public_frames, public_runner
from benchmarks.main_public.policy_inputs import policy_inputs
from benchmarks.smoke import s3


V2_FILE = Path("configs/policy/aah-policy-v2.json")
# The approved bundle with the S3 fixture's own parser, so the synthetic check can run under it.
FIXTURE_V2 = PolicyVersion("aah-policy-v2-fixture", "known-program-v1", True, True, ("DL-032", "DL-033", "DL-034"))


def rows(root, name):
    return [json.loads(line) for line in (root / (name + ".jsonl")).read_bytes().splitlines()]


def manifest(tmp_path, report):
    return json.loads((tmp_path / report.run_id / "manifest.json").read_bytes())


def test_v2_config_is_the_approved_bundle():
    policy, digest = load_policy_version(V2_FILE)
    assert (policy.version_id, policy.public_check_parser) == ("aah-policy-v2", public_frames.PARSER)
    assert policy.unittest_classes and policy.restrict_to_allowed_paths
    assert policy.decision_ids == ("DL-032", "DL-033", "DL-034") and len(digest) == 64
    assert POLICY_V1.is_v1 and not policy.is_v1
    with pytest.raises(ContractError):
        PolicyVersion("aah-policy-v3", None, True, False, ())


def test_v1_default_keeps_the_manifest_shape(tmp_path):
    report, _ = s3.replay("repeat", tmp_path)
    assert "policy_version" not in manifest(tmp_path, report)


def test_v2_target_inside_allowed_paths_is_unchanged_and_recorded(tmp_path):
    v1, v1_turns = s3.replay("repeat", tmp_path)
    report, turns = s3.replay("repeat", tmp_path, policy_version=FIXTURE_V2, allowed_paths=("labels.py",))
    decided = rows(tmp_path / report.run_id, "interventions")[0]
    assert decided["strategy"] == "RELOCALIZE" and decided["targets"] == ["labels.py"]
    assert report.stop_reason == "COMPLETED" and report.public_check_status == "PASS"
    assert turns[0].message == v1_turns[0].message
    recorded = manifest(tmp_path, report)
    assert recorded["policy_version"]["version_id"] == "aah-policy-v2-fixture"
    assert recorded["allowed_change_paths"] == ["labels.py"]


def test_v2_target_outside_allowed_paths_falls_back_with_its_reason(tmp_path):
    report, turns = s3.replay("repeat", tmp_path, policy_version=FIXTURE_V2, allowed_paths=("other.py",))
    decided = rows(tmp_path / report.run_id, "interventions")[0]
    assert decided["strategy"] == "GENERIC_RETRY" and decided["targets"] == []
    assert decided["graph"]["fallback_reason"] == "TARGET_OUTSIDE_ALLOWED_PATHS"
    assert "[Recovery strategy]\nGENERIC_RETRY." in turns[1].message
    # DL-034 restricts the directive only. Graph relation evidence stays supplementary input, as in v1.
    assert "relation_evidence" in turns[1].message
    assert report.condition == "D" and report.recoveries_reserved == 1


def test_flat_conditions_under_v2_still_make_no_graph_call(tmp_path, monkeypatch):
    _, d_turns = s3.replay("repeat", tmp_path, policy_version=FIXTURE_V2, allowed_paths=("labels.py",))
    def forbid(*args, **kwargs):
        pytest.fail("graph invoked for a flat or native condition")
    monkeypatch.setattr(service, "update", forbid)
    for condition in (Condition.A, Condition.B, Condition.C):
        report, turns = s3.replay("repeat", tmp_path, condition=condition, policy_version=FIXTURE_V2,
                                  allowed_paths=("labels.py",))
        assert not (tmp_path / report.run_id / "graphs").exists()
        if condition == Condition.B:
            assert turns[0].message.encode() == d_turns[0].message.encode()


def test_public_check_from_another_parser_stops_the_run(tmp_path):
    policy, _ = load_policy_version(V2_FILE)
    report, turns = s3.replay("repeat", tmp_path, policy_version=policy, allowed_paths=("labels.py",))
    assert report.stop_reason != "COMPLETED" and "WORKFLOW_CONTRACTERROR" in report.warnings
    assert not turns


@pytest.mark.parametrize("allowed", [(), ("labels.py", "labels.py"), ("../labels.py",)])
def test_allowed_paths_must_match_the_policy(tmp_path, allowed):
    with pytest.raises(ContractError):
        s3.replay("repeat", tmp_path, policy_version=FIXTURE_V2, allowed_paths=allowed)
    with pytest.raises(ContractError):
        s3.replay("repeat", tmp_path, allowed_paths=("labels.py",))


def test_main_task_inputs_follow_the_policy_version():
    policy, _ = load_policy_version(V2_FILE)
    check, allowed = policy_inputs(policy, "AAH-D04", identity={"image_id": "fixture"})
    assert allowed == ("restore.py",) and callable(check)
    check, allowed = policy_inputs(POLICY_V1, "AAH-D04", identity={"image_id": "fixture"})
    assert allowed == () and callable(check)
    with pytest.raises(ContractError):
        policy_inputs(PolicyVersion("x", "other-parser", False, False, ("DL-032",)), "AAH-D04",
                      identity={"image_id": "fixture"})
    assert public_runner.PARSER != public_frames.PARSER


def test_v3_forwards_the_t2_rule_and_v2_file_still_reads_as_v1_rule(tmp_path, monkeypatch):
    from aah.workflow import orchestrator
    v2, v2_hash = load_policy_version(V2_FILE)
    assert v2.t2_min_duplicates is None and v2_hash.startswith("2c0c5ae7")
    v3, _ = load_policy_version(Path("configs/policy/aah-policy-v3.json"))
    fixture = PolicyVersion("aah-policy-v3-fixture", "known-program-v1", True, True,
                            ("DL-032", "DL-033", "DL-034", "DL-036"), v3.t2_min_duplicates)
    seen = []
    original = orchestrator.detect

    def spy(*args, **kwargs):
        seen.append(kwargs.get("t2_min_duplicates"))
        return original(*args, **kwargs)
    monkeypatch.setattr(orchestrator, "detect", spy)
    report, _ = s3.replay("repeat", tmp_path, policy_version=fixture, allowed_paths=("labels.py",))
    assert seen and set(seen) == {4}
    assert manifest(tmp_path, report)["policy_version"]["t2_min_duplicates"] == 4
    seen.clear()
    s3.replay("repeat", tmp_path)
    assert seen and set(seen) == {None}


def test_schema_1_0_policy_file_cannot_carry_a_1_1_field(tmp_path):
    path = tmp_path / "policy.json"
    path.write_bytes(V2_FILE.read_bytes().replace(b'"schema_version":"1.0"', b'"schema_version":"1.0","t2_min_duplicates":4'))
    with pytest.raises(ContractError):
        load_policy_version(path)
    path.write_bytes(V2_FILE.read_bytes().replace(b'"schema_version":"1.0"', b'"schema_version":"1.1"'))
    with pytest.raises(ContractError):
        load_policy_version(path)
