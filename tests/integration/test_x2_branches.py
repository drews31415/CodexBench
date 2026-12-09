"""X2 (DL-041): a model-free seed source and B/D/E branches from its checkpoint, offline.

Seeds and the "recovered" patch are development-side track A variants, used only as fixtures.
The live path differs only in the runtime (``BranchRuntime`` launching Codex) and the
workspace preparation done by ``main_runner.run_slot(checkpoint=...)``, both exercised here
without a model or sandbox.
"""

import json
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

import pytest

from aah.domain import Condition, ContractError, RunRequest, load_policy_version, load_record, resolve_condition, sha256_bytes
from aah.domain.checkpoint import BranchRef, CheckpointRecord
from aah.reporting.store import RunStore
from aah.workflow import checkpoint as checkpoints
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run, run_prepared_experiment
from aah.workspace import WorkspaceManager
from benchmarks.main_public import main_runner
from benchmarks.main_public.policy_inputs import policy_inputs
from benchmarks.smoke import s1, s4
from benchmarks.x1_track_a import preflight
from benchmarks.x2_seeded import x2_run
from evaluation import x2_seeds


TASK = "X1A-AUTH-01"
VARIANTS = {v["name"]: v["files"] for v in preflight.materialize(preflight.ROOT / TASK)}
SEED = VARIANTS["partial-bump-on-every-call"]           # REGRESSION fixture
FIX = VARIANTS["alt-epoch-claim"]                      # a passing alternative
IDENTITY = {"image_id": "fixture"}


class FixtureBranch(s1.SyntheticAdapter):
    """Applies a fixed patch on the recovery turn; reports the X2 capability record."""

    def __init__(self, results_root, files):
        super().__init__(results_root)
        self.files = files

    def probe_capabilities(self, config):
        return x2_run.capabilities(config)

    def continue_unit(self, request, on_event):
        assert request.kind == "RECOVERY" and request.session_ref is None and request.turn_id.startswith("branch-turn-")
        for path, body in self.files.items():
            (request.workspace.root / path).write_bytes(body)
        return self._finish(request, on_event)


def source(tmp_path):
    policy, _ = load_policy_version(x2_run.POLICY_PATH)
    check, allowed = policy_inputs(policy, TASK, identity=IDENTITY, transport=preflight.local_transport)
    _, fixed, repository = main_runner.task_inputs(TASK)
    runs = tmp_path / "runs"
    request = RunRequest(str(uuid4()), TASK, x2_run.EXPERIMENT_ID, repository, fixed, resolve_condition(Condition.B),
                         "c" * 64, "research")
    report = run(request, runtime=x2_run.SourceAdapter(runs, SEED, "seed-fixture"), config=x2_run.X2_CONFIG,
                 public_root=repository.source_path, work_root=tmp_path / "work-source", results_root=runs,
                 limits=x2_run.SOURCE_LIMITS, check=check, supplement_cap=2048, baseline_checks=True,
                 capture_checkpoint=True, policy_version=policy, allowed_paths=allowed)
    body = (runs / request.run_id / "checkpoint.json").read_bytes()
    return request, report, load_record(CheckpointRecord, body), sha256_bytes(body), (policy, check, allowed)


def test_seed_source_then_prepared_branches_recover_from_the_same_state(tmp_path):
    request, report, record, digest, (policy, check, allowed) = source(tmp_path)
    assert report.turns_used == 1 and report.recoveries_reserved == 0
    assert record.trigger_ids[0] == "T3" and record.remaining_limits.max_recoveries == 2
    assert record.remaining_limits.max_turns == 2 and not record.session_clone_verified
    runs = tmp_path / "runs"
    messages = {}
    for condition in (Condition.B, Condition.D, Condition.E):
        branch_request = RunRequest(str(uuid4()), TASK, x2_run.EXPERIMENT_ID, request.repository, request.fixed,
                                    resolve_condition(condition), request.config_hash, "research")
        store = RunStore(runs / branch_request.run_id, branch_request.run_id)
        manager = WorkspaceManager(request.repository.source_path, tmp_path / f"work-{condition.value}",
                                   store.root / "artifacts", quiescence_check=lambda _: True)
        checkpoints.stage(runs / request.run_id, record, manager.artifact_root)
        handle = manager.prepare(branch_request, checkpoint_patch=record.workspace_bundle)
        assert manager.snapshot(handle).snapshot_id == record.snapshot.snapshot_id
        adapter = FixtureBranch(runs, FIX)
        result = run_prepared_experiment(
            branch_request, runtime=adapter, config=x2_run.X2_CONFIG, manager=manager, handle=handle, store=store,
            limits=Limits(**asdict(record.remaining_limits)), check=check, supplement_cap=2048, baseline_checks=False,
            policy_version=policy, allowed_paths=allowed,
            branch=BranchRef(request.run_id, record.checkpoint_id, digest, f"slot-{condition.value}"))
        assert result.public_check_status == "PASS" and result.artifact_status == "complete"
        assert [t.kind for t in adapter.requests] == ["RECOVERY"] and result.recoveries_delivered == 1
        decided = next(json.loads(line) for line in (store.root / "interventions.jsonl").read_bytes().splitlines()
                       if json.loads(line)["event"] == "DECIDED")
        assert decided["trigger_ids"][0] == "T3"
        messages[condition] = adapter.requests[0].message
    assert all(m.startswith(request.fixed.task) for m in messages.values())


