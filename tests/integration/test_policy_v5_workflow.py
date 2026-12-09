"""Graph rules symbol-v1 (DL-043) on the workflow path: only D/E graph decisions change."""

import json

import pytest

from aah.domain import Condition, PolicyVersion
from aah.graphs import service
from aah.recovery import controller
from benchmarks.smoke import s3

DECISIONS = ("DL-032", "DL-033", "DL-034", "DL-036", "DL-043")
FIXTURE_V5 = PolicyVersion("aah-policy-v5-fixture", "known-program-v1", True, True, DECISIONS, 4,
                           graph_rules="symbol-v1")
FIXTURE_V4 = PolicyVersion("aah-policy-v4-fixture", "known-program-v1", True, True, DECISIONS[:-1], 4)


def decided(tmp_path, report):
    rows = [json.loads(line) for line in (tmp_path / report.run_id / "interventions.jsonl").read_bytes().splitlines()]
    return [r for r in rows if r["event"] == "DECIDED"]


def test_graph_condition_passes_a_symbol_index_and_completes(tmp_path, monkeypatch):
    seen = []
    original = controller.select

    def spy(*args, **kwargs):
        seen.append(kwargs.get("symbols"))
        return original(*args, **kwargs)
    monkeypatch.setattr(controller, "select", spy)
    report, turns = s3.replay("repeat", tmp_path, policy_version=FIXTURE_V5, allowed_paths=("labels.py",))
    assert report.stop_reason == "COMPLETED" and report.public_check_status == "PASS"
    assert seen and all(s is not None and set(s) == {"spans", "hunks"} for s in seen)
    first = decided(tmp_path, report)[0]
    assert first["strategy"] in ("RELOCALIZE", "REVIEW_REGRESSION", "REFRESH_EVIDENCE", "GENERIC_RETRY")
    assert all(t == "labels.py" for t in first["targets"])


def test_v4_graph_decision_passes_no_symbols(tmp_path, monkeypatch):
    seen = []
    original = controller.select

    def spy(*args, **kwargs):
        seen.append(kwargs.get("symbols"))
        return original(*args, **kwargs)
    monkeypatch.setattr(controller, "select", spy)
    s3.replay("repeat", tmp_path, policy_version=FIXTURE_V4, allowed_paths=("labels.py",))
    assert seen and all(s is None for s in seen)


def test_flat_conditions_under_v5_make_no_graph_call_and_keep_parity(tmp_path, monkeypatch):
    _, d_turns = s3.replay("repeat", tmp_path, policy_version=FIXTURE_V5, allowed_paths=("labels.py",))

    def forbid(*args, **kwargs):
        pytest.fail("graph invoked for a flat or native condition")
    monkeypatch.setattr(service, "update", forbid)
    for condition in (Condition.A, Condition.B, Condition.C):
        report, turns = s3.replay("repeat", tmp_path, condition=condition, policy_version=FIXTURE_V5,
                                  allowed_paths=("labels.py",))
        assert not (tmp_path / report.run_id / "graphs").exists()
        if condition == Condition.B:
            assert turns[0].message.encode() == d_turns[0].message.encode()
