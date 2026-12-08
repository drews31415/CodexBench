"""Dev graph policy v2 candidates (NEXT_EXPERIMENT_PLAN X0): opt-in only, v1 stays the default."""

from types import SimpleNamespace
from uuid import uuid4

from aah.diagnosis.detector import Detection, Signal
from aah.graphs import repository
from aah.recovery.controller import select

from tests.unit.test_s3_graphs import snapshot


RUN = str(uuid4())
SUITE = ("import unittest\nfrom restore import restore_queue\n\n\n"
         "class Functional(unittest.TestCase):\n    def test_x(self):\n        restore_queue([], 0)\n\n"
         "    def helper(self):\n        return 1\n\n\n"
         "class Plain:\n    def test_not_a_case(self):\n        pass\n")


def collected(graph):
    return {n.attributes["test_id"] for n in graph.nodes if n.kind == "TEST_FUNCTION"}


def test_unittest_methods_are_tests_only_with_the_v2_flag(tmp_path):
    snap = snapshot(tmp_path, {"restore.py": "def restore_queue(r, t):\n    return r\n",
                               "public_checks/test_functional.py": SUITE})
    assert collected(repository.build(tmp_path, snap, RUN)) == set()
    v2 = repository.build(tmp_path, snap, RUN, unittest_classes=True)
    assert collected(v2) == {"public_checks/test_functional.py::Functional::test_x"}
    assert v2.graph_id != repository.build(tmp_path, snap, RUN).graph_id


def test_dotted_testcase_base_is_recognised_and_other_bases_are_not(tmp_path):
    body = ("import unittest as u\nclass A(u.TestCase):\n    def test_a(self): pass\n"
            "class B(Mixin):\n    def test_b(self): pass\n")
    graph = repository.build(tmp_path, snapshot(tmp_path, {"test_m.py": body}), RUN, unittest_classes=True)
    assert collected(graph) == {"test_m.py::A::test_a"}


def row(path, score, *, triggers=("T1",), modified=False, name=None):
    return {"path": path, "score": score, "trigger_ids": list(triggers), "alternative": True, "localized": True,
            "score_components": {"modified": modified}, "qualified_name": name or path, "support_relations": [],
            "support_ref": "ref", "snapshot_id": "s", "candidate_id": f"{path}:{score}", "evidence_ids": ["e1"]}


DETECTION = Detection((Signal("T1", ("a1",), ()),), ())


def choose(candidates, **kw):
    return select(DETECTION, SimpleNamespace(candidates=candidates, historical=()), ("P",), **kw)


def test_default_keeps_the_v1_alphabetical_choice():
    tie = [row("codec.py", 0.5), row("restore.py", 0.5)]
    strategy = choose(tie)
    assert strategy.strategy_id == "RELOCALIZE" and strategy.targets == ("codec.py",) and strategy.fallback is None


def test_v2_drops_targets_outside_allowed_paths():
    strategy = choose([row("codec.py", 0.6), row("restore.py", 0.5)], allowed_paths={"restore.py"})
    assert strategy.strategy_id == "RELOCALIZE" and strategy.targets == ("restore.py",)


def test_v2_returns_the_common_retry_on_a_cross_file_tie():
    strategy = choose([row("codec.py", 0.5), row("restore.py", 0.5), row("queue.py", 0.5)],
                      allowed_paths={"restore.py", "queue.py"})
    assert strategy.strategy_id == "GENERIC_RETRY" and strategy.fallback == "AMBIGUOUS_TARGET"
    assert strategy.targets == ()


def test_v2_tie_inside_one_file_is_not_ambiguous():
    strategy = choose([row("restore.py", 0.5, name="a"), row("restore.py", 0.5, name="b")],
                      allowed_paths={"restore.py"})
    assert strategy.strategy_id == "RELOCALIZE" and strategy.targets == ("restore.py",)


def test_v2_reports_when_every_target_is_outside_allowed_paths():
    strategy = choose([row("codec.py", 0.5)], allowed_paths={"restore.py"})
    assert strategy.strategy_id == "GENERIC_RETRY" and strategy.fallback == "TARGET_OUTSIDE_ALLOWED_PATHS"
    assert choose([], allowed_paths={"restore.py"}).fallback is None


def test_v2_falls_through_to_the_next_strategy_pool():
    candidates = [row("codec.py", 0.9, triggers=("T3",), modified=True), row("restore.py", 0.4)]
    assert choose(candidates).strategy_id == "REVIEW_REGRESSION"
    strategy = choose(candidates, allowed_paths={"restore.py"})
    assert strategy.strategy_id == "RELOCALIZE" and strategy.targets == ("restore.py",)
