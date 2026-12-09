"""X2 seeded recovery comparison (DL-041): freeze, model-free seed sources and B/D/E branches.

  python -m benchmarks.x2_seeded.x2_run freeze  --seed-kits C:\\x2-kits   # write the DRAFT freeze manifest
  python -m benchmarks.x2_seeded.x2_run status  --seed-kits C:\\x2-kits   # show which execution gates are unmet
  python -m benchmarks.x2_seeded.x2_run execute --seed-kits C:\\x2-kits --curator-kits C:\\x1-kits

``freeze`` binds the seed assignment, the Docker seed intake, every chosen seed's bytes (by hash),
the X1 curator manifests and access records (same tasks, A–E access already recorded), policy
``aah-policy-v4``, model, the NEW_SESSION runtime, budget, seeded schedule and code version.

``execute`` first runs one model-free checkpoint source per seed (condition B, the seed applied as
the only turn with an explicit completion declaration; capture at the first eligible trigger) in
the experiment's run root, then every scheduled B/D/E slot as a branch of its task's source:
a fresh Codex session per recovery turn, from the same snapshot, common history and remaining
limits. Slots never re-draw a source. Independent judging uses the X1 curator kits.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from uuid import UUID, uuid4

from aah.domain import (CapabilityStatus, Condition, ContractError, EvaluationResult, InterventionBoundary, RunRequest,
                        RuntimeCapabilities, SessionMode, UsageMode, canonical_json_bytes, dump_record, load_policy_version,
                        load_record, resolve_condition, sha256_bytes)
from aah.domain.checkpoint import BranchRef, CheckpointRecord
from aah.experiments import runner
from aah.reporting.store import RunStore
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run, run_prepared_experiment
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, read_regular
from benchmarks.main_public import main_runner, public_frames
from benchmarks.main_public.main_schedule import REVIEW_STOPS, MainRuntime
from benchmarks.main_public.policy_inputs import policy_inputs
from benchmarks.smoke import docker_worker, live_dev01, s4
from benchmarks.x1_track_a import x1_run
from evaluation import x2_seeds
from evaluation.runner import EvaluationRequest


CHECKOUT = x1_run.CHECKOUT
EXPERIMENT_ID = FREEZE_ID = "aah-x2-seeded-recovery-v1"
FREEZE = CHECKOUT / "configs/x2/aah-x2-seeded-recovery-v1-freeze.json"
APPROVAL = CHECKOUT / "configs/x2/aah-x2-seeded-recovery-v1-approval.json"
ASSIGNMENT = CHECKOUT / "configs/x2/aah-x2-seed-assignment-v1.json"
RESULTS = CHECKOUT / "results/x2"
INTAKE = RESULTS / "x2-seed-intake.json"
LIVE_PARENT = CHECKOUT / "results/x2-live"
POLICY_PATH = x2_seeds.POLICY_PATH
CONDITION_REPETITIONS = {"B": 3, "D": 3, "E": 3}
SEED = 20261209
# Branches run their recoveries in fresh sessions (the common checkpoint policy).
X2_CONFIG = replace(s4.LIVE_CONFIG, session_mode=SessionMode.NEW_SESSION)
SLOT_LIMITS = {"initial_turns_per_slot": 0, "recovery_turns_per_branch": 2, "wall_ms_per_source": 900_000,
               "turn_ms": 300_000, "cleanup_reserve_ms": 15_000, "max_transitions": 100, "supplement_cap": 2048,
               "extra_payment_krw": 0, "profile": "existing-chatgpt-subscription", "token_limit_mode": "observe_only"}
# One seed turn, then capture; the branch receives what is left (two recovery turns, wall minus source time).
SOURCE_LIMITS = Limits(SLOT_LIMITS["wall_ms_per_source"], 1 + SLOT_LIMITS["recovery_turns_per_branch"],
                       SLOT_LIMITS["recovery_turns_per_branch"], SLOT_LIMITS["max_transitions"],
                       SLOT_LIMITS["cleanup_reserve_ms"])
CODE_ROOTS = (*x1_run.CODE_ROOTS, "benchmarks/x2_seeded")
DECISIONS = ("DL-035", "DL-036", "DL-038", "DL-040", "DL-041")
MISSING_RULES = (
    *x1_run.MISSING_RULES,
    "A seed slot that could not be filled by its primary or reserve task stays missing; it is not refilled from another layer.",
    "Seed sources make no model call; their cost is local time only and is reported apart from branch usage.",
)


class GateError(x1_run.GateError):
    pass


def capabilities(config) -> RuntimeCapabilities:
    """The one capability record both the model-free source and the live branches report."""
    if config != X2_CONFIG:
        raise ContractError("X2 runtime settings differ from the frozen NEW_SESSION profile")
    return RuntimeCapabilities("codex_cli", config.runtime_version, config.model_id,
                               InterventionBoundary.POST_COMPLETION, (SessionMode.NEW_SESSION,),
                               {"RT03": CapabilityStatus.VERIFIED}, UsageMode.CUMULATIVE, "operator.json")


class SourceAdapter(x2_seeds.SeedAdapter):
    def probe_capabilities(self, config):
        return capabilities(config)


class BranchRuntime(MainRuntime):
    """Codex CLI recovery turns of one X2 branch: a fresh session per turn, through the verified dispatch."""

    def probe_capabilities(self, config):
        return capabilities(config)

    def open_checkpoint_run(self, request, workspace):
        return self.open_run(request, workspace)

    def _turn(self, turn, on_event, *, followup):
        if (not self.opened or not followup or turn.run_id != self.request.run_id or turn.workspace != self.workspace
                or not self.safe_to_finalize() or not turn.message or turn.deadline_ms_remaining <= 0
                or sha256_bytes(turn.message.encode()) != turn.message_hash
                or turn.turn_id != f"branch-turn-{self.turns + 1:04}" or turn.kind != "RECOVERY"
                or turn.session_ref is not None or not turn.intervention_id or turn.intervention_id in self.recoveries
                or len(self.recoveries) >= self.recovery_cap or self.request.policies.condition == Condition.A):
            raise ContractError("unbound X2 branch turn")
        self.recoveries.add(turn.intervention_id)
        self.turns += 1
        with (self.directory / f"{turn.turn_id}-dispatch.json").open("xb") as out:
            out.write(canonical_json_bytes({"turn_id": turn.turn_id, "kind": turn.kind,
                                            "message_hash": turn.message_hash, "session_ref": None}))
        result = self.launch(turn.message.encode(), turn.deadline_ms_remaining / 1000, persist=False, session_id=None)
        outcome = self.outcome(turn, result, on_event)
        if outcome.status == "COMPLETED" and (not outcome.session_ref or str(UUID(outcome.session_ref)) != outcome.session_ref):
            raise ContractError("missing verified X2 session identity")
        return outcome


# ------------------------------------------------------------------------------------- freeze

def code_version() -> dict:
    paths = sorted(p for base in CODE_ROOTS for p in (CHECKOUT / base).rglob("*.py") if "__pycache__" not in p.parts)
    files = {p.relative_to(CHECKOUT).as_posix(): sha256_bytes(p.read_bytes().replace(b"\r\n", b"\n")) for p in paths}
    return {"files": len(files), "code_version": sha256_bytes(canonical_json_bytes(files))}


def budget(task_count: int) -> dict:
    slots = task_count * sum(CONDITION_REPETITIONS.values())
    recovery = slots * SLOT_LIMITS["recovery_turns_per_branch"]
    return {**SLOT_LIMITS, "seed_sources": task_count, "max_slots": slots, "max_initial_turns": 0,
            "max_recovery_turns": recovery, "max_total_turns": recovery}


def chosen_seeds(assignment: dict, intake: dict) -> tuple[dict, list[str]]:
    """Primary if accepted, else its reserve if accepted, else missing (never another layer)."""
    chosen, unmet = {}, []
    for primary, entry in sorted(assignment["tasks"].items()):
        for task_id in (primary, entry["reserve"]):
            result = intake["tasks"].get(task_id, {})
            if result.get("status") == "ACCEPTED":
                chosen[task_id] = {"slot": primary, "layer": entry["layer"], "seed_sha256": result["seed_sha256"],
                                   "intake_trigger_ids": result["source"]["trigger_ids"],
                                   "observed_layer": result["observed_layer"]}
                break
        else:
            unmet.append(f"SEED_MISSING:{primary}")
    return chosen, unmet


def read_seed_files(kits: Path, task_id: str, expected: str) -> dict[str, bytes]:
    record, files, problems = x2_seeds.read_seed(kits, task_id)
    if problems or record is None or x2_seeds.seed_hash(files) != expected:
        raise ContractError(f"{task_id} seed differs from the intake")
    return files


def schedule(tasks: dict) -> list[dict]:
    scratch = Path(mkdtemp(prefix="aah-x2-schedule-"))
    try:
        manifest = runner.plan(scratch / "plan", EXPERIMENT_ID, tasks=tasks, repetitions=max(CONDITION_REPETITIONS.values()),
                               seed=SEED, config={}, probe={}, environment_hash="0" * 64, code_version="0" * 64,
                               condition_repetitions=CONDITION_REPETITIONS)
        slots = runner.pinned(scratch / "plan", manifest.schedule_ref, manifest.schedule_hash)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return [{"slot_id": s["slot_id"], "task_id": s["task_id"], "condition": s["condition"],
             "repetition": s["repetition"]} for s in slots]


def build_draft(seed_kits: Path, *, identity: dict | None = None, intake_path: Path = INTAKE,
                x1_freeze: Path = x1_run.FREEZE) -> dict:
    identity = identity if identity is not None else docker_worker.identity()
    unmet = []
    assignment, assignment_hash = x2_seeds.load_assignment(ASSIGNMENT)
    policy, policy_hash = load_policy_version(POLICY_PATH)
    instructions_hash = sha256_bytes(read_regular(x2_seeds.INSTRUCTIONS)[0])
    intake, intake_hash = ({}, None) if not intake_path.exists() else x1_run._file(intake_path)
    if not intake:
        unmet.append("SEED_INTAKE_MISSING")
        intake = {"tasks": {}}
    else:
        if intake.get("assignment_sha256") != assignment_hash or intake.get("instructions_sha256") != instructions_hash:
            unmet.append("SEED_INTAKE_FOR_OTHER_INPUTS")
        if intake.get("transport") != "docker":
            unmet.append("SEED_INTAKE_NOT_DOCKER")
    kits_index, kits_hash = x1_run._file(seed_kits / x2_seeds.KITS_INDEX)
    if kits_index["assignment_sha256"] != assignment_hash:
        unmet.append("SEED_KITS_FOR_OTHER_ASSIGNMENT")
    chosen, missing = chosen_seeds(assignment, intake)
    unmet += missing
    x1, x1_hash = x1_run._file(x1_freeze)
    environment = sha256_bytes(canonical_json_bytes(public_frames.environment_record(identity)))
    tasks = {}
    for task_id, seed in sorted(chosen.items()):
        read_seed_files(seed_kits, task_id, seed["seed_sha256"])
        task, fixed, repository = main_runner.task_inputs(task_id)
        _, _, spec_hash = main_runner.read_task(task_id)
        x1_entry = x1["tasks"][task_id]
        tasks[task_id] = {**seed, "repo_id": task.repo_id, "task_family_id": task.task_family_id,
                          "public_spec_sha256": spec_hash, "base_revision": repository.initial_commit,
                          "fixed_requirements_hash": sha256_bytes(dump_record(fixed)),
                          "allowed_change_paths": list(task.allowed_change_paths),
                          "public_environment_sha256": environment,
                          "curator_manifest_sha256": x1_entry["curator_manifest_sha256"],
                          "access_record": x1_entry["access_record"],
                          "access_record_sha256": x1_entry["access_record_sha256"]}
        if (task.repo_id, repository.initial_commit, x1_entry["public_environment_sha256"]) != (
                x1_entry["repo_id"], x1_entry["base_revision"], environment):
            unmet.append(f"X1_TASK_INPUTS_CHANGED:{task_id}")
    planned = schedule({t: {"base": v["base_revision"]} for t, v in tasks.items()}) if tasks else []
    model = {"model_id": X2_CONFIG.model_id, "reasoning_effort": X2_CONFIG.reasoning_effort,
             "runtime_version": X2_CONFIG.runtime_version, "session_mode": X2_CONFIG.session_mode.value}
    return {"schema_version": "1.0", "kind": "X2_FREEZE", "freeze_id": FREEZE_ID, "experiment_id": EXPERIMENT_ID,
            "status": "DRAFT", "decisions": list(DECISIONS), "model": model, "model_calls_before_run": 0,
            "policy": {"version_id": policy.version_id, "path": x1_run._rel(POLICY_PATH), "sha256": policy_hash},
            "public_checks": {"parser": public_frames.PARSER, "profile": public_frames.PROFILE,
                              "docker_image": identity.get("image_id")},
            "curator": {"judge": "evaluation.x1_judge", "x1_freeze_sha256": x1_hash},
            "seeds": {"assignment": x1_run._rel(ASSIGNMENT), "assignment_sha256": assignment_hash,
                      "instructions_sha256": instructions_hash, "intake_sha256": intake_hash,
                      "kits_index_sha256": kits_hash, "source_policy": "condition B, explicit completion, capture",
                      "expected_trigger": {k: list(v) for k, v in x2_seeds.EXPECTED_TRIGGER.items()}},
            "budget": budget(len(tasks)),
            "schedule": {"seed": SEED, "condition_repetitions": CONDITION_REPETITIONS, "slots": planned,
                         "conditions": dict(sorted(Counter(s["condition"] for s in planned).items())),
                         "layers": dict(sorted(Counter(v["layer"] for v in tasks.values()).items()))},
            "tasks": tasks, "missing_rules": list(MISSING_RULES), "code": code_version(),
            "unmet_before_approval": sorted(set(unmet))}


def render(draft: dict) -> bytes:
    return json.dumps(draft, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n"


def write_freeze(seed_kits: Path, path: Path = FREEZE, **kwargs) -> tuple[Path, str]:
    body = render(build_draft(seed_kits, **kwargs))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return path, sha256_bytes(body)


def validate(seed_kits: Path, path: Path = FREEZE, approval: Path = APPROVAL, *, identity: dict | None = None,
             **kwargs) -> dict:
    """The frozen draft, only if it reproduces exactly, has no unmet item and is bound to an approval."""
    if not path.exists():
        raise GateError(["FREEZE_MISSING"])
    frozen = read_regular(path)[0]
    draft = json.loads(frozen)
    unmet = list(draft.get("unmet_before_approval") or [])
    try:
        if render(build_draft(seed_kits, identity=identity, **kwargs)) != frozen:
            unmet.append("FREEZE_NOT_REPRODUCIBLE")
    except (OSError, ValueError) as error:
        unmet.append("FREEZE_INPUTS_UNREADABLE:" + type(error).__name__)
    if not approval.exists():
        unmet.append("EXECUTION_APPROVAL_MISSING")
    else:
        signed = json.loads(read_regular(approval)[0])
        b = draft["budget"]
        if signed.get("approved_freeze_sha256") != sha256_bytes(frozen):
            unmet.append("APPROVAL_NOT_BOUND_TO_FREEZE")
        if ((signed.get("experiment_id"), signed.get("max_extra_payment_krw"), signed.get("max_slots"),
             signed.get("max_total_turns")) != (EXPERIMENT_ID, b["extra_payment_krw"], b["max_slots"], b["max_total_turns"])):
            unmet.append("BUDGET_APPROVAL_MISMATCH")
        if not all((signed.get("joint_approval") or {}).get(role) for role in ("RH", "GR", "CE")):
            unmet.append("JOINT_APPROVAL_MISSING")
    if unmet:
        raise GateError(unmet)
    return draft


def plan_inputs(draft: dict) -> dict:
    inputs = x1_run.plan_inputs({**draft, "schedule": {**draft["schedule"], "b_mode": "seed_branch"}})
    inputs["config"] = {**inputs["config"], "seeds": draft["seeds"], "runtime_session_mode": draft["model"]["session_mode"]}
    return inputs


# ----------------------------------------------------------------------------- seed sources

def prepare_sources(root: Path, manifest, draft: dict, seed_kits: Path, checks: dict, policy) -> dict:
    """One model-free checkpoint source per task, created once and pinned in ``sources.json``."""
    index_path = root / "sources.json"
    index = json.loads(read_regular(index_path)[0]) if index_path.exists() else {"schema_version": "1.0", "tasks": {}}
    runs = root / manifest.output_root
    for task_id, entry in sorted(draft["tasks"].items()):
        pinned = index["tasks"].get(task_id)
        if pinned is None:
            files = read_seed_files(seed_kits, task_id, entry["seed_sha256"])
            _, fixed, repository = main_runner.task_inputs(task_id)
            request = RunRequest(str(uuid4()), task_id, draft["experiment_id"], repository, fixed,
                                 resolve_condition(Condition.B), manifest.config_hash, "research")
            check, allowed = checks[task_id]
            adapter = SourceAdapter(runs, files, "seed-" + entry["seed_sha256"][:32])
            print("X2_SOURCE_START", task_id, entry["layer"], flush=True)
            with TemporaryDirectory(prefix="aah-x2-source-") as temp:
                report = run(request, runtime=adapter, config=X2_CONFIG, public_root=repository.source_path,
                             work_root=Path(temp), results_root=runs, limits=SOURCE_LIMITS, check=check,
                             supplement_cap=draft["budget"]["supplement_cap"], baseline_checks=True,
                             capture_checkpoint=True, policy_version=policy, allowed_paths=allowed)
            body = read_regular(runs / request.run_id / "checkpoint.json")[0] if (
                runs / request.run_id / "checkpoint.json").exists() else None
            if body is None:
                raise ContractError(f"{task_id} seed source stopped without a checkpoint: {report.stop_reason}")
            record = load_record(CheckpointRecord, body)
            pinned = {"source_run_id": request.run_id, "checkpoint_id": record.checkpoint_id,
                      "checkpoint_sha256": sha256_bytes(body), "trigger_ids": list(record.trigger_ids),
                      "remaining_limits": asdict(record.remaining_limits), "source_elapsed_ms": report.elapsed_ms}
            index["tasks"][task_id] = pinned
            index_path.write_bytes(canonical_json_bytes(index))
            print("X2_SOURCE_RECORDED", task_id, ",".join(record.trigger_ids), flush=True)
        record = checkpoint_record(runs, pinned)
        if list(record.trigger_ids) != entry["intake_trigger_ids"] or record.trigger_ids[0] not in \
                x2_seeds.EXPECTED_TRIGGER[entry["layer"]]:
            raise ContractError(f"{task_id} seed source froze another trigger than the intake")
    return index


def checkpoint_record(runs: Path, pinned: dict) -> CheckpointRecord:
    body = read_regular(runs / pinned["source_run_id"] / "checkpoint.json")[0]
    if sha256_bytes(body) != pinned["checkpoint_sha256"]:
        raise ContractError("seed checkpoint differs from sources.json")
    return load_record(CheckpointRecord, body)


# ------------------------------------------------------------------------------------ execute

def execute(seed_kits: Path, curators: dict, *, freeze: Path = FREEZE, approval: Path = APPROVAL,
            live_parent: Path = LIVE_PARENT, identity: dict | None = None, transport=None,
            inherit_console: bool = False) -> dict:
    draft = validate(seed_kits, freeze, approval, identity=identity)
    model = draft["model"]
    if (model["model_id"], model["reasoning_effort"], model["runtime_version"]) != (
            s4.LIVE_CONFIG.model_id, s4.LIVE_CONFIG.reasoning_effort, s4.LIVE_CONFIG.runtime_version):
        raise ContractError("frozen model differs from the verified live configuration")
    policy, policy_hash = load_policy_version(CHECKOUT / draft["policy"]["path"])
    if policy_hash != draft["policy"]["sha256"]:
        raise ContractError("policy file differs from the freeze")
    frozen = draft["tasks"]
    if set(curators) != set(frozen):
        raise ContractError("a curator kit is needed for every frozen task and only those")
    root = checked_path(live_parent / draft["experiment_id"], allow_missing=True)
    root.mkdir(parents=True, exist_ok=True)
    records, inputs, checks = {}, {}, {}
    for task_id, entry in frozen.items():
        if curators[task_id].manifest_hash(root) != entry["curator_manifest_sha256"]:
            raise ContractError(f"{task_id} curator evaluator manifest differs from the freeze")
        records[task_id] = main_runner.load_access_record(CHECKOUT / entry["access_record"],
                                                          sha256=entry["access_record_sha256"], task_id=task_id)
        inputs[task_id] = main_runner.task_inputs(task_id)
        checks[task_id] = policy_inputs(policy, task_id, identity=identity, transport=transport)
        if checks[task_id][1] != tuple(entry["allowed_change_paths"]):
            raise ContractError(f"{task_id} allowed change paths differ from the freeze")
    manifest = runner.plan(root, **plan_inputs(draft))
    slots = runner.pinned(root, manifest.schedule_ref, manifest.schedule_hash)
    if [{k: s[k] for k in ("slot_id", "task_id", "condition", "repetition")} for s in slots] != draft["schedule"]["slots"]:
        raise ContractError("executable schedule differs from the frozen schedule")
    sources = prepare_sources(root, manifest, draft, seed_kits, checks, policy)
    budget_ = draft["budget"]
    run_root, independent = root / manifest.output_root, root / "independent"
    allowed_tasks = frozenset(frozen)

    def launch(slot, run_id, claim):
        _, fixed, repository = inputs[slot.task_id]
        pinned = sources["tasks"][slot.task_id]
        source_dir = run_root / pinned["source_run_id"]
        record = checkpoint_record(run_root, pinned)
        branch = BranchRef(pinned["source_run_id"], record.checkpoint_id, pinned["checkpoint_sha256"], slot.slot_id)
        request = RunRequest(run_id, slot.task_id, draft["experiment_id"], repository, fixed,
                             resolve_condition(slot.condition), manifest.config_hash, "research")
        store = RunStore(run_root / run_id, run_id)
        operator = {"schema_version": "1.0", "slot_id": slot.slot_id, "run_id": run_id, "task_id": slot.task_id,
                    "condition": slot.condition, "launch_attempts": 0, "source_run_id": pinned["source_run_id"],
                    "checkpoint_sha256": pinned["checkpoint_sha256"]}
        limits = Limits(**asdict(record.remaining_limits))
        check, allowed = checks[slot.task_id]

        def prepared(manager, handle, dispatch, unchanged):
            runtime = BranchRuntime(request, handle, store.root, X2_CONFIG, dispatch, live_dev01._event_summary,
                                    live_dev01.EVENT_TYPES, unchanged, experiment_id=draft["experiment_id"],
                                    recovery_cap=budget_["recovery_turns_per_branch"], task_ids=allowed_tasks)
            claim()
            print("X2_SLOT_START", slot.slot_id, slot.task_id, slot.condition, flush=True)
            result = run_prepared_experiment(request, runtime=runtime, config=X2_CONFIG, manager=manager,
                                             handle=handle, store=store, limits=limits, check=check,
                                             supplement_cap=budget_["supplement_cap"], baseline_checks=False,
                                             policy_version=policy, allowed_paths=allowed, branch=branch)
            operator["stop_reason"] = result.stop_reason
            if not unchanged() or result.stop_reason in REVIEW_STOPS:
                raise ContractError(f"X2 slot {slot.slot_id} requires review: {result.stop_reason}")

        work_root = Path(mkdtemp(prefix="aah-x2-live-"))
        try:
            main_runner.run_slot(request, record=records[slot.task_id], work_root=work_root,
                                 artifact_root=store.root / "artifacts", operator=operator, experiment=prepared,
                                 inherit_console=inherit_console, turn_seconds=budget_["turn_ms"] / 1000,
                                 checkpoint=(source_dir, record))
            operator["status"] = "LIVE_RUN_RECORDED"
        finally:
            operator.pop("permission_settings", None)
            store_bytes(store.root, "operator.json", canonical_json_bytes(operator))
            if work_root.exists() and not any(work_root.iterdir()):
                work_root.rmdir()

    def verify_run(slot, run_report, directory):
        entry = json.loads(read_regular(directory / "operator.json")[0])
        if ((entry.get("status"), entry["run_id"], entry["task_id"], entry["condition"], entry["launch_attempts"])
                != ("LIVE_RUN_RECORDED", run_report.run_id, slot.task_id, slot.condition, run_report.turns_used)
                or entry["permission_gate"]["status"] != "MATCH" or entry["snapshot_gate"]["status"] != "MATCH"
                or entry["source_run_id"] != sources["tasks"][slot.task_id]["source_run_id"]):
            raise ContractError(f"X2 slot {slot.slot_id} requires operator review")
        if live_dev01.agent_shell_launch_failures(directory):
            raise ContractError(f"X2 slot {slot.slot_id} agent shell commands could not launch (AGENT_SHELL_UNAVAILABLE)")

    def evaluate(slot, run_report, directory):
        expected = frozen[slot.task_id]["curator_manifest_sha256"]
        request = EvaluationRequest(run_report.run_id, slot.task_id, frozen[slot.task_id]["base_revision"], expected,
                                    run_report.frozen_patch)
        operator_dir = independent / run_report.run_id
        results = operator_dir / "results"
        path = results / f"{run_report.run_id}.json"
        if not path.exists():
            store_bytes(operator_dir, "request.json", dump_record(request))
            curators[slot.task_id].evaluate(operator_dir / "request.json", directory / "artifacts", results)
        verdict = load_record(EvaluationResult, read_regular(path)[0])
        if verdict.private_manifest_hash != expected:
            raise ContractError("curator verdict used a different evaluator manifest")
        print("X2_SLOT_RECORDED", slot.slot_id, slot.task_id, slot.condition, verdict.status, flush=True)
        return verdict

    return runner.execute(root, manifest, launch=launch, evaluate=evaluate, verify_run=verify_run)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("freeze", "status", "execute"))
    parser.add_argument("--seed-kits", type=Path, required=True, help="the X2 seed kits root (outside codexbench)")
    parser.add_argument("--curator-kits", type=Path, help="execute: the X1 kits root (outside codexbench)")
    parser.add_argument("--inherit-console", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.mode == "freeze":
            path, digest = write_freeze(args.seed_kits)
            draft = json.loads(read_regular(path)[0])
            print("X2_FREEZE_DRAFT", x1_run._rel(path), digest, f"tasks={len(draft['tasks'])}",
                  f"slots={len(draft['schedule']['slots'])}", "unmet=" + (",".join(draft["unmet_before_approval"]) or "none"))
            return 0
        if args.mode == "status":
            validate(args.seed_kits)
            print("X2_READY")
            return 0
        if args.curator_kits is None:
            parser.error("execute needs --curator-kits")
        draft = validate(args.seed_kits)
        curators = {t: x1_run.X1Curator(args.curator_kits / t) for t in draft["tasks"]}
        summary = execute(args.seed_kits, curators, inherit_console=args.inherit_console)
    except x1_run.GateError as error:
        print("X2_NOT_READY", " ".join(error.unmet))
        return 2
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print("X2_BLOCKED", str(error) if isinstance(error, ContractError) else type(error).__name__)
        return 2
    evaluated = sum(row["evaluation_status"] in {"PASS", "FAIL"} for row in summary["runs"])
    print("X2_EXECUTE_RECORDED", f"evaluated={evaluated}/{len(summary['runs'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
