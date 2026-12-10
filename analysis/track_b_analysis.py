"""Track B Main (DL-045) re-aggregation and public export (model-free, read-only on results/).

Track B keeps its records in a different layout from the track A runner: the frozen schedule lives in
``configs/track_b/aah-track-b-main-v1-freeze.json``, the slot ledger in ``results/track-b-main/slots.jsonl``,
each run under ``<output_dir>/<run_id>/`` and the curator's ``EvaluationResult`` records in
``results/track-b-main/verdicts/<run_id>.json``. This module turns that layout into the same rows that
``analysis.main_analysis.ingest`` produces and reuses its metrics, paired blocks and cluster bootstrap with
the analysis configuration frozen in the freeze file (task = cluster).

Verdicts arrive one by one. A slot without a verdict stays ``PENDING_REVIEW`` (y = null): it counts as
missing in every denominator and keeps its task out of the complete paired blocks, so partial numbers are
never filled in. Re-running on more verdicts only replaces values; the export shape does not change.

    python -m analysis.track_b_analysis status
    python -m analysis.track_b_analysis analyze --output results/analysis/aah-track-b-main-v1 [--verify]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from aah.domain import EvaluationResult, canonical_json_bytes, load_record, sha256_bytes
from aah.domain.report import RunReport
from aah.reporting.store import read_report
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, read_regular

from analysis import main_analysis as ma
from analysis import submission_bundle as sb

CHECKOUT = sb.CHECKOUT
FREEZE = Path("configs/track_b/aah-track-b-main-v1-freeze.json")
CANDIDATES = Path("configs/followup/swe-bench-live-candidates.json")
RAW = Path("results/track-b-main")
CLOSING = ("LIVE_RUN_RECORDED", "REVIEW_REQUIRED")


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def freeze_config(root: Path = CHECKOUT, freeze: Path = FREEZE) -> dict:
    return _json(root / freeze)["analysis"]


def task_metadata(root: Path = CHECKOUT) -> dict[str, dict]:
    """Public fields of each candidate (SWE-bench-Live instance, repository, issue title)."""
    out = {}
    for c in _json(root / CANDIDATES)["candidates"]:
        out[c["candidate_id"]] = {"task_family_id": c["candidate_id"], "repo_id": c.get("repo_id"),
                                  "upstream_id": c.get("upstream_id"), "issue_title": c.get("issue_title"),
                                  "issue_kind": c.get("issue_kind")}
    return out


def closing_entries(raw: Path) -> dict[str, dict]:
    """slot_id -> the ledger entry that closed the slot (a recorded run). Pre-model BLOCKED lines are skipped."""
    out = {}
    ledger = raw / "slots.jsonl"
    if not ledger.is_file():
        return out
    for line in ledger.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if entry["status"] in CLOSING:
            out[entry["slot_id"]] = entry
    return out


def ingest(root: Path = CHECKOUT, *, raw: Path = RAW, freeze: Path = FREEZE):
    """Left-join the frozen schedule to the ledger, run reports and curator verdicts; (rows, inputs, meta)."""
    root = checked_path(root)
    inputs = {}

    def read(path: Path) -> bytes:
        data = read_regular(path)[0]
        inputs[path.relative_to(root).as_posix()] = sha256_bytes(data)
        return data

    frozen = json.loads(read(root / freeze))
    read(root / raw / "slots.jsonl")
    tasks = task_metadata(root)
    closed = closing_entries(root / raw)
    rows, seen = [], set()
    for slot in frozen["schedule"]["slots"]:
        entry = closed.get(slot["slot_id"])
        report = verdict = None
        run_id = entry["run_id"] if entry else None
        if entry is not None:
            if run_id in seen or entry["task_id"] != slot["task_id"] or entry["condition"] != slot["condition"]:
                raise ma.ContractError(f"{slot['slot_id']}: duplicate or foreign ledger entry")
            seen.add(run_id)
            out_root = root / entry["output_dir"]
            if (out_root / run_id / "report.json").exists():
                read(out_root / run_id / "report.json")
                report = load_record(RunReport, read_report(out_root, run_id))
            verdict_path = root / raw / "verdicts" / f"{run_id}.json"
            if verdict_path.exists():
                verdict = load_record(EvaluationResult, read(verdict_path))
        disposition, reason, y = ma.resolve_disposition(run_id, report, verdict)
        if report is not None and str(report.condition) != slot["condition"]:
            disposition, reason, y = "PENDING_REVIEW", "CONDITION_MISMATCH", None
        if verdict is not None and (verdict.run_id != run_id or verdict.task_id != slot["task_id"] or (
                report is not None and report.frozen_patch is not None
                and verdict.patch_hash != report.frozen_patch.patch_hash)):
            disposition, reason, y = "PENDING_REVIEW", "BINDING_MISMATCH", None
        usage = report.usage_summary if report is not None else {}
        tokens = usage.get("observed_model_tokens") if report is not None else None
        meta = tasks.get(slot["task_id"], {})
        rows.append({
            "slot_id": slot["slot_id"], "experiment_id": frozen["experiment_id"], "protocol": "TRACK_B_MAIN",
            "task_id": slot["task_id"], "task_family_id": meta.get("task_family_id", slot["task_id"]),
            "repo_id": meta.get("repo_id", slot["task_id"]), "condition": slot["condition"],
            "repetition": slot["repetition"], "selected_run_id": run_id,
            "disposition": disposition, "reason_code": reason, "y": y,
            "stop_reason": str(report.stop_reason) if report is not None else None,
            "evaluation_status": str(verdict.status) if verdict is not None else None,
            "patch_hash": verdict.patch_hash if verdict is not None else None,
            "model_tokens": tokens,
            "token_coverage": None if report is None else ("observed" if tokens is not None else "unknown"),
            "runtime_ms": report.elapsed_ms if report is not None else None,
            "evaluator_ms": verdict.duration_ms if verdict is not None else None,
            "turns": report.turns_used if report is not None else None,
            "recoveries_delivered": report.recoveries_delivered if report is not None else None,
            "output_dir": entry["output_dir"] if entry else None,
        })
    return rows, dict(sorted(inputs.items())), frozen


def progress(rows) -> dict:
    planned = len(rows)
    attempted = sum(r["selected_run_id"] is not None for r in rows)
    evaluated = sum(r["evaluation_status"] is not None for r in rows)
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["disposition"]] = counts.get(r["disposition"], 0) + 1
    return {"planned": planned, "attempted": attempted, "evaluated": evaluated,
            "dispositions": dict(sorted(counts.items())), "open_slots": planned - evaluated,
            "complete": evaluated == planned}


def analyze(root: Path = CHECKOUT, **kwargs) -> dict:
    """The five frozen analysis outputs (same files and fields as main_analysis.analyze)."""
    rows, inputs, frozen = ingest(root, **kwargs)
    config = frozen["analysis"]
    config_sha = sha256_bytes(canonical_json_bytes(config))
    public_rows = [{k: v for k, v in r.items() if k != "output_dir"} for r in rows]
    metrics = ma.condition_metrics(public_rows)
    contrasts = ma.compute_contrasts(public_rows, config)
    summary_rows = [{"metric_id": key, "condition": c, "value": value}
                    for c, values in metrics.items() for key, value in values.items()
                    if not isinstance(value, (list, dict))]
    contrast_fields = ("contrast_id", "unit", "n_tasks", "n_clusters", "effect", "ci_lower", "ci_upper",
                       "undefined_replicates", "interpretation_status")
    files = {
        "run_status.csv": ma._csv(public_rows, ma.RUN_STATUS_FIELDS),
        "metric_summary.csv": ma._csv(summary_rows, ("metric_id", "condition", "value")),
        "paired_contrasts.csv": ma._csv(contrasts, contrast_fields),
        "analysis_sets.json": canonical_json_bytes({c["contrast_id"]: {
            "conditions": c["conditions"], "excluded_tasks": c["excluded_tasks"],
            "config_sha256": config_sha} for c in contrasts}),
    }
    result = {
        "schema_version": "1.0", "experiment_id": frozen["experiment_id"], "config": config,
        "config_sha256": config_sha,
        "code_sha256": sha256_bytes(Path(__file__).read_bytes().replace(b"\r\n", b"\n")),
        "inputs": inputs, "input_set_sha256": sha256_bytes(canonical_json_bytes(inputs)),
        "dispositions": {d: sum(r["disposition"] == d for r in rows) for d in sorted({r["disposition"] for r in rows})},
        "progress": progress(rows),
        "conditions": metrics, "contrasts": contrasts,
        "outputs": {name: sha256_bytes(data) for name, data in files.items()},
    }
    files["analysis.json"] = canonical_json_bytes(result)
    result["files"] = files
    result["rows"] = rows
    result["freeze"] = frozen
    return result


def write(result: dict, output: Path) -> Path:
    output = checked_path(output, allow_missing=True)
    for name, data in result["files"].items():
        store_bytes(output, name, data)
    return output / "analysis.json"


# ---------------------------------------------------------------- public export (whitelist)

GRAPH_WARNINGS_KEPT = 10


def slim_graph(detail: dict | None) -> dict | None:
    """The diagnosis neighbourhood of a run-time coupled graph.

    SWE-bench-Live repositories give Repository Graphs of ~15,000 nodes; embedding every one per diagnosis
    would make the page hundreds of MB. Kept: every non-repository node (execution evidence), the trace
    anchors, path nodes and candidates, both ends of cross-graph edges, and the CONTAINS ancestors (file,
    class) of each kept code node; edges whose two ends are kept. Totals of the original are recorded.
    """
    if not detail:
        return detail
    nodes, edges = detail.get("nodes") or [], detail.get("edges") or []
    trace = detail.get("trace") or {}
    keep = {n["id"] for n in nodes if n.get("namespace") != "repo"}
    keep |= set(trace.get("anchor_ids") or [])
    keep |= {c["id"] for c in trace.get("candidates") or [] if c.get("id")}
    for p in trace.get("paths") or []:
        keep |= set(p.get("nodes") or [])
    for e in edges:
        if e.get("cross"):
            keep |= {e["source"], e["target"]}
    parents = {}
    for e in edges:
        if e.get("relation") == "CONTAINS":
            parents.setdefault(e["target"], []).append(e["source"])
    frontier = list(keep)
    while frontier:
        child = frontier.pop()
        for parent in parents.get(child, []):
            if parent not in keep:
                keep.add(parent)
                frontier.append(parent)
    warnings = detail.get("warnings") or []
    return {**detail,
            "nodes": [n for n in nodes if n["id"] in keep],
            "edges": [e for e in edges if e["source"] in keep and e["target"] in keep],
            "warnings": warnings[:GRAPH_WARNINGS_KEPT],
            "slimmed": {"nodes_total": len(nodes), "edges_total": len(edges), "warnings_total": len(warnings),
                        "rule": "diagnosis neighbourhood: execution nodes, trace anchors/paths/candidates, "
                                "cross-graph edge ends and their CONTAINS ancestors"}}


def build_export(root: Path, experiment_id: str, spec: dict) -> tuple[dict, dict[str, bytes], dict, dict]:
    """(export, analysis files, source inputs, progress) in the same shape as submission_bundle.extract_experiment."""
    raw, freeze = Path(spec["raw"]), Path(spec["freeze"])
    result = analyze(root, raw=raw, freeze=freeze)
    rows, frozen, files = result["rows"], result["freeze"], result["files"]
    if frozen["experiment_id"] != experiment_id:
        raise sb.BundleError(f"{freeze}: experiment {frozen['experiment_id']} is not {experiment_id}")
    reader = sb.Reader(root)
    freeze_bytes = reader.bytes(freeze.as_posix())
    runs = {}
    for row in rows:
        run_id = row["selected_run_id"]
        if run_id is None:
            continue
        verdict = f"{raw.as_posix()}/verdicts/{run_id}.json"
        run = sb.extract_run(reader, f"{row['output_dir']}/{run_id}",
                             verdict_rel=verdict if reader.exists(verdict) else None)
        for item in run["interventions"]:
            item["graph_detail"] = slim_graph(item.get("graph_detail"))
        run["slot_id"] = row["slot_id"]
        run["repetition"] = row["repetition"]
        runs[run_id] = run
    slots = [{**{k: v for k, v in r.items() if k != "output_dir"},
              "first_turn_public": (runs.get(r["selected_run_id"]) or {}).get("first_turn_public"),
              "final_public": ((runs.get(r["selected_run_id"]) or {}).get("report") or {}).get("public_check_status"),
              "changed_paths": len(((runs.get(r["selected_run_id"]) or {}).get("report") or {}).get("changed_paths") or [])}
             for r in rows]
    tasks = task_metadata(root)
    analysis = json.loads(files["analysis.json"].decode("utf-8"))
    budget = frozen.get("budget") or {}
    per = budget.get("conditions") or {}
    recovering = per.get("E") or {}
    out = {
        "experiment_id": experiment_id, "validity": None, "role": spec.get("role", "main_result"),
        "log_ids": spec.get("log_ids", []), "report_ref": spec.get("report_ref"),
        "public_dir": f"experiments/{experiment_id}",
        "meta": {
            "track": "B", "benchmark": "SWE-bench-Live", "protocol": "TRACK_B_MAIN",
            "repetitions": frozen["schedule"]["repetitions"], "conditions": sorted(per) or list(ma.CONDITIONS),
            "execution_order_seed": frozen["schedule"]["seed"], "code_version": frozen.get("code_sha256"),
            "decision": frozen.get("decision"), "freeze_id": frozen.get("freeze_id"),
            "model": {**(frozen.get("model") or {}), "adapter": "codex-cli"},
            "budget": {"wall_ms_per_run": recovering.get("wall_ms"), "native_turn_ms": (budget.get("turn_seconds") or 0) * 1000 or None,
                       "supplement_cap": budget.get("supplement_cap"),
                       "token_limit_mode": (frozen.get("model") or {}).get("token_limit_mode"),
                       "cleanup_reserve_ms": recovering.get("cleanup_reserve_ms"),
                       "max_transitions": recovering.get("max_transitions"),
                       "max_initial_turns": budget.get("initial_turns_per_slot"),
                       "max_turns_by_condition": {c: v.get("max_turns") for c, v in sorted(per.items())},
                       "max_recoveries_by_condition": {c: v.get("max_recoveries") for c, v in sorted(per.items())}},
            "freeze": {"path": freeze.as_posix(), "sha256": sb.sha256(freeze_bytes), "decision": frozen.get("decision")},
            "approval": None,
            "analysis": {"analysis_json_sha256": sb.sha256(files["analysis.json"]),
                         "config_sha256": analysis.get("config_sha256"), "code_sha256": analysis.get("code_sha256"),
                         "input_set_sha256": analysis.get("input_set_sha256"), "outputs": analysis.get("outputs"),
                         "bootstrap": (analysis.get("config") or {}).get("bootstrap"),
                         "analysis_seed": (analysis.get("config") or {}).get("analysis_seed"),
                         "interpretation": (analysis.get("config") or {}).get("interpretation")},
        },
        "dispositions": analysis.get("dispositions"),
        "conditions": analysis.get("conditions"),
        "contrasts": analysis.get("contrasts"),
        "tasks": {t: tasks.get(t, {"task_family_id": t, "repo_id": None}) for t in sorted({r["task_id"] for r in rows})},
        "slots": slots,
        "runs": dict(sorted(runs.items())),
    }
    out["derived"] = sb._derived(runs, slots)
    sb.assert_public(out)
    public_files = {name: data for name, data in files.items()}
    inputs = {**reader.inputs, **analysis["inputs"]}
    return out, public_files, dict(sorted(inputs.items())), result["progress"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("status", "analyze"))
    parser.add_argument("--output", type=Path, help="analyze: output folder (e.g. results/analysis/aah-track-b-main-v1)")
    parser.add_argument("--verify", action="store_true", help="analyze: recompute and compare with --output")
    args = parser.parse_args(argv)
    result = analyze(CHECKOUT)
    p = result["progress"]
    if args.mode == "status":
        print("TRACK_B_ANALYSIS", f"evaluated={p['evaluated']}/{p['planned']}", f"attempted={p['attempted']}",
              " ".join(f"{k}={v}" for k, v in p["dispositions"].items()))
        return 0
    if args.output is None:
        parser.error("analyze needs --output")
    if args.verify:
        same = all(read_regular(args.output / name)[0] == data for name, data in result["files"].items())
        print("ANALYSIS_REPRODUCED" if same else "ANALYSIS_MISMATCH", args.output)
        return 0 if same else 1
    print("ANALYSIS_WRITTEN", write(result, args.output), f"evaluated={p['evaluated']}/{p['planned']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
