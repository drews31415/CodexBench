"""X1 task inclusion gate (AMD-02, DL-035) and X0-c judging acceptance test (DL-038).

Reads status records only: the development-side objective report (AMD-01 shape: per variant
``kind`` and ``public_pass``; per task ``checks``) and curator batch reports (AMD-01
``evaluate_kit`` shape). No private suite, source or review text is read here.

  python -m evaluation.x1_gate accept --runs <curator-run-1.json> <curator-run-2.json> --output <file>
  python -m evaluation.x1_gate gate --dev-report <objective-dev.json> --curator-report <curator-run-1.json> \
      [--revisions <revisions.json>] --output <file>

``accept`` compares two curator batch runs over the same kits. Pairs are comparable only when the
task's curator manifest and suite hashes are equal in both runs; the others are listed, not judged.
PASS needs at least ``MIN_JUDGMENTS`` comparable judgments, missing judgments (neither PASS nor FAIL)
at most ``MAX_MISSING_RATE``, and no disagreement between the runs among judged pairs.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping
from pathlib import Path

from aah.domain import ContractError, canonical_json_bytes, sha256_bytes
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, read_regular
from evaluation import amd02_gate


ACCEPTANCE_VERSION = "x0c-acceptance-v1"
GATE_VERSION = "x1-inclusion-gate-v2"
MIN_JUDGMENTS = 40
MAX_MISSING_RATE = 0.05
JUDGED = {"PASS", "FAIL"}
FIELDS = ("status", "functional", "regression", "instruction")
DEV_CHECKS = ("BQ07", "BQ09", "BQ10", "BQ12", "BQ13")
CURATOR_CHECKS = ("BQ02", "BQ03", "BQ05", "BQ08")


def _judgments(task: Mapping) -> dict[str, dict]:
    """Every judgment a curator batch made for one task, keyed by a stable name."""
    rows = {}
    for kind in ("baseline", "reference"):
        for i, judgment in enumerate(task[kind]):
            rows[f"{kind}#{i}"] = judgment
    for name, judgment in task["variants"].items():
        rows[f"variant:{name}"] = judgment
    return rows


def _outcome(judgment: Mapping) -> tuple:
    return tuple(judgment.get(field) for field in FIELDS)


def acceptance(first: Mapping, second: Mapping) -> dict:
    """X0-c: two batch runs of the same kits judge consistently and almost never go missing."""
    runs = (first["tasks"], second["tasks"])
    excluded, total, missing, disagreements = {}, 0, [], []
    for task_id in sorted(set(runs[0]) | set(runs[1])):
        if task_id not in runs[0] or task_id not in runs[1]:
            excluded[task_id] = "TASK_IN_ONE_RUN"
            continue
        a, b = runs[0][task_id], runs[1][task_id]
        if (a["curator_manifest_sha256"], a["suite_sha256"]) != (b["curator_manifest_sha256"], b["suite_sha256"]):
            excluded[task_id] = "SUITE_CHANGED"
            continue
        rows_a, rows_b = _judgments(a), _judgments(b)
        if set(rows_a) != set(rows_b):
            raise ContractError(f"{task_id}: the two runs judged different variants")
        for key in sorted(rows_a):
            total += 2
            unjudged = [run for run, row in (("1", rows_a[key]), ("2", rows_b[key])) if row["status"] not in JUDGED]
            missing.extend(f"{task_id}/{key}@{run}" for run in unjudged)
            if not unjudged and _outcome(rows_a[key]) != _outcome(rows_b[key]):
                disagreements.append(f"{task_id}/{key}")
    rate = len(missing) / total if total else None
    if total < MIN_JUDGMENTS:
        status, reason = "INCOMPLETE", "TOO_FEW_JUDGMENTS"
    elif rate > MAX_MISSING_RATE:
        status, reason = "FAIL", "MISSING_RATE"
    elif disagreements:
        status, reason = "FAIL", "RUNS_DISAGREE"
    else:
        status, reason = "PASS", None
    return {"acceptance_version": ACCEPTANCE_VERSION, "status": status, "reason": reason,
            "judgments": total, "missing": len(missing), "missing_rate": rate, "missing_items": missing,
            "disagreements": disagreements, "excluded_tasks": excluded,
            "limits": {"min_judgments": MIN_JUDGMENTS, "max_missing_rate": MAX_MISSING_RATE}}


def gate_task(dev: Mapping, curator: Mapping, revisions_used: int = 0) -> dict:
    """AMD-02 BQ04·06 plus the remaining objective BQ for one task. Review (BQ14) stays open.

    The alternative the private-suite writer saw as ``reference/`` (``reference_variant``) is not an
    independent alternative, so it is left out of the AMD-02 count; its private judgment still shows
    up in BQ03 through the reference runs.
    """
    reference = curator.get("reference_variant")
    if reference is not None and curator["variants"].get(reference, {}).get("kind") != "alternative":
        raise ContractError(f"reference variant {reference} is not an alternative")
    public = {name: {"kind": v["kind"], "public_pass": v["public_pass"]}
              for name, v in dev["variants"].items() if name != reference}
    private = {name: {"kind": v["kind"], "status": v["status"]}
               for name, v in curator["variants"].items() if name != reference}
    strict = amd02_gate.bq04_06(public, private)
    checks = {}
    for source, names in ((dev["checks"], DEV_CHECKS), (curator["checks"], CURATOR_CHECKS)):
        for name in names:
            if source.get(name) not in JUDGED:
                raise ContractError(f"check {name} is missing or not PASS/FAIL")
            checks[name] = source[name]
    checks["BQ04_06"] = strict["status"]
    failed = sorted(name for name, status in checks.items() if status != "PASS")
    step = amd02_gate.next_step(strict, revisions_used)
    if strict["status"] == "PASS":
        decision = "AWAIT_REVIEW" if not failed else "REVISE" if revisions_used < amd02_gate.MAX_REVISIONS else "HOLD"
    else:
        decision = step
    return {"checks": checks, "failed": failed, "amd02": strict, "reference_variant": reference,
            "revisions_used": revisions_used, "decision": decision}


def gate_all(dev_report: Mapping, curator_report: Mapping, revisions: Mapping[str, int] | None = None,
             *, dev_sha256: str | None = None) -> dict:
    revisions = dict(revisions or {})
    recorded = curator_report.get("dev_report_sha256")
    if dev_sha256 is not None and recorded is not None and recorded != dev_sha256:
        raise ContractError("curator report was made against another development report")
    if set(dev_report["tasks"]) != set(curator_report["tasks"]):
        raise ContractError("development and curator reports cover different tasks")
    if set(revisions) - set(dev_report["tasks"]):
        raise ContractError("revision counts name unknown tasks")
    tasks = {task_id: gate_task(dev_report["tasks"][task_id], curator_report["tasks"][task_id],
                                revisions.get(task_id, 0)) for task_id in sorted(dev_report["tasks"])}
    counts = {}
    for task in tasks.values():
        counts[task["decision"]] = counts.get(task["decision"], 0) + 1
    return {"gate_version": GATE_VERSION, "amd02_gate_version": amd02_gate.GATE_VERSION,
            "decisions": dict(sorted(counts.items())),
            "public_pass_private_fail": {t: v["amd02"]["public_pass_private_fail"] for t, v in tasks.items()},
            "tasks": tasks}


def _load(path: Path) -> tuple[dict, str]:
    data = read_regular(checked_path(path))[0]
    return json.loads(data), sha256_bytes(data)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("accept", "gate"))
    parser.add_argument("--runs", type=Path, nargs=2, help="two curator batch reports of the same kits")
    parser.add_argument("--dev-report", type=Path)
    parser.add_argument("--curator-report", type=Path)
    parser.add_argument("--revisions", type=Path, help="JSON object task_id -> AMD-02 revisions already used")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.mode == "accept":
            if not args.runs:
                raise ContractError("accept needs --runs")
            (first, h1), (second, h2) = (_load(p) for p in args.runs)
            body = {"schema_version": "1.0", "kind": "X0C_ACCEPTANCE", "model_calls": 0,
                    "runs_sha256": [h1, h2], **acceptance(first, second)}
        else:
            if not (args.dev_report and args.curator_report):
                raise ContractError("gate needs --dev-report and --curator-report")
            dev, dev_hash = _load(args.dev_report)
            curator, curator_hash = _load(args.curator_report)
            revisions = _load(args.revisions)[0] if args.revisions else {}
            body = {"schema_version": "1.0", "kind": "X1_INCLUSION_GATE", "model_calls": 0,
                    "dev_report_sha256": dev_hash, "curator_report_sha256": curator_hash,
                    **gate_all(dev, curator, revisions, dev_sha256=dev_hash)}
        output = checked_path(args.output, allow_missing=True)
        store_bytes(output.parent, output.name, canonical_json_bytes(body))
    except (OSError, ValueError, KeyError) as error:
        print("X1_GATE_BLOCKED", str(error) if isinstance(error, ContractError) else type(error).__name__,
              file=sys.stderr)
        return 2
    if args.mode == "accept":
        print("X0C_ACCEPTANCE", body["status"], f"judgments={body['judgments']}", f"missing={body['missing']}",
              f"disagreements={len(body['disagreements'])}", f"excluded={len(body['excluded_tasks'])}")
    else:
        for task_id, task in body["tasks"].items():
            print(task_id, task["decision"], "failed=" + (",".join(task["failed"]) or "none"))
    print("X1_GATE_" + args.mode.upper(), output, sha256_bytes(read_regular(output)[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
