"""Track B Main analysis (DL-045): the frozen analysis on the 120 slots and the curator verdicts.

Read-only and model-free. Rows come from the frozen schedule (left join) with the slot ledger, each
run's report.json and the curator's EvaluationResult; dispositions, metrics, paired blocks, contrasts
and the cluster bootstrap are the track A Main functions (``analysis.main_analysis``) with the
analysis configuration frozen in ``configs/track_b/aah-track-b-main-v1-freeze.json``.

``--sensitivity candidate-timeout`` re-reads one kind of evaluator INFRA_ERROR as a candidate failure:
``EVALUATOR_TIMEOUT_REVIEW`` on a run whose own public checks also timed out after the agent's
edits. The frozen (primary) result keeps it missing.

    python -m analysis.track_b_main_analysis [--sensitivity candidate-timeout]
"""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from aah.domain import canonical_json_bytes, sha256_bytes
from analysis import main_analysis

ROOT = Path(__file__).resolve().parents[1]
FREEZE = ROOT / "configs" / "track_b" / "aah-track-b-main-v1-freeze.json"
RESULTS = ROOT / "results" / "track-b-main"
FREEZE_SHA256 = "c7433ee1a73c23669e737709674fad43026861698629c213957ee5d6f4395ffd"


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def rows(sensitivity=None):
    data = FREEZE.read_bytes()
    if sha256_bytes(data) != FREEZE_SHA256:
        raise ValueError("the freeze file changed")
    frozen = json.loads(data)
    closing = {}
    for line in (RESULTS / "slots.jsonl").read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        if entry["status"] in ("LIVE_RUN_RECORDED", "REVIEW_REQUIRED"):
            if entry["slot_id"] in closing:
                raise ValueError(f"{entry['slot_id']} closed twice")
            closing[entry["slot_id"]] = entry
    out, reclassified = [], []
    for slot in frozen["schedule"]["slots"]:
        entry = closing.get(slot["slot_id"])
        report = verdict = None
        if entry is not None:
            run = ROOT / entry["output_dir"] / entry["run_id"]
            report = _json(run / "report.json")
            path = RESULTS / "verdicts" / f"{entry['run_id']}.json"
            verdict = _json(path) if path.is_file() else None
        status, code = (verdict or {}).get("status"), (verdict or {}).get("error_code")
        if (sensitivity == "candidate-timeout" and status == "INFRA_ERROR" and code == "EVALUATOR_TIMEOUT_REVIEW"
                and report["public_check_status"] == "TIMEOUT"):
            status, code = "FAIL", "CANDIDATE_TEST_TIMEOUT"
            reclassified.append(slot["slot_id"])
        disposition, reason, y = main_analysis.resolve_disposition(
            entry, report, None if verdict is None else SimpleNamespace(status=status, error_code=code))
        tokens = None if report is None else report["usage_summary"].get("observed_model_tokens")
        if entry is not None and verdict is not None and (
                verdict["run_id"] != entry["run_id"] or verdict["task_id"] != slot["task_id"]
                or verdict["patch_hash"] != report["frozen_patch"]["patch_hash"]):
            disposition, reason, y = "PENDING_REVIEW", "BINDING_MISMATCH", None
        out.append({
            "slot_id": slot["slot_id"], "experiment_id": frozen["experiment_id"], "protocol": "main",
            "task_id": slot["task_id"], "task_family_id": slot["task_id"], "repo_id": slot["task_id"],
            "condition": slot["condition"], "repetition": slot["repetition"],
            "selected_run_id": entry and entry["run_id"], "disposition": disposition, "reason_code": reason, "y": y,
            "stop_reason": report and report["stop_reason"], "evaluation_status": status,
            "patch_hash": verdict and verdict["patch_hash"], "model_tokens": tokens,
            "token_coverage": None if report is None else ("observed" if tokens is not None else "unknown"),
            "runtime_ms": report and report["elapsed_ms"], "evaluator_ms": verdict and verdict["duration_ms"],
            "turns": report and report["turns_used"], "recoveries_delivered": report and report["recoveries_delivered"],
            "public_check_status": report and report["public_check_status"],
        })
    return out, frozen["analysis"], reclassified


def analyze(sensitivity=None):
    table, config, reclassified = rows(sensitivity)
    return {"schema_version": "1.0", "freeze_sha256": FREEZE_SHA256, "sensitivity": sensitivity,
            "reclassified_slots": reclassified, "config_sha256": sha256_bytes(canonical_json_bytes(config)),
            "conditions": main_analysis.condition_metrics(table),
            "contrasts": main_analysis.compute_contrasts(table, config), "rows": table}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sensitivity", choices=("candidate-timeout",))
    args = parser.parse_args(argv)
    result = analyze(args.sensitivity)
    name = "analysis" + (f"-{args.sensitivity}" if args.sensitivity else "") + ".json"
    target = RESULTS / "analysis" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(canonical_json_bytes(result))
    print("TRACK_B_MAIN_ANALYSIS", target.relative_to(ROOT).as_posix(), sha256_bytes(target.read_bytes()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
