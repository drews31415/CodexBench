"""Track B Main (DL-045): the frozen A–E schedule on the eight SWE-bench-Live tasks.

    python -m benchmarks.track_b.main freeze    --codex-linux <path>
    python -m benchmarks.track_b.main preflight --codex-linux <path>
    python -m benchmarks.track_b.main status
    python -m benchmarks.track_b.main execute   --codex-linux <path> --freeze <sha256> [--count N]

``freeze`` writes ``configs/track_b/aah-track-b-main-v1-freeze.json``: the schedule, one plan hash per
(task, condition) from ``dev_live.plan_record`` (so any code, image, binary, policy or budget change
breaks the freeze), the curator manifest hashes and the analysis configuration. ``preflight`` runs
the model-free preflight for every plan that has none. ``execute`` runs the next pending slots in
schedule order through ``dev_live.run`` (live model calls: run only by the user). After each recorded
slot it writes the ``EvaluationRequest`` for the curator to ``results/track-b-main/requests/``.

Slot rules (frozen with the schedule):
- ``LIVE_RUN_RECORDED`` and ``REVIEW_REQUIRED`` close the slot; ``REVIEW_REQUIRED`` also stops the batch.
- ``BLOCKED`` before any model call (``launch_attempts`` 0) leaves the slot pending and stops the batch.
- ``BLOCKED`` after a model call is recorded as an infrastructure failure, its cost is kept, and the
  slot is run once more as a replacement; a second such failure closes the slot as missing.
"""

import argparse
from dataclasses import asdict
import os
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import sys

from aah.domain import ContractError, canonical_json_bytes, dump_record, sha256_bytes
from aah.workspace.patch import store_bytes
from benchmarks.track_b import dev_live, public

ROOT = public.ROOT
FREEZE = ROOT / "configs" / "track_b" / "aah-track-b-main-v1-freeze.json"
RESULTS = dev_live.EXPERIMENTS["main"][1]
LEDGER = RESULTS / "slots.jsonl"
CONDITIONS = "ABCDE"
REPETITIONS = 3
SEED = 20261210
# Reported by the curator session on 2026-12-10 (evaluator commit 221694d, DL-044).
CURATOR_MANIFESTS = {
    "SWELIVE-P01": "0999575482445ec20cc09d084c2947f0ea5f3745ac1701cd2c1890a59f7b3d95",
    "SWELIVE-P03": "055fa8613cff65b87bd4a34e5bd2e3714c47e6abd002e5ce518fad44c37271a3",
    "SWELIVE-P04": "5af6d180b00a9e6e9affd9b1402157d39178463c02034a3c3a52e420288eac5e",
    "SWELIVE-P05": "2dc2fda7ea51f1dffc43696bd83236593a5fbee682646102ca5b2dd62891bc4a",
    "SWELIVE-P06": "10d66511c308f7e42270d30d91d5fd68b1b3ce8aceb8a3bf2a8d0691e875cbeb",
    "SWELIVE-P07": "87ed40a265af0d5df69afeb845fbfd1dd70700e951b9f8813a40d823335149b7",
    "SWELIVE-P08": "e9ae5f9d836546cb9a5d148cfd2417bcde648ee5ed31e1e76b6e80c5109bfa2e",
    "SWELIVE-P09": "5dcf02e83e9ef7e5e04da4b2a701ba8b911b33ba8d3aac7d4da8a662a8a28b31",
}
# The track A Main analysis (EVALUATION_PROTOCOL §11), with the task as the cluster: each track B
# task is its own family.
ANALYSIS = {
    "schema_version": "1.0", "analysis_seed": 20261126, "interpretation": "exploratory",
    "bootstrap": {"cluster_key": "task_id", "confidence": 0.95, "interval": "percentile", "iterations": 10000,
                  "min_clusters_for_interval": 2, "undefined_cps_policy": "withhold_finite_interval"},
    "missing": {"infrastructure_replacement_limit": 1, "never_impute_cost_as_zero": True},
    "optional_inference": {"multiple_comparison": None, "noninferiority_margin": None, "significance_tests": "none"},
    "primary_blocks": "complete", "primary_contrasts": ["P-R1", "P-R3"], "p_r3_interval": "not_approved_exploratory",
    "secondary_contrasts": ["E-B", "C-B", "D-B", "E-C", "E-D", "E-A", "CTX_MAIN", "GRAPH_MAIN", "INTERACTION"],
    "reported_limits": {"public_check_blind_spot": "SWELIVE-P06 (A x1: public PASS, hidden FAIL)",
                        "tasks": 8, "repositories": 4, "b3_target_missed": True},
}