def test_prepared_branch_refuses_baseline_and_condition_a(tmp_path):
    with pytest.raises(ContractError):
        run_prepared_experiment(RunRequest(str(uuid4()), TASK, x2_run.EXPERIMENT_ID, *main_runner.task_inputs(TASK)[2:0:-1],
                                           resolve_condition(Condition.A), "c" * 64, "research"),
                                runtime=None, config=x2_run.X2_CONFIG, manager=None, handle=None, store=None,
                                limits=None, check=None, supplement_cap=2048, baseline_checks=False,
                                branch=BranchRef(str(uuid4()), str(uuid4()), "a" * 64, "slot"))


def test_capabilities_are_bound_to_the_frozen_new_session_profile():
    caps = x2_run.capabilities(x2_run.X2_CONFIG)
    assert caps.session_modes == ("NEW_SESSION",) and x2_run.X2_CONFIG.model_id == s4.LIVE_CONFIG.model_id
    with pytest.raises(ContractError):
        x2_run.capabilities(s4.LIVE_CONFIG)


class _Launched(Exception):
    pass


def test_branch_runtime_allows_only_fresh_session_recovery_turns(tmp_path):
    _, fixed, repository = main_runner.task_inputs(TASK)
    request = RunRequest(str(uuid4()), TASK, x2_run.EXPERIMENT_ID, repository, fixed,
                         resolve_condition(Condition.D), "c" * 64, "research")
    calls = []

    def launch(message, seconds, *, persist, session_id):
        calls.append((persist, session_id))
        raise _Launched()

    runtime = x2_run.BranchRuntime(request, "workspace", tmp_path, x2_run.X2_CONFIG, launch, None, (), lambda: True,
                                   experiment_id=x2_run.EXPERIMENT_ID, recovery_cap=2, task_ids=frozenset({TASK}))
    runtime.open_checkpoint_run(request, "workspace")

    class Turn:
        run_id, workspace, message, deadline_ms_remaining = request.run_id, "workspace", "fix", 1000
        message_hash = sha256_bytes(b"fix")
        turn_id, kind, session_ref, intervention_id = "branch-turn-0001", "RECOVERY", None, "intervention-1"

    with pytest.raises(ContractError):
        runtime.run_unit(Turn, lambda e: None)               # no initial turn in a branch
    bad = type("Bad", (Turn,), {"session_ref": "11111111-1111-1111-1111-111111111111"})
    with pytest.raises(ContractError):
        runtime.continue_unit(bad, lambda e: None)           # no resumed session
    with pytest.raises(_Launched):
        runtime.continue_unit(Turn, lambda e: None)
    assert calls == [(False, None)]


def test_chosen_seeds_fall_back_to_the_reserve_and_never_to_another_layer():
    assignment, _ = x2_seeds.load_assignment(x2_run.ASSIGNMENT)
    primary, entry = next(iter(assignment["tasks"].items()))
    accepted = {"status": "ACCEPTED", "seed_sha256": "a" * 64, "observed_layer": entry["layer"],
                "source": {"trigger_ids": ["T3"]}}
    chosen, unmet = x2_run.chosen_seeds(assignment, {"tasks": {entry["reserve"]: accepted}})
    assert list(chosen) == [entry["reserve"]] and chosen[entry["reserve"]]["slot"] == primary
    assert len(unmet) == 11 and f"SEED_MISSING:{primary}" not in unmet


def test_freeze_draft_lists_unmet_gates_until_seeds_are_accepted(tmp_path):
    kits = tmp_path / "kits"
    x2_seeds.pack(kits, x2_run.ASSIGNMENT)
    draft = x2_run.build_draft(kits, identity=IDENTITY, intake_path=tmp_path / "missing.json")
    assert draft["tasks"] == {} and draft["schedule"]["slots"] == []
    assert "SEED_INTAKE_MISSING" in draft["unmet_before_approval"]
    assert sum(u.startswith("SEED_MISSING:") for u in draft["unmet_before_approval"]) == 12
    assert draft["model"]["session_mode"] == "NEW_SESSION" and draft["policy"]["version_id"] == "aah-policy-v4"
    with pytest.raises(x2_run.x1_run.GateError):
        x2_run.validate(kits, tmp_path / "freeze.json", identity=IDENTITY)
