"""X1 track A curator side: kit packing, private-suite batch judging and record summaries.

Same report shapes as ``evaluation.amd01_curator`` (which stays tied to the Main variants and is
not changed), so ``evaluation.x1_gate accept|gate`` reads the output. Private suites are written
by the curator session inside the kit folders; this module never holds or prints their content.
Output records carry statuses, counts and hashes only.

  python -m evaluation.x1_curator pack     --output <kits root outside codexbench> [--reference TASK=VARIANT ...] [TASK ...]
  (curator session writes <task>/curator_tests/*.py and x1-suites/<task>.json)
  python -m evaluation.x1_curator suites   --kits <root> --output <suites-summary.json>
  python -m evaluation.x1_curator evaluate --kits <root> --dev-report <x1-dev-report.json> --output <curator-run-1.json>
  python -m evaluation.x1_curator evaluate --kits <root> --dev-report <x1-dev-report.json> --output <curator-run-2.json>

The AMD-02 revision round is bracketed by a kit hash snapshot:

  python -m evaluation.x1_curator hashes   --kits <root> --output <before-revise.json>
  (separate revise session edits curator_tests and rewrites x1-suites/<task>.json with round REVISE)
  python -m evaluation.x1_curator evaluate --kits <root> --dev-report <...> --before <before-revise.json> --output <file>

After the gate, for tasks in AWAIT_REVIEW (reviewer session writes x1-reviews/<task>.json):

  python -m evaluation.x1_curator reviews  --kits <root> --output <review-summary.json>

The instruction check is the Main rule (existing top-level public functions keep their exact
signature) plus only the task's explicit ``allowed_signature_changes`` from ``task.json``.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from time import monotonic

from aah.domain import ContractError, canonical_json_bytes, sha256_bytes
from aah.workspace import export_revision
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, disjoint, read_regular, read_tree
from benchmarks.smoke import docker_worker
from benchmarks.x1_track_a import build, preflight
from evaluation import source_suites
from evaluation.amd01_curator import _short, kit_hashes
from evaluation.curator_check import SUITES
from evaluation.main_curator import CuratorKit


PROFILE = "x1-curator-docker-v1"
CHECKOUT = Path(__file__).resolve().parents[1]
SUITE_TIMEOUT_SECONDS = 30
SUITE_INSTRUCTIONS = CHECKOUT / "docs/project/X1_CURATOR_SUITE_INSTRUCTIONS.md"
REVIEW_INSTRUCTIONS = CHECKOUT / "docs/project/X1_REVIEW_INSTRUCTIONS.md"
REVIEW_ITEMS = ("BQ01", "BQ04", "BQ05", "BQ11", "X1_STRUCTURE")
SUITE_ROUNDS = ("WRITE", "REVISE")
CHANGE_ACTIONS = ("REMOVED", "NARROWED", "ADDED")
VARIANTS_FOLDER = "x1-variants"
SUITES_FOLDER = "x1-suites"
REVIEWS_FOLDER = "x1-reviews"
KITS_INDEX = "x1-kits.json"
COPIES = {"x1-curator-suite-instructions.md": "suite", "x1-review-instructions.md": "review"}


def _instructions() -> dict[str, Path]:
    return {"suite": SUITE_INSTRUCTIONS, "review": REVIEW_INSTRUCTIONS}


class X1Kit(CuratorKit):
    """Pinned view of one extracted X1 curator kit, bound to the public task package."""

    def __init__(self, kit: Path, *, identity: dict | None = None, root: Path = preflight.ROOT):
        kit = checked_path(kit)
        disjoint(CHECKOUT, kit)
        spec_data = read_regular(kit / "task.json")[0]
        self.task_id = json.loads(spec_data)["task_id"]
        task_dir = root / self.task_id
        if not (task_dir / "task.json").is_file():
            raise ContractError("kit names an unknown X1 task")
        self.task, repo_spec = preflight.load_task(task_dir)
        if spec_data != repo_spec:
            raise ContractError("kit task specification does not match the public task package")
        self.task_dir = task_dir
        self.base = task_dir / "base"
        self.revision = export_revision(self.base)
        if export_revision(kit / "baseline") != self.revision:
            raise ContractError("kit baseline does not match the public task package")
        self.suites = {kind: read_regular(kit / "curator_tests" / name)[0] for kind, name in SUITES.items()}
        self.modules = sorted(p.stem for p in self.base.glob("*.py") if p.is_file() and p.stem.isidentifier())
        self.bundle_hash = sha256_bytes(canonical_json_bytes({k: sha256_bytes(v) for k, v in self.suites.items()}))
        self.environment_hash = sha256_bytes(canonical_json_bytes(source_suites.environment_record(
            identity if identity is not None else docker_worker.identity())))
        self.manifest_hash = sha256_bytes(canonical_json_bytes({
            "profile": PROFILE, "task_id": self.task_id, "public_spec_sha256": sha256_bytes(spec_data),
            "base": self.revision, "suite_sha256": self.bundle_hash, "environment_sha256": self.environment_hash,
            "allowed_paths": list(self.task.allowed_change_paths),
            "allowed_signature_changes": list(self.task.allowed_signature_changes),
        }))

    def judge(self, changed: dict[str, bytes | None], *, transport=None) -> dict:
        """Judge the public base with ``changed`` files overlaid (None deletes a file)."""
        base = {f"{name}.py": read_regular(self.base / f"{name}.py")[0] for name in self.modules}
        implementation = {name: base[f"{name}.py"] for name in self.modules}
        for path, data in changed.items():
            name = Path(path).stem
            if "/" not in path and path.endswith(".py") and name in implementation:
                implementation[name] = data if data is not None else b""
        outcome = {"functional": "NOT_RUN", "regression": "NOT_RUN", "instruction": "NOT_RUN",
                   "status": None, "reason": None}
        signature = preflight.signature_problems(base, changed, self.task.allowances())
        if set(changed) - set(self.task.allowed_change_paths) or signature or not all(implementation.values()):
            outcome.update(instruction="FAIL", status="FAIL", reason="INSTRUCTION_VIOLATION")
            return outcome
        outcome["instruction"] = "PASS"
        try:
            statuses = source_suites.run_suites(implementation, self.suites, monotonic() + SUITE_TIMEOUT_SECONDS,
                                                transport=transport)
        except docker_worker.CleanupUnconfirmed:
            outcome.update(status="INFRA_ERROR", reason="DOCKER_CLEANUP_UNCONFIRMED")
            return outcome
        except (subprocess.TimeoutExpired, TimeoutError):
            outcome.update(status="INFRA_ERROR", reason="EVALUATOR_TIMEOUT_REVIEW")
            return outcome
        except (ContractError, OSError, ValueError, subprocess.SubprocessError):
            outcome.update(status="INFRA_ERROR", reason="EVALUATOR_ENV_ERROR")
            return outcome
        functional, regression = statuses["functional"]["status"], statuses["regression"]["status"]
        status = "PASS" if functional == regression == "PASS" else "FAIL"
        outcome.update(functional=functional, regression=regression, status=status,
                       reason=None if status == "PASS" else
                       "FUNCTIONAL_FAILURE" if functional == "FAIL" else "REGRESSION_FAILURE")
        return outcome


# -- pack ------------------------------------------------------------------------------------

def pack(output: Path, task_ids=None, references: dict[str, str] | None = None, *, root: Path = preflight.ROOT,
         variants_dir: Path = preflight.VARIANTS_DIR) -> dict:
    """Write a kits root: per task ``task.json``, ``baseline/``, ``reference/``, empty ``curator_tests/``;
    beside them the variant sources (curator must not open them; the reviewer uses them for BQ05),
    copies of both instruction files and empty record folders."""
    output = checked_path(output, allow_missing=True)
    disjoint(CHECKOUT, output)
    if output.exists() and any(output.iterdir()):
        raise ContractError("pack output must be a new or empty folder")
    references = dict(references or {})
    dirs = build.task_dirs(root)
    if task_ids:
        unknown = set(task_ids) - {d.name for d in dirs}
        if unknown:
            raise ContractError(f"unknown tasks: {sorted(unknown)}")
        dirs = [d for d in dirs if d.name in set(task_ids)]
    if set(references) - {d.name for d in dirs}:
        raise ContractError("--reference names a task that is not packed")
    instructions = {kind: read_regular(path)[0] for kind, path in _instructions().items()}
    _, manifest_hash = preflight.variants_manifest(root, variants_dir, [d.name for d in dirs])
    index = {"schema_version": "1.0", "profile": "x1-kit-pack-v1", "variants_manifest_sha256": manifest_hash,
             "instructions_sha256": {kind: sha256_bytes(body) for kind, body in instructions.items()}, "tasks": {}}
    for task_dir in dirs:
        task_id = task_dir.name
        spec = read_regular(task_dir / "task.json")[0]
        base = build.repo_files(task_dir / "base")
        variants = preflight.materialize(task_dir, variants_dir)
        alternatives = [v for v in variants if v["kind"] == "alternative"]
        chosen = references.get(task_id, alternatives[0]["name"] if alternatives else None)
        reference = next((v for v in alternatives if v["name"] == chosen), None)
        if reference is None:
            raise ContractError(f"{task_id}: reference must be one of the task's alternatives")
        store_bytes(output / task_id, "task.json", spec)
        for path, body in base.items():
            store_bytes(output / task_id / "baseline", path, body)
            store_bytes(output / task_id / "reference", path, reference["files"].get(path, body))
        (output / task_id / "curator_tests").mkdir()
        listing = {}
        for variant in variants:
            listing[variant["name"]] = {"kind": variant["kind"], "intent": variant["intent"],
                                        "files": sorted(variant["files"])}
            for path, body in variant["files"].items():
                store_bytes(output / VARIANTS_FOLDER / task_id / variant["name"], path, body)
        store_bytes(output / VARIANTS_FOLDER / task_id, "variants.json", canonical_json_bytes(listing))
        index["tasks"][task_id] = {"public_spec_sha256": sha256_bytes(spec),
                                   "baseline": export_revision(output / task_id / "baseline"),
                                   "reference": export_revision(output / task_id / "reference"),
                                   "reference_variant": reference["name"]}
    for name, kind in COPIES.items():
        store_bytes(output, name, instructions[kind])
    for folder in (SUITES_FOLDER, REVIEWS_FOLDER):
        (output / folder).mkdir()
    store_bytes(output, KITS_INDEX, canonical_json_bytes(index))
    return index


# -- evaluate --------------------------------------------------------------------------------

def _kits(root: Path, task_root: Path = preflight.ROOT) -> list[Path]:
    known = {d.name for d in build.task_dirs(task_root)}
    return sorted(p for p in root.iterdir() if p.is_dir() and p.name in known and (p / "task.json").is_file())


def evaluate_kit(kit_dir: Path, *, identity=None, transport=None, root: Path = preflight.ROOT,
                 variants_dir: Path = preflight.VARIANTS_DIR) -> dict:
    """``amd01_curator.evaluate_kit`` shape, with the X1 kit and the Track A variants manifest."""
    kit = X1Kit(kit_dir, identity=identity, root=root)
    base, _ = read_tree(kit.base)
    reference, _ = read_tree(kit_dir / "reference")
    changed = {path: reference[path].data for path in reference if base.get(path) != reference.get(path)}
    baseline = [_short(kit.judge({}, transport=transport)) for _ in range(2)]
    repaired = [_short(kit.judge(changed, transport=transport)) for _ in range(2)]
    variants, reference_variant = {}, None
    for variant in preflight.materialize(kit.task_dir, variants_dir):
        variants[variant["name"]] = {"kind": variant["kind"], **_short(kit.judge(variant["files"], transport=transport))}
        edits = {path: data for path, data in variant["files"].items() if base.get(path) is None or base[path].data != data}
        if variant["kind"] == "alternative" and edits == changed:
            reference_variant = variant["name"]
    alternatives = {n: v for n, v in variants.items() if v["kind"] == "alternative"}
    partials = {n: v for n, v in variants.items() if v["kind"] == "partial"}
    expected_base = {"status": "FAIL", "functional": "FAIL", "regression": "PASS", "instruction": "PASS"}
    checks = {
        "BQ02": "PASS" if all({k: b[k] for k in expected_base} == expected_base for b in baseline) else "FAIL",
        "BQ03": "PASS" if all(r["status"] == "PASS" and r["instruction"] == "PASS" for r in repaired) else "FAIL",
        "BQ08": "PASS" if baseline[0] == baseline[1] and repaired[0] == repaired[1] else "FAIL",
        "BQ05": "PASS" if sum(v["status"] == "FAIL" for v in partials.values()) >= 1 else "FAIL",
        # AMD-02: a failing alternative is never excused by review; x1_gate decides REVISE/HOLD.
        "BQ04_06_objective": "PASS" if all(v["status"] == "PASS" for v in alternatives.values()) else "FAIL",
    }
    hashes = kit_hashes(kit_dir)
    if hashes["suite"] != kit.bundle_hash:
        raise ContractError("curator suite hash differs between readers")
    return {"task_id": kit.task_id, "curator_manifest_sha256": kit.manifest_hash, "suite_sha256": kit.bundle_hash,
            "environment_sha256": kit.environment_hash, "kit_hashes": hashes, "baseline": baseline, "reference": repaired,
            "variants": variants, "alternatives_failed": sorted(n for n, v in alternatives.items() if v["status"] != "PASS"),
            "partials_detected": sum(v["status"] == "FAIL" for v in partials.values()),
            "partials_total": len(partials), "checks": checks,
            # The suite writer saw this alternative as reference/; x1_gate does not count it under AMD-02.
            "reference_variant": reference_variant}


def evaluate_all(kits: Path, dev_report: Path | None, *, before: Path | None = None, identity=None, transport=None,
                 root: Path = preflight.ROOT, variants_dir: Path = preflight.VARIANTS_DIR) -> dict:
    kits = checked_path(kits)
    dirs = _kits(kits, root)
    _, manifest_hash = preflight.variants_manifest(root, variants_dir, [d.name for d in dirs])
    report = {"schema_version": "1.0", "profile": "x1-curator-v1", "amendment": "AMD-02",
              "variants_manifest_sha256": manifest_hash, "model_calls": 0, "tasks": {}}
    snapshot = {}
    if before is not None:
        data = read_regular(checked_path(before))[0]
        snapshot = json.loads(data)
        if snapshot.get("profile") != "x1-kit-hashes-v1":
            raise ContractError("--before is not an X1 kit hash snapshot")
        report["before_snapshot_sha256"] = sha256_bytes(data)
        snapshot = snapshot["tasks"]
    if dev_report is not None:
        data = read_regular(checked_path(dev_report))[0]
        dev = json.loads(data)
        if dev.get("profile") != preflight.PROFILE:
            raise ContractError("development report is not an X1 objective report")
        if dev.get("variants_manifest_sha256") != manifest_hash:
            raise ContractError("development report was made from different variants or tasks")
        report["dev_report_sha256"] = sha256_bytes(data)
        report["dev_checks"] = {t: r["checks"] for t, r in dev["tasks"].items()}
    for kit_dir in dirs:
        print("X1_CURATOR_TASK", kit_dir.name, flush=True)
        entry = report["tasks"][kit_dir.name] = evaluate_kit(kit_dir, identity=identity, transport=transport,
                                                             root=root, variants_dir=variants_dir)
        if before is not None:
            entry["before_hashes"] = snapshot.get(kit_dir.name)
    return report


def hashes_all(kits: Path, root: Path = preflight.ROOT) -> dict:
    kits = checked_path(kits)
    return {"schema_version": "1.0", "profile": "x1-kit-hashes-v1",
            "tasks": {kit_dir.name: kit_hashes(kit_dir) for kit_dir in _kits(kits, root)}}


# -- record summaries (codes, counts and file hashes only) -----------------------------------

def _record(path: Path) -> tuple[dict | None, str | None]:
    if not path.is_file():
        return None, None
    data = read_regular(path)[0]
    try:
        record = json.loads(data)
    except ValueError:
        record = None
    return (record if isinstance(record, dict) else {}), sha256_bytes(data)


def summarize_suites(kits: Path, root: Path = preflight.ROOT) -> dict:
    kits = checked_path(kits)
    instructions = sha256_bytes(read_regular(SUITE_INSTRUCTIONS)[0])
    summary = {"schema_version": "1.0", "profile": "x1-suite-summary-v1", "instructions_sha256": instructions,
               "tasks": {}}
    for kit_dir in _kits(kits, root):
        record, evidence = _record(kits / SUITES_FOLDER / f"{kit_dir.name}.json")
        if record is None:
            summary["tasks"][kit_dir.name] = {"status": "MISSING"}
            continue
        problems = []
        if record.get("task_id") != kit_dir.name:
            problems.append("TASK_ID")
        if record.get("instructions_sha256") != instructions:
            problems.append("INSTRUCTIONS_HASH")
        if not isinstance(record.get("author_model"), str) or not record["author_model"]:
            problems.append("AUTHOR_MODEL")
        if record.get("round") not in SUITE_ROUNDS:
            problems.append("ROUND")
        counts = record.get("assertions")
        if (not isinstance(counts, dict) or set(counts) != set(SUITES)
                or any(type(v) is not int or v < 1 for v in counts.values())):
            problems.append("ASSERTIONS")
        if record.get("self_check") not in ("PASS", "FAIL"):
            problems.append("SELF_CHECK")
        changes = record.get("changes", [])
        if record.get("round") == "REVISE":
            if (not isinstance(changes, list) or not changes
                    or any(not isinstance(c, dict) or c.get("action") not in CHANGE_ACTIONS
                           or c.get("file") not in SUITES.values() or not c.get("test") for c in changes)):
                problems.append("CHANGES")
        if not all((kit_dir / "curator_tests" / name).is_file() for name in SUITES.values()):
            problems.append("SUITE_FILES")
        actions = [c.get("action") for c in changes if isinstance(c, dict)] if isinstance(changes, list) else []
        summary["tasks"][kit_dir.name] = {
            "status": "INVALID" if problems else "RECORDED", "problems": problems,
            "author_id": f"ai-suite:{record.get('author_model')}", "evidence_id": evidence,
            "round": record.get("round"), "self_check": record.get("self_check"),
            "assertions": counts if "ASSERTIONS" not in problems else None,
            "changes": {a: actions.count(a) for a in CHANGE_ACTIONS},
            "suite_sha256": kit_hashes(kit_dir)["suite"] if "SUITE_FILES" not in problems else None,
        }
    return summary


def summarize_reviews(kits: Path, root: Path = preflight.ROOT) -> dict:
    kits = checked_path(kits)
    instructions = sha256_bytes(read_regular(REVIEW_INSTRUCTIONS)[0])
    summary = {"schema_version": "1.0", "profile": "x1-review-summary-v1", "instructions_sha256": instructions,
               "tasks": {}}
    for kit_dir in _kits(kits, root):
        review, evidence = _record(kits / REVIEWS_FOLDER / f"{kit_dir.name}.json")
        if review is None:
            summary["tasks"][kit_dir.name] = {"status": "MISSING"}
            continue
        problems = []
        if review.get("task_id") != kit_dir.name:
            problems.append("TASK_ID")
        if review.get("instructions_sha256") != instructions:
            problems.append("INSTRUCTIONS_HASH")
        verdicts = review.get("verdicts")
        verdicts = verdicts if isinstance(verdicts, dict) else {}
        if set(verdicts) != set(REVIEW_ITEMS) or set(verdicts.values()) - {"PASS", "FAIL"}:
            problems.append("VERDICTS")
        decision = review.get("decision")
        if decision not in ("APPROVE", "HOLD") or (
                decision == "APPROVE" and any(verdicts.get(k) != "PASS" for k in REVIEW_ITEMS)):
            problems.append("DECISION")
        if not isinstance(review.get("reviewer_model"), str) or not review["reviewer_model"]:
            problems.append("REVIEWER_MODEL")
        summary["tasks"][kit_dir.name] = {
            "status": "INVALID" if problems else "RECORDED", "problems": problems,
            "reviewer_id": f"ai-review:{review.get('reviewer_model')}", "evidence_id": evidence,
            "verdicts": {k: verdicts.get(k) for k in REVIEW_ITEMS}, "decision": decision,
        }
    return summary


# -- CLI -------------------------------------------------------------------------------------

def _references(items) -> dict[str, str]:
    out = {}
    for item in items or ():
        task_id, sep, name = item.partition("=")
        if not sep or not task_id or not name or task_id in out:
            raise ContractError("--reference takes TASK=VARIANT once per task")
        out[task_id] = name
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("pack", "evaluate", "hashes", "suites", "reviews"))
    parser.add_argument("tasks", nargs="*", help="pack only: task ids (default all)")
    parser.add_argument("--kits", type=Path, help="the extracted kits root")
    parser.add_argument("--dev-report", type=Path, help="x1 objective dev report (preflight --docker --output)")
    parser.add_argument("--before", type=Path, help="kit hash snapshot taken before the AMD-02 revision round")
    parser.add_argument("--reference", action="append", help="pack only: TASK=ALTERNATIVE used as reference/")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.mode == "pack":
            report = pack(args.output, args.tasks or None, _references(args.reference))
        else:
            if args.kits is None:
                raise ContractError(f"{args.mode} needs --kits")
            if args.mode == "evaluate":
                report = evaluate_all(args.kits, args.dev_report, before=args.before)
            elif args.mode == "hashes":
                report = hashes_all(args.kits)
            elif args.mode == "suites":
                report = summarize_suites(args.kits)
            else:
                report = summarize_reviews(args.kits)
            output = checked_path(args.output, allow_missing=True)
            store_bytes(output.parent, output.name, canonical_json_bytes(report))
            if args.mode == "evaluate":
                # Convenience copy for the review session; the --output record is the write-once one.
                (checked_path(args.kits) / "x1-curator-report.json").write_bytes(canonical_json_bytes(report))
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        print("X1_CURATOR_BLOCKED", str(error) if isinstance(error, ContractError) else type(error).__name__,
              file=sys.stderr)
        return 2
    if args.mode == "pack":
        for task_id, task in report["tasks"].items():
            print(task_id, "reference=" + task["reference_variant"], task["public_spec_sha256"])
        print("X1_KITS_READY", args.output, f"tasks={len(report['tasks'])}",
              "suite_instructions_sha256=" + report["instructions_sha256"]["suite"],
              "review_instructions_sha256=" + report["instructions_sha256"]["review"])
        return 0
    for task_id, task in report["tasks"].items():
        if args.mode == "evaluate":
            print(task_id, task["curator_manifest_sha256"], " ".join(f"{k}={v}" for k, v in task["checks"].items()),
                  f"partials={task['partials_detected']}/{task['partials_total']}",
                  "alt_failed=" + (",".join(task["alternatives_failed"]) or "none"))
        elif args.mode == "hashes":
            print(task_id, task["suite"])
        else:
            print(task_id, task["status"], task.get("self_check", task.get("decision")), task.get("evidence_id", ""))
    print("X1_CURATOR_" + args.mode.upper(), output, sha256_bytes(read_regular(output)[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
