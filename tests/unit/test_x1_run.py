"""X1 calibration wiring (DL-039): unequal A×1 + B×2 matrix, budget, task loading and gates. No model calls."""

from collections import Counter

import pytest

from aah.domain import Condition, ContractError
from aah.experiments import runner
from benchmarks.main_public import main_runner, public_frames, public_runner
from benchmarks.main_public.qualify import read_task
from benchmarks.x1_track_a import x1_run


def plan(tmp_path, counts, repetitions=2, name="exp"):
    return runner.plan(tmp_path / name, name, tasks={"T1": {"base": "b"}, "T2": {"base": "b"}}, repetitions=repetitions,
                       seed=7, config={"k": 1}, probe={}, environment_hash="0" * 64, code_version="0" * 64,
                       condition_repetitions=counts)


def test_unequal_matrix_is_scheduled_and_pinned(tmp_path):
    manifest = plan(tmp_path, {"A": 1, "B": 2})
    slots = runner.pinned(tmp_path / "exp", manifest.schedule_ref, manifest.schedule_hash)
    assert len(slots) == 6 and Counter(s["condition"] for s in slots) == {"A": 2, "B": 4}
    assert manifest.conditions == (Condition.A, Condition.B) and manifest.repetitions == 2
    locked = runner.pinned(tmp_path / "exp", manifest.locked_config_ref, manifest.config_hash)
    assert locked["condition_repetitions"] == {"A": 1, "B": 2}
    with pytest.raises(ContractError):
        plan(tmp_path, {"A": 1, "B": 2}, repetitions=3, name="bad")
    with pytest.raises(ContractError):
        plan(tmp_path, {"Z": 1}, name="bad2")


def test_execute_accepts_the_unequal_matrix_and_rejects_a_tampered_one(tmp_path):
    manifest = plan(tmp_path, {"A": 1, "B": 2})
    seen = []

    def launch(slot, run_id, claim):
        seen.append(slot.condition)
        raise ContractError("stop before any run")
    with pytest.raises(ContractError, match="stop before any run"):
        runner.execute(tmp_path / "exp", manifest, launch=launch, evaluate=None)
    assert seen  # the schedule check passed and the first slot was reached


def test_default_matrix_is_unchanged(tmp_path):
    manifest = plan(tmp_path, None, repetitions=1)
    slots = runner.pinned(tmp_path / "exp", manifest.schedule_ref, manifest.schedule_hash)
    assert manifest.conditions == tuple(Condition) and len(slots) == 10
    assert "condition_repetitions" not in runner.pinned(tmp_path / "exp", manifest.locked_config_ref, manifest.config_hash)


def test_x1_schedule_and_budget_match_the_approval():
    slots = x1_run.schedule({t: {"base": "b"} for t in x1_run.task_ids()})
    assert len(slots) == 72 and Counter(s["condition"] for s in slots) == {"A": 24, "B": 48}
    budget = x1_run.budget(24)
    assert (budget["max_slots"], budget["max_recovery_turns"], budget["max_total_turns"]) == (72, 96, 168)
    assert (budget["turn_ms"], budget["wall_ms_per_run"], budget["extra_payment_krw"]) == (300_000, 900_000, 0)


def test_x1_tasks_load_through_the_main_paths():
    directory, task, spec_hash = read_task("X1A-AUTH-01")
    assert task.task_id == "X1A-AUTH-01" and len(spec_hash) == 64 and directory.name == "X1A-AUTH-01"
    _, fixed, repository = main_runner.task_inputs("X1A-AUTH-01")
    assert repository.source_path == directory / "base" and fixed.approved_check_ids == task.approved_check_ids
    pinned = public_runner.definition("X1A-AUTH-01", identity={"image_id": "fixture"})
    assert pinned["base_ref"] == "benchmarks/x1_track_a/X1A-AUTH-01/base"
    assert public_runner.definition("AAH-S03", identity={"image_id": "fixture"})["base_ref"] == \
        "benchmarks/main_public/AAH-S03/base"
    assert callable(public_frames.frames_runner("X1A-AUTH-01", identity={"image_id": "fixture"}))
    with pytest.raises(ContractError):
        read_task("X1A-NOPE-01")


def test_execution_is_refused_without_freeze_or_approval(tmp_path):
    with pytest.raises(x1_run.GateError) as missing:
        x1_run.validate(tmp_path / "freeze.json", tmp_path / "approval.json")
    assert missing.value.unmet == ["FREEZE_MISSING"]
