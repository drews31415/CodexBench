"""DL-043 graph rules ``symbol-v1`` (policy v5): tie targets, symbol-level change exclusion, T4."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from aah.diagnosis.detector import Detection, Signal
from aah.domain import ContractError, canonical_json_bytes, load_policy_version
from aah.domain.policy_version import PolicyVersion
from aah.recovery.controller import TIE_FILES, select, symbol_index

SNAP = "s"
ALLOWED = ("a.py", "b.py", "c.py", "d.py")


def row(path, score, *, triggers=("T1",), kind="FUNCTION", modified=False, alternative=True, localized=True,
        cid=None):
    return {"path": path, "score": score, "trigger_ids": list(triggers), "alternative": alternative,
            "localized": localized, "kind": kind, "score_components": {"modified": modified},
            "qualified_name": f"{path}:{cid or score}", "support_relations": ["FAILS_AT"], "support_ref": f"r-{path}",
            "snapshot_id": SNAP, "candidate_id": cid or f"{path}:{score}", "evidence_ids": ["e1"]}


def node(cid, path, start, end, kind="FUNCTION"):
    return {"node_id": cid, "kind": kind, "namespace": "repo", "snapshot_id": SNAP,
            "attributes": {"path": path, "span": [start, end]}}


def change(path, *hunks, after=SNAP):
    return {"payload": {"path": path, "after_snapshot_id": after,
                        "hunks": [{"path": path, "new_start": s, "new_count": n, "old_start": s, "old_count": n}
                                  for s, n in hunks]}}


def choose(candidates, trigger="T1", symbols=None, allowed=ALLOWED):
    detection = Detection((Signal(trigger, ("a1",), ()),), ())
    return select(detection, SimpleNamespace(candidates=candidates, historical=()), ("P",),
                  allowed_paths=allowed, symbols=symbols or {"spans": {}, "hunks": {}})


def test_v4_bytes_and_hash_are_unchanged_and_v5_loads():
    v4, _ = load_policy_version(Path("configs/policy/aah-policy-v4.json"))
    assert b"graph_rules" not in canonical_json_bytes(v4)
    v5, _ = load_policy_version(Path("configs/policy/aah-policy-v5.json"))
    assert v5.graph_rules == "symbol-v1" and "DL-043" in v5.decision_ids


def test_graph_rules_need_allowed_paths_and_a_known_value():
    with pytest.raises(ContractError):
        PolicyVersion("aah-policy-x", None, True, False, ("DL-043",), graph_rules="symbol-v1").validate()
    with pytest.raises(ContractError):
        PolicyVersion("aah-policy-x", None, True, True, ("DL-043",), graph_rules="other").validate()


def test_symbol_rules_require_allowed_paths():
    with pytest.raises(ContractError):
        choose([row("a.py", 0.5)], allowed=None)


def test_cross_file_tie_targets_all_tied_files():
    strategy = choose([row("b.py", 0.5), row("a.py", 0.5), row("c.py", 0.4)])
    assert strategy.strategy_id == "RELOCALIZE" and strategy.fallback is None
    assert strategy.targets == ("a.py", "b.py") and strategy.tied_paths == ("a.py", "b.py")


def test_tie_over_the_file_limit_falls_back():
    tie = [row(p, 0.5) for p in ALLOWED[:TIE_FILES + 1]]
    assert choose(tie).fallback == "AMBIGUOUS_TARGET"


def test_unchanged_symbol_in_a_changed_file_is_an_alternative():
    symbols = symbol_index({"nodes": [node("f", "a.py", 10, 20), node("g", "a.py", 30, 40)]},
                           [change("a.py", (12, 2))], SNAP)
    changed, unchanged = row("a.py", 0.6, cid="f"), row("a.py", 0.5, cid="g")
    strategy = choose([changed, unchanged], symbols=symbols)
    assert strategy.strategy_id == "RELOCALIZE" and strategy.support.revision == "g"


def test_file_candidates_and_unknown_hunks_count_as_changed():
    stale = symbol_index({"nodes": [node("g", "a.py", 30, 40)]}, [change("a.py", (12, 2), after="old")], SNAP)
    assert choose([row("a.py", 0.5, cid="g")], symbols=stale).strategy_id == "GENERIC_RETRY"
    exact = symbol_index({"nodes": []}, [change("a.py", (12, 2))], SNAP)
    assert choose([row("a.py", 0.5, kind="FILE")], symbols=exact).strategy_id == "GENERIC_RETRY"


def test_pure_deletion_hunk_touches_its_line():
    symbols = symbol_index({"nodes": [node("f", "a.py", 10, 20)]}, [change("a.py", (20, 0))], SNAP)
    assert choose([row("a.py", 0.5, cid="f")], symbols=symbols).strategy_id == "GENERIC_RETRY"


def test_t4_relocalizes_to_a_localized_unchanged_symbol_only():
    t4 = dict(trigger="T4")
    assert choose([row("a.py", 0.5, triggers=("T4",), alternative=False)], **t4).strategy_id == "RELOCALIZE"
    assert choose([row("a.py", 0.5, triggers=("T4",), localized=False)], **t4).strategy_id == "GENERIC_RETRY"
    assert choose([row("a.py", 0.5, triggers=("T4",), kind="FILE")], **t4).strategy_id == "GENERIC_RETRY"


def test_targets_outside_allowed_paths_fall_back():
    strategy = choose([row("public_checks/test_x.py", 0.5)])
    assert strategy.strategy_id == "GENERIC_RETRY" and strategy.fallback == "TARGET_OUTSIDE_ALLOWED_PATHS"


def test_regression_review_keeps_priority_and_ties():
    rows = [row("a.py", 0.5, triggers=("T3",), modified=True), row("b.py", 0.5, triggers=("T3",), modified=True),
            row("c.py", 0.9)]
    strategy = choose(rows, trigger="T3")
    assert strategy.strategy_id == "REVIEW_REGRESSION" and strategy.targets == ("a.py", "b.py")