def schedule():
    """Repetition-major blocks; within each (repetition, task) block the five conditions in seeded order."""
    rng, slots = random.Random(SEED), []
    for repetition in range(1, REPETITIONS + 1):
        for task in public.candidate_ids():
            for condition in rng.sample(CONDITIONS, len(CONDITIONS)):
                slots.append({"slot_id": f"slot-{len(slots) + 1:04d}", "repetition": repetition, "task_id": task,
                              "condition": condition})
    return slots


def manifest(codex_linux):
    plans, code = {}, set()
    for task in public.candidate_ids():
        for condition in CONDITIONS:
            plan, _ = dev_live.plan_record(codex_linux, condition, task, "main")
            plans.setdefault(task, {})[condition] = sha256_bytes(canonical_json_bytes(plan))
            code.add(plan["code_sha256"])
    if set(CURATOR_MANIFESTS) != set(public.candidate_ids()) or len(code) != 1:
        raise ContractError("the freeze needs one code version and a curator manifest per task")
    limits = {c: asdict(l) | {"recovery_cap": cap} for c, (l, cap) in dev_live.EXPERIMENTS["main"][2].items()}
    return {"schema_version": "1.0", "freeze_id": "aah-track-b-main-v1", "decision": "DL-045",
            "experiment_id": dev_live.EXPERIMENTS["main"][0], "code_sha256": code.pop(),
            "model": {"model_id": dev_live.live_dev01.MODEL, "reasoning_effort": dev_live.live_dev01.EFFORT,
                      "runtime_version": "0.166.0", "session_mode": "SAME_SESSION",
                      "profile": "existing-chatgpt-subscription", "token_limit_mode": "observe_only"},
            "budget": {"conditions": limits, "turn_seconds": dev_live.TURN_SECONDS,
                       "supplement_cap": dev_live.SUPPLEMENT_CAP, "initial_turns_per_slot": 1},
            "slot_rules": {"pre_model_blocked": "pending_and_stop", "review_required": "close_and_stop",
                           "model_blocked_replacements": 1},
            "plans": plans, "evaluator": {"profile": "track-b-curator-docker-v1", "commit": "221694d",
                                          "manifests": CURATOR_MANIFESTS},
            "analysis": ANALYSIS, "schedule": {"seed": SEED, "repetitions": REPETITIONS, "slots": schedule()}}


def load_freeze(expected=None):
    data = FREEZE.read_bytes()
    digest = sha256_bytes(data)
    if expected is not None and expected != digest:
        raise ContractError(f"--freeze does not name the current freeze file ({digest})")
    return json.loads(data), digest


def ledger():
    if not LEDGER.is_file():
        return []
    return [json.loads(line) for line in LEDGER.read_text(encoding="utf-8").splitlines() if line.strip()]


def slot_state(entries):
    """slot_id -> (closed, model-call BLOCKED attempts)."""
    state = {}
    for entry in entries:
        closed, failures = state.get(entry["slot_id"], (False, 0))
        if entry["status"] in ("LIVE_RUN_RECORDED", "REVIEW_REQUIRED"):
            closed = True
        elif entry["status"] == "BLOCKED" and entry["launch_attempts"]:
            failures += 1
            closed = closed or failures > 1
        state[entry["slot_id"]] = (closed, failures)
    return state


def verified_plans():
    found = set()
    for path in RESULTS.glob("preflight-*/operator.json"):
        record = json.loads(path.read_bytes())
        if record.get("status") == "MODEL_FREE_VERIFIED":
            found.add(record.get("plan_sha256"))
    return found


