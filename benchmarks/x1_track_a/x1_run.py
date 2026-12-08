"""X1 calibration run (DL-039): live access check, freeze draft and execution of A×1 + B×2.

  python -m benchmarks.x1_track_a.x1_run access            # live MXC probe per task, 0 agent turns
  python -m benchmarks.x1_track_a.x1_run freeze            # write the DRAFT freeze manifest
  python -m benchmarks.x1_track_a.x1_run status            # show which execution gates are unmet
  python -m benchmarks.x1_track_a.x1_run execute --curator-kits C:\\x1-kits

``access`` reuses the Main BQ09/BQ10 probe (``access_check``) for every track A task and every
condition, with no model call. ``freeze`` binds every input of the run: task specs, public bases,
public-check environment, curator manifests, access records, inclusion evidence (gate, X0-c
acceptance, reviews), policy ``aah-policy-v3``, model, budget, seeded schedule and code version.
``execute`` refuses to start a Codex process unless the freeze reproduces byte for byte and a
separate approval file is bound to its hash. B slots run their own full recovery (the harness's
checkpoint source mode stops at the first eligible trigger, so it cannot also measure B's
recovery; the trigger and target state are read from the intervention records instead). A slots
run natively.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import mkdtemp

from aah.domain import (ContractError, EvaluationResult, RunRequest, canonical_json_bytes, dump_record, load_record,
                        load_policy_version, resolve_condition, sha256_bytes)
from aah.experiments import runner
from aah.reporting.store import RunStore
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run_prepared_experiment
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, disjoint, read_regular
from benchmarks.main_public import access_check, main_runner, public_frames
from benchmarks.main_public.main_schedule import REVIEW_STOPS, MainRuntime
from benchmarks.main_public.policy_inputs import policy_inputs
from benchmarks.smoke import docker_worker, live_dev01, s4
from benchmarks.x1_track_a import build, preflight
from evaluation import x1_curator, x1_gate
from evaluation.runner import EvaluationRequest


CHECKOUT = preflight.CHECKOUT
EXPERIMENT_ID = FREEZE_ID = "aah-x1-calibration-v1"
FREEZE = CHECKOUT / "configs/x1/aah-x1-calibration-v1-freeze.json"
APPROVAL = CHECKOUT / "configs/x1/aah-x1-calibration-v1-approval.json"
RESULTS = CHECKOUT / "results/x1"
ACCESS_ROOT = RESULTS / "access"
LIVE_PARENT = CHECKOUT / "results/x1-live"
EVIDENCE = {"dev_report": "x1-dev-report.json", "suites_summary": "x1-suites-summary.json",
            "curator_run_1": "x1-curator-run-1.json", "curator_run_2": "x1-curator-run-2.json",
            "x0c_acceptance": "x0c-acceptance.json", "gate": "x1-gate.json", "review_summary": "x1-review-summary.json"}
CONDITION_REPETITIONS = {"A": 1, "B": 2}
SEED = 20261208
SLOT_LIMITS = {"initial_turns_per_slot": 1, "recovery_turns_per_eligible_slot": 2, "wall_ms_per_run": 900_000,
               "turn_ms": 300_000, "cleanup_reserve_ms": 15_000, "max_transitions": 100, "supplement_cap": 2048,
               "extra_payment_krw": 0, "profile": "existing-chatgpt-subscription", "token_limit_mode": "observe_only"}
CODE_ROOTS = ("src/aah", "benchmarks/smoke", "benchmarks/main_public", "benchmarks/x1_track_a", "evaluation")
DECISIONS = ("DL-035", "DL-036", "DL-038", "DL-039")
MISSING_RULES = (
    "Every scheduled slot is reported, run or not; no slot is dropped or re-drawn after results are seen.",
    "A judge result other than PASS/FAIL stays UNVERIFIED and is reported as infrastructure missingness.",
    "A slot that stops for safety, runtime, preparation or artifact reasons halts the schedule for review.",
    "Usage that is not observed stays null; it is never filled with 0.",
)


class GateError(ContractError):
    def __init__(self, unmet):
        super().__init__("X1 execution gates unmet: " + ", ".join(unmet))
        self.unmet = list(unmet)


def _rel(path: Path) -> str:
    return path.resolve().relative_to(CHECKOUT).as_posix()


def _file(path: Path) -> tuple[dict, str]:
    data = read_regular(checked_path(path))[0]
    return json.loads(data), sha256_bytes(data)


def task_ids() -> list[str]:
    return [d.name for d in build.task_dirs()]


# ------------------------------------------------------------------------------------- access

def latest_access(task_id: str, root: Path = ACCESS_ROOT) -> Path | None:
    found = sorted(root.glob(f"{task_id}-*/access.json"))
    return found[-1] if found else None


def run_access(tasks=None, *, root: Path = ACCESS_ROOT, inherit_console: bool = False) -> dict:
    """BQ09/BQ10 live MXC probe per task (A–E, 0 agent turns); tasks with a PASS record are skipped."""
    from datetime import datetime, timezone
    rows = {}
    for task_id in tasks or task_ids():
        existing = latest_access(task_id, root)
        if existing is not None and json.loads(read_regular(existing)[0]).get("status") == "PASS":
            rows[task_id] = "PASS (existing)"
            continue
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        print("X1_ACCESS_START", task_id, flush=True)
        report = access_check.execute(root / f"{task_id}-{stamp}", task_id=task_id, inherit_console=inherit_console)
        rows[task_id] = report["status"]
        print("X1_ACCESS_DONE", task_id, report["status"], flush=True)
        if report["status"] != "PASS":
            break
    return rows


# ------------------------------------------------------------------------------------- freeze

def code_version() -> dict:
    paths = sorted(p for base in CODE_ROOTS for p in (CHECKOUT / base).rglob("*.py") if "__pycache__" not in p.parts)
    files = {p.relative_to(CHECKOUT).as_posix(): sha256_bytes(p.read_bytes().replace(b"\r\n", b"\n")) for p in paths}
    return {"files": len(files), "code_version": sha256_bytes(canonical_json_bytes(files))}


def budget(task_count: int) -> dict:
    initial = task_count * sum(CONDITION_REPETITIONS.values())
    # Only B slots receive external recovery turns; A is native (DL-039).
    recovery = task_count * CONDITION_REPETITIONS["B"] * SLOT_LIMITS["recovery_turns_per_eligible_slot"]
    return {**SLOT_LIMITS, "max_slots": initial, "max_initial_turns": initial, "max_recovery_turns": recovery,
            "max_total_turns": initial + recovery}


def inclusion(results: Path = RESULTS) -> tuple[dict, dict]:
    """All curator-side evidence, checked: X0-c PASS, gate AWAIT_REVIEW and review APPROVE per task."""
    records, hashes = {}, {}
    for name, file in EVIDENCE.items():
        records[name], hashes[name] = _file(results / file)
    if records["x0c_acceptance"].get("status") != "PASS":
        raise ContractError("X0-c acceptance did not pass")
    if records["x0c_acceptance"]["runs_sha256"] != [hashes["curator_run_1"], hashes["curator_run_2"]]:
        raise ContractError("X0-c acceptance was made from other curator runs")
    gate = records["gate"]
    if (gate.get("gate_version") != x1_gate.GATE_VERSION or gate["dev_report_sha256"] != hashes["dev_report"]
            or gate["curator_report_sha256"] != hashes["curator_run_1"]):
        raise ContractError("inclusion gate was made from other reports or another gate version")
    reviews = records["review_summary"]["tasks"]
    included = sorted(t for t, v in gate["tasks"].items()
                      if v["decision"] == "AWAIT_REVIEW" and reviews.get(t, {}).get("status") == "RECORDED"
                      and reviews[t].get("decision") == "APPROVE")
    return {"included": included, "excluded": sorted(set(gate["tasks"]) - set(included)),
            "review_instructions_sha256": records["review_summary"]["instructions_sha256"],
            "evidence_sha256": hashes}, records


def schedule(tasks: dict) -> list[dict]:
    scratch = Path(mkdtemp(prefix="aah-x1-schedule-"))
    try:
        manifest = runner.plan(scratch / "plan", EXPERIMENT_ID, tasks=tasks, repetitions=max(CONDITION_REPETITIONS.values()),
                               seed=SEED, config={}, probe={}, environment_hash="0" * 64, code_version="0" * 64,
                               condition_repetitions=CONDITION_REPETITIONS)
        slots = runner.pinned(scratch / "plan", manifest.schedule_ref, manifest.schedule_hash)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return [{"slot_id": s["slot_id"], "task_id": s["task_id"], "condition": s["condition"],
             "repetition": s["repetition"]} for s in slots]


def build_draft(*, identity: dict | None = None, results: Path = RESULTS, access_root: Path = ACCESS_ROOT) -> dict:
    identity = identity if identity is not None else docker_worker.identity()
    policy, policy_hash = load_policy_version(preflight.POLICY_PATH)
    included, records = inclusion(results)
    chosen = included["included"]
    environment = sha256_bytes(canonical_json_bytes(public_frames.environment_record(identity)))
    curator_tasks = records["curator_run_1"]["tasks"]
    tasks, unmet = {}, []
    for task_id in chosen:
        task, fixed, repository = main_runner.task_inputs(task_id)
        _, _, spec_hash = main_runner.read_task(task_id)
        access = latest_access(task_id, access_root)
        entry = {"repo_id": task.repo_id, "task_family_id": task.task_family_id, "doc_state": task.doc_state,
                 "public_spec_sha256": spec_hash, "base_revision": repository.initial_commit,
                 "fixed_requirements_hash": sha256_bytes(dump_record(fixed)),
                 "allowed_change_paths": list(task.allowed_change_paths),
                 "public_environment_sha256": environment,
                 "curator_manifest_sha256": curator_tasks[task_id]["curator_manifest_sha256"],
                 "reference_variant": curator_tasks[task_id].get("reference_variant"),
                 "access_record": None, "access_record_sha256": None}
        if access is None:
            unmet.append(f"ACCESS_RECORD_MISSING:{task_id}")
        else:
            try:
                main_runner.load_access_record(access, sha256=None, task_id=task_id)
                entry.update(access_record=_rel(access), access_record_sha256=sha256_bytes(read_regular(access)[0]))
            except ContractError:
                unmet.append(f"ACCESS_RECORD_NOT_PASS:{task_id}")
        tasks[task_id] = entry
    planned = schedule({t: {"base": v["base_revision"]} for t, v in tasks.items()})
    model = {"model_id": s4.LIVE_CONFIG.model_id, "reasoning_effort": s4.LIVE_CONFIG.reasoning_effort,
             "runtime_version": s4.LIVE_CONFIG.runtime_version}
    return {"schema_version": "1.0", "kind": "X1_FREEZE", "freeze_id": FREEZE_ID, "experiment_id": EXPERIMENT_ID,
            "status": "DRAFT", "decisions": list(DECISIONS), "model": model, "model_calls_before_run": 0,
            "policy": {"version_id": policy.version_id, "path": _rel(preflight.POLICY_PATH), "sha256": policy_hash},
            "public_checks": {"parser": public_frames.PARSER, "profile": public_frames.PROFILE,
                              "docker_image": identity.get("image_id")},
            "curator": {"judge": "evaluation.x1_judge", "profile": x1_curator.PROFILE},
            "budget": budget(len(tasks)),
            "schedule": {"seed": SEED, "condition_repetitions": CONDITION_REPETITIONS,
                         "b_mode": "full_recovery", "slots": planned,
                         "conditions": dict(sorted(Counter(s["condition"] for s in planned).items()))},
            "inclusion": included,
            "tasks": tasks, "missing_rules": list(MISSING_RULES), "code": code_version(),
            "unmet_before_approval": unmet}


def render(draft: dict) -> bytes:
    return json.dumps(draft, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n"


def write_freeze(path: Path = FREEZE, **kwargs) -> tuple[Path, str]:
    body = render(build_draft(**kwargs))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return path, sha256_bytes(body)


def validate(path: Path = FREEZE, approval: Path = APPROVAL, *, identity: dict | None = None) -> dict:
    """The frozen draft, only if it reproduces exactly, has no unmet item and is bound to an approval."""
    if not path.exists():
        raise GateError(["FREEZE_MISSING"])
    frozen = read_regular(path)[0]
    draft = json.loads(frozen)
    unmet = list(draft.get("unmet_before_approval") or [])
    try:
        if render(build_draft(identity=identity)) != frozen:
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


# ------------------------------------------------------------------------------------ execute

class X1Curator:
    """``evaluation.x1_judge`` in its own process; private suites never enter this process."""

    def __init__(self, kit: Path, *, docker_cli: str | None = None):
        self.kit = checked_path(kit)
        self.task_id = self.kit.name
        disjoint(CHECKOUT, self.kit)
        self.docker = docker_cli or shutil.which("docker")
        if self.docker is None:
            raise ContractError("Docker CLI is unavailable for the curator evaluator")

    def _run(self, args, home: Path):
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
        env.update(PYTHONPATH=os.pathsep.join(map(str, (CHECKOUT / "src", CHECKOUT))),
                   PATH=str(Path(self.docker).resolve().parent), DOCKER_CONFIG=str(home))
        return subprocess.run([sys.executable, "-P", "-S", "-B", "-m", "evaluation.x1_judge", "--kit", str(self.kit),
                               *args], env=env, cwd=CHECKOUT, capture_output=True, check=True, timeout=300)

    def manifest_hash(self, home: Path) -> str:
        words = self._run(["--manifest"], home).stdout.decode("utf-8").split()
        if len(words) != 3 or words[0] != "X1_CURATOR_MANIFEST" or words[1] != self.task_id:
            raise ContractError("curator evaluator did not report a manifest")
        return words[2]

    def evaluate(self, request_path: Path, artifacts: Path, results: Path) -> None:
        self._run(["--request", str(request_path), "--artifacts", str(artifacts), "--results", str(results)],
                  request_path.parent)


def plan_inputs(draft: dict) -> dict:
    tasks = {t: {"base": v["base_revision"], "fixed_hash": v["fixed_requirements_hash"],
                 "evaluator_manifest_hash": v["curator_manifest_sha256"], "task_family_id": v["task_family_id"],
                 "repo_id": v["repo_id"]} for t, v in draft["tasks"].items()}
    config = {"freeze_id": draft["freeze_id"], "model": draft["model"], "budget": draft["budget"],
              "policy": draft["policy"], "public_checks": draft["public_checks"], "curator": draft["curator"],
              "b_mode": draft["schedule"]["b_mode"]}
    environments = {v["public_environment_sha256"] for v in draft["tasks"].values()}
    if len(environments) != 1:
        raise ContractError("included tasks use different public check environments")
    return {"experiment_id": draft["experiment_id"], "tasks": tasks,
            "repetitions": max(draft["schedule"]["condition_repetitions"].values()), "seed": draft["schedule"]["seed"],
            "config": config, "probe": {"access_records": {t: v["access_record_sha256"] for t, v in draft["tasks"].items()},
                                        "model_calls_before_run": 0},
            "environment_hash": environments.pop(), "code_version": draft["code"]["code_version"],
            "condition_repetitions": draft["schedule"]["condition_repetitions"]}


def execute(curators: dict, *, freeze: Path = FREEZE, approval: Path = APPROVAL, live_parent: Path = LIVE_PARENT,
            identity: dict | None = None, transport=None, inherit_console: bool = False) -> dict:
    draft = validate(freeze, approval, identity=identity)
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
    budget_ = draft["budget"]
    run_root, independent = root / "runs", root / "independent"
    allowed_tasks = frozenset(frozen)

    def launch(slot, run_id, claim):
        task, fixed, repository = inputs[slot.task_id]
        request = RunRequest(run_id, slot.task_id, draft["experiment_id"], repository, fixed,
                             resolve_condition(slot.condition), manifest.config_hash, "research")
        store = RunStore(run_root / run_id, run_id)
        operator = {"schema_version": "1.0", "slot_id": slot.slot_id, "run_id": run_id, "task_id": slot.task_id,
                    "condition": slot.condition, "launch_attempts": 0}
        recoveries = budget_["recovery_turns_per_eligible_slot"] if request.policies.external_intervention else 0
        limits = Limits(budget_["wall_ms_per_run"], 1 + recoveries, recoveries, budget_["max_transitions"],
                        budget_["cleanup_reserve_ms"])
        check, allowed = checks[slot.task_id]

        def prepared(manager, handle, dispatch, unchanged):
            runtime = MainRuntime(request, handle, store.root, s4.LIVE_CONFIG, dispatch, live_dev01._event_summary,
                                  live_dev01.EVENT_TYPES, unchanged, experiment_id=draft["experiment_id"],
                                  recovery_cap=recoveries, task_ids=allowed_tasks)
            claim()
            print("X1_SLOT_START", slot.slot_id, slot.task_id, slot.condition, flush=True)
            result = run_prepared_experiment(request, runtime=runtime, config=s4.LIVE_CONFIG, manager=manager,
                                             handle=handle, store=store, limits=limits, check=check,
                                             supplement_cap=budget_["supplement_cap"], baseline_checks=True,
                                             policy_version=policy, allowed_paths=allowed)
            operator["stop_reason"] = result.stop_reason
            if not unchanged() or result.stop_reason in REVIEW_STOPS:
                raise ContractError(f"X1 slot {slot.slot_id} requires review: {result.stop_reason}")

        work_root = Path(mkdtemp(prefix="aah-x1-live-"))
        try:
            main_runner.run_slot(request, record=records[slot.task_id], work_root=work_root,
                                 artifact_root=store.root / "artifacts", operator=operator, experiment=prepared,
                                 inherit_console=inherit_console, turn_seconds=budget_["turn_ms"] / 1000)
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
                or entry["permission_gate"]["status"] != "MATCH" or entry["snapshot_gate"]["status"] != "MATCH"):
            raise ContractError(f"X1 slot {slot.slot_id} requires operator review")
        if live_dev01.agent_shell_launch_failures(directory):
            raise ContractError(f"X1 slot {slot.slot_id} agent shell commands could not launch (AGENT_SHELL_UNAVAILABLE)")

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
        print("X1_SLOT_RECORDED", slot.slot_id, slot.task_id, slot.condition, verdict.status, flush=True)
        return verdict

    return runner.execute(root, manifest, launch=launch, evaluate=evaluate, verify_run=verify_run)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("access", "freeze", "status", "execute"))
    parser.add_argument("--task", action="append", help="access: only these tasks")
    parser.add_argument("--curator-kits", type=Path, help="execute: the X1 kits root (outside codexbench)")
    parser.add_argument("--inherit-console", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.mode == "access":
            rows = run_access(args.task, inherit_console=args.inherit_console)
            passed = sum(v.startswith("PASS") for v in rows.values())
            print("X1_ACCESS", f"{passed}/{len(rows)}", "PASS" if passed == len(rows) == len(args.task or task_ids())
                  else "INCOMPLETE")
            return 0 if passed == len(rows) else 1
        if args.mode == "freeze":
            path, digest = write_freeze()
            draft = json.loads(read_regular(path)[0])
            print("X1_FREEZE_DRAFT", _rel(path), digest, f"tasks={len(draft['tasks'])}",
                  f"slots={len(draft['schedule']['slots'])}", "unmet=" + (",".join(draft["unmet_before_approval"]) or "none"))
            return 0
        if args.mode == "status":
            validate()
            print("X1_READY")
            return 0
        if args.curator_kits is None:
            parser.error("execute needs --curator-kits")
        draft = validate()
        curators = {t: X1Curator(args.curator_kits / t) for t in draft["tasks"]}
        summary = execute(curators, inherit_console=args.inherit_console)
    except GateError as error:
        print("X1_NOT_READY", " ".join(error.unmet))
        return 2
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print("X1_BLOCKED", str(error) if isinstance(error, ContractError) else type(error).__name__)
        return 2
    evaluated = sum(row["evaluation_status"] in {"PASS", "FAIL"} for row in summary["runs"])
    print("X1_EXECUTE_RECORDED", f"evaluated={evaluated}/{len(summary['runs'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