def write_request(operator, task):
    from evaluation.track_b_curator import dev_request
    run_dir = ROOT / operator["output_dir"] / operator["run_id"]
    request = dev_request(run_dir, task, CURATOR_MANIFESTS[task])
    store_bytes(RESULTS / "requests", f"{operator['run_id']}.json", dump_record(request))


def execute(codex_linux, freeze_sha256, count, auth):
    frozen, _ = load_freeze(freeze_sha256)
    if canonical_json_bytes(manifest(codex_linux)) != FREEZE.read_bytes():
        raise ContractError("the code, plans or schedule no longer match the freeze")
    missing = {p for t in frozen["plans"].values() for p in t.values()} - verified_plans()
    if missing:
        raise ContractError(f"{len(missing)} frozen plans have no MODEL_FREE_VERIFIED preflight")
    state = slot_state(ledger())
    pending = [s for s in frozen["schedule"]["slots"] if not state.get(s["slot_id"], (False, 0))[0]]
    for slot in pending[:count]:
        plan = frozen["plans"][slot["task_id"]][slot["condition"]]
        print("TRACK_B_MAIN_SLOT", slot["slot_id"], slot["task_id"], slot["condition"], flush=True)
        operator = dev_live.run("execute", codex_linux, slot["condition"], plan, auth, slot["task_id"], "main",
                                reraise=False)
        entry = {"slot_id": slot["slot_id"], "task_id": slot["task_id"], "condition": slot["condition"],
                 "run_id": operator["run_id"], "output_dir": operator["output_dir"], "status": operator["status"],
                 "launch_attempts": operator.get("launch_attempts", 0), "error": operator.get("error"),
                 "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with LEDGER.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
        if operator["status"] == "LIVE_RUN_RECORDED":
            write_request(operator, slot["task_id"])
            continue
        print("TRACK_B_MAIN_STOPPED", slot["slot_id"], operator["status"], operator.get("error") or "", flush=True)
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("freeze", "preflight", "status", "execute"))
    parser.add_argument("--codex-linux", type=Path)
    parser.add_argument("--freeze", help="execute: the freeze file SHA-256")
    parser.add_argument("--count", type=int, default=1, help="execute: at most this many pending slots")
    parser.add_argument("--auth", type=Path, default=Path(os.environ.get(
        "CODEX_HOME", Path.home() / ".codex")) / "auth.json")
    args = parser.parse_args(argv)
    if args.mode != "status" and args.codex_linux is None:
        parser.error(f"{args.mode} needs --codex-linux")
    if args.mode == "freeze":
        FREEZE.parent.mkdir(parents=True, exist_ok=True)
        FREEZE.write_bytes(canonical_json_bytes(manifest(args.codex_linux)))
        print("TRACK_B_MAIN_FREEZE", sha256_bytes(FREEZE.read_bytes()), FREEZE.relative_to(ROOT).as_posix())
        return 0
    if args.mode == "preflight":
        frozen, _ = load_freeze()
        done = verified_plans()
        failed = 0
        for task, plans in frozen["plans"].items():
            for condition, plan in plans.items():
                if plan in done:
                    continue
                operator = dev_live.run("preflight", args.codex_linux, condition, None, None, task, "main",
                                        reraise=False)
                failed += operator["status"] != "MODEL_FREE_VERIFIED"
        print("TRACK_B_MAIN_PREFLIGHT", "failed", failed)
        return 1 if failed else 0
    if args.mode == "status":
        frozen, digest = load_freeze()
        state = slot_state(ledger())
        closed = sum(1 for s in frozen["schedule"]["slots"] if state.get(s["slot_id"], (False, 0))[0])
        print("TRACK_B_MAIN_STATUS", digest, "closed", closed, "of", len(frozen["schedule"]["slots"]))
        return 0
    if args.freeze is None or args.count < 1:
        parser.error("execute needs --freeze and a positive --count")
    return execute(args.codex_linux, args.freeze, args.count, args.auth)


if __name__ == "__main__":
    sys.exit(main())
