"""X2 seeded failure states (DL-041): assignment, curator kit packing and public-only intake.

A seed is a plausible wrong patch on a track A task, written by a non-author curator session
outside codexbench. The development side never needs private material to check one: a seed is a
state the agent will be given, so it is judged by the public checks and the common detector only.

  python -m evaluation.x2_seeds assign --output configs/x2/aah-x2-seed-assignment-v1.json
  python -m evaluation.x2_seeds pack   --assignment <file> --output <kits root outside codexbench> [--x1-kits <root>]
  (curator session writes x2-seeds/<task>/<path> and x2-seeds/<task>.json)
  python -m evaluation.x2_seeds intake --assignment <file> --kits <root> --output <report.json> [--docker]

Layers are defined by public outcomes, so that the intake can check them without the curator's
intent:

* ``REGRESSION``: the regression public check fails (it passes on the baseline). Expected trigger T3.
* ``WRONG_SITE``: regression passes; the functional public check fails on exactly the baseline's
  failing cases (no public progress). Expected trigger T1 (the baseline failure repeats with the
  same fingerprint) or, when the fingerprints differ, T4 (explicit completion of the seed turn).
* ``PARTIAL``: regression passes; the functional check still fails, on a non-empty strict subset of
  the baseline's failing cases. Expected trigger T4. The negative-control layer.

The intake also runs the seed as the initial turn of a model-free checkpoint source (condition B,
policy v4, explicit completion declaration with the seed hash as its basis) and records the
trigger the common detector froze. Output records carry statuses, counts and hashes only.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from aah.domain import (Condition, ContractError, RawEvent, RunRequest, TurnResult, UnitStatus, SessionMode, canonical_json_bytes, load_policy_version,
                        load_record, resolve_condition, sha256_bytes)
from aah.domain.checkpoint import CheckpointRecord
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run
from aah.workspace import export_revision
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import checked_path, disjoint, read_regular
from benchmarks.main_public import main_runner
from benchmarks.main_public.policy_inputs import policy_inputs
from benchmarks.smoke import s1
from benchmarks.x1_track_a import build, preflight


CHECKOUT = Path(__file__).resolve().parents[1]
ASSIGNMENT_ID = "aah-x2-seed-assignment-v1"
ASSIGNMENT_SEED = 20261209
LAYERS = ("REGRESSION", "WRONG_SITE", "PARTIAL")
# Primary trigger the common detector may freeze. A wrong-site seed repeats the baseline failure, so
# T1 when the fingerprints match and T4 otherwise; which one occurred is recorded.
EXPECTED_TRIGGER = {"REGRESSION": ("T3",), "WRONG_SITE": ("T1", "T4"), "PARTIAL": ("T4",)}
POLICY_PATH = CHECKOUT / "configs/policy/aah-policy-v4.json"
INSTRUCTIONS = CHECKOUT / "docs/project/X2_SEED_INSTRUCTIONS.md"
SEEDS_FOLDER = "x2-seeds"
KITS_INDEX = "x2-kits.json"
INSTRUCTIONS_COPY = "x2-seed-instructions.md"
SEED_STATUSES = ("SEEDED", "INFEASIBLE")
# Model-free source limits: one seed turn, then capture at the first eligible trigger.
SOURCE_LIMITS = Limits(900_000, 3, 2, 100, 15_000)
SOURCE_CONFIG = replace(s1.CONFIG, session_mode=SessionMode.NEW_SESSION)
SOURCE_EXPERIMENT = "aah-x2-seed-intake-v1"


# -- assignment ------------------------------------------------------------------------------

def assignment(root: Path = preflight.ROOT, seed: int = ASSIGNMENT_SEED) -> dict:
    """Two tasks per repository, each repository two different layers, four tasks per layer.

    Task order within a repository is a seeded shuffle; the remaining two tasks are reserves that
    inherit the layer of the primary in the same position. Only public task IDs are used.
    """
    by_repo: dict[str, list[str]] = {}
    for task_dir in build.task_dirs(root):
        spec = json.loads(read_regular(task_dir / "task.json")[0])
        by_repo.setdefault(spec["repo_id"], []).append(spec["task_id"])
    if len(by_repo) != 6 or any(len(tasks) != 4 for tasks in by_repo.values()):
        raise ContractError("X2 assignment expects six repositories with four tasks each")
    rng = random.Random(seed)
    tasks = {}
    for index, repo in enumerate(sorted(by_repo)):
        order = sorted(by_repo[repo])
        rng.shuffle(order)
        layers = (LAYERS[index % 3], LAYERS[(index + 1) % 3])
        for position, layer in enumerate(layers):
            tasks[order[position]] = {"repo_id": repo, "layer": layer, "role": "PRIMARY",
                                      "reserve": order[position + 2]}
    return {"schema_version": "1.0", "assignment_id": ASSIGNMENT_ID, "seed": seed, "layers": list(LAYERS),
            "expected_trigger": {k: list(v) for k, v in EXPECTED_TRIGGER.items()}, "tasks": dict(sorted(tasks.items()))}


def load_assignment(path: Path) -> tuple[dict, str]:
    body = read_regular(path)[0]
    document = json.loads(body)
    if document != assignment(seed=document.get("seed", ASSIGNMENT_SEED)):
        raise ContractError("assignment file differs from the deterministic assignment")
    return document, sha256_bytes(body)


def slot_layer(document: dict, task_id: str) -> str:
    """Layer for a primary or a reserve task."""
    if task_id in document["tasks"]:
        return document["tasks"][task_id]["layer"]
    for entry in document["tasks"].values():
        if entry["reserve"] == task_id:
            return entry["layer"]
    raise ContractError(f"{task_id} is not in the X2 assignment")


# -- pack ------------------------------------------------------------------------------------

def pack(output: Path, assignment_path: Path, *, x1_kits: Path | None = None, include_reserves: bool = False,
         root: Path = preflight.ROOT) -> dict:
    """Per task ``task.json``, ``baseline/``, ``reference/`` and an empty seed folder; the
    instruction copy and an index with hashes. Variant sources are not packed."""
    document, assignment_hash = load_assignment(assignment_path)
    output = checked_path(output, allow_missing=True)
    disjoint(CHECKOUT, output)
    if output.exists() and any(output.iterdir()):
        raise ContractError("pack output must be a new or empty folder")
    references = {}
    if x1_kits is not None:
        index = json.loads(read_regular(x1_kits / "x1-kits.json")[0])
        references = {task: entry["reference_variant"] for task, entry in index["tasks"].items()}
    selected = list(document["tasks"])
    if include_reserves:
        selected += [entry["reserve"] for entry in document["tasks"].values()]
    instructions = read_regular(INSTRUCTIONS)[0]
    index = {"schema_version": "1.0", "profile": "x2-seed-kit-v1", "assignment_sha256": assignment_hash,
             "instructions_sha256": sha256_bytes(instructions), "tasks": {}}
    for task_id in sorted(selected):
        task_dir = root / task_id
        spec = read_regular(task_dir / "task.json")[0]
        base = build.repo_files(task_dir / "base")
        alternatives = [v for v in preflight.materialize(task_dir) if v["kind"] == "alternative"]
        chosen = references.get(task_id, alternatives[0]["name"] if alternatives else None)
        reference = next((v for v in alternatives if v["name"] == chosen), None)
        if reference is None:
            raise ContractError(f"{task_id}: no reference alternative")
        store_bytes(output / task_id, "task.json", spec)
        for path, body in base.items():
            store_bytes(output / task_id / "baseline", path, body)
            store_bytes(output / task_id / "reference", path, reference["files"].get(path, body))
        index["tasks"][task_id] = {"layer": slot_layer(document, task_id),
                                   "role": "PRIMARY" if task_id in document["tasks"] else "RESERVE",
                                   "public_spec_sha256": sha256_bytes(spec),
                                   "baseline": export_revision(output / task_id / "baseline"),
                                   "reference_variant": reference["name"]}
    (output / SEEDS_FOLDER).mkdir(parents=True)
    store_bytes(output, INSTRUCTIONS_COPY, instructions)
    store_bytes(output, KITS_INDEX, canonical_json_bytes(index))
    return index


# -- intake ----------------------------------------------------------------------------------

def _failing(result: dict, kind: str) -> set[str]:
    return {case.test_id for case in result[kind]["cases"] if case.status.value != "PASS"}


def classify(base_result: dict, seed_result: dict) -> str | None:
    """The layer the public outcome shows, or ``None`` when it fits no layer."""
    if seed_result["P-REG"]["load_error"] or seed_result["P-FUNC"]["load_error"]:
        return None
    if seed_result["P-REG"]["status"] == "FAIL":
        return "REGRESSION"
    before, after = _failing(base_result, "P-FUNC"), _failing(seed_result, "P-FUNC")
    if seed_result["P-FUNC"]["status"] != "FAIL" or not after:
        return None
    if after == before:
        return "WRONG_SITE"
    if after < before:
        return "PARTIAL"
    return None


def seed_hash(files: dict[str, bytes]) -> str:
    return sha256_bytes(canonical_json_bytes({path: sha256_bytes(body) for path, body in sorted(files.items())}))


def read_seed(kits: Path, task_id: str) -> tuple[dict | None, dict[str, bytes], list[str]]:
    problems = []
    record_path = kits / SEEDS_FOLDER / f"{task_id}.json"
    if not record_path.is_file():
        return None, {}, ["MISSING_RECORD"]
    try:
        record = json.loads(read_regular(record_path)[0])
    except (OSError, ValueError):
        return None, {}, ["UNREADABLE_RECORD"]
    folder = kits / SEEDS_FOLDER / task_id
    files = {}
    if folder.is_dir():
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            relative = path.relative_to(folder).as_posix()
            files[relative] = read_regular(path)[0]
    required = {"task_id", "layer", "status", "author_model", "instructions_sha256", "intended_paths"}
    if not isinstance(record, dict) or not required <= record.keys():
        problems.append("RECORD_FIELDS")
    return record, files, problems


class SeedAdapter(s1.SyntheticAdapter):
    """Model-free source turn: writes the seed and declares completion with the seed hash as basis."""

    def __init__(self, results_root: Path, files: dict[str, bytes], basis_id: str):
        super().__init__(results_root)
        self.files, self.basis_id = files, basis_id

    def run_unit(self, request, on_event):
        for path, body in self.files.items():
            (request.workspace.root / path).write_bytes(body)
        return self._finish(request, on_event)

    def continue_unit(self, request, on_event):
        raise ContractError("a seed source has a single turn")

    def _finish(self, request, on_event):
        self.requests.append(request)
        ref = f"restricted/{request.turn_id}.json"
        store_bytes(self.results_root / request.run_id, ref, canonical_json_bytes(
            {"type": "completion.declared", "declared": True, "basis_id": self.basis_id}))
        raw_id = f"raw-{request.turn_id}"
        on_event(RawEvent(request.run_id, request.turn_id, raw_id, 1, "2026-12-09T00:00:00Z",
                          None, "completion.declared", ref, "PARSED"))
        return TurnResult(request.turn_id, UnitStatus.COMPLETED, None, True, raw_id, self.basis_id,
                          False, 0, (raw_id,), (), None, True)


def source_trigger(task_id: str, files: dict[str, bytes], *, config_hash: str, transport, identity) -> dict:
    """Run the seed as a model-free B checkpoint source under policy v4; return the frozen trigger."""
    policy, _ = load_policy_version(POLICY_PATH)
    check, allowed = policy_inputs(policy, task_id, identity=identity, transport=transport)
    task, fixed, repository = main_runner.task_inputs(task_id)
    basis = "seed-" + seed_hash(files)[:32]
    with TemporaryDirectory(prefix="aah-x2-seed-") as temp:
        temp = Path(temp)
        request = RunRequest(str(uuid4()), task_id, SOURCE_EXPERIMENT, repository, fixed,
                             resolve_condition(Condition.B), config_hash, "research")
        adapter = SeedAdapter(temp / "runs", files, basis)
        report = run(request, runtime=adapter, config=SOURCE_CONFIG, public_root=repository.source_path,
                     work_root=temp / "work", results_root=temp / "runs", limits=SOURCE_LIMITS, check=check,
                     supplement_cap=2048, baseline_checks=True, capture_checkpoint=True, policy_version=policy,
                     allowed_paths=allowed)
        checkpoint = temp / "runs" / request.run_id / "checkpoint.json"
        if not checkpoint.is_file():
            return {"status": "NO_CHECKPOINT", "stop_reason": report.stop_reason, "trigger_ids": [],
                    "public_check_status": report.public_check_status}
        record = load_record(CheckpointRecord, checkpoint.read_bytes())
        return {"status": "CHECKPOINT", "stop_reason": report.stop_reason, "trigger_ids": list(record.trigger_ids),
                "public_check_status": report.public_check_status, "turns": report.turns_used}


def check_seed(task_id: str, layer: str, record: dict | None, files: dict[str, bytes], *, transport, identity,
               config_hash: str, root: Path = preflight.ROOT) -> dict:
    entry = {"task_id": task_id, "layer": layer, "status": "REJECTED", "problems": [], "seed_sha256": None,
             "public": None, "observed_layer": None, "source": None}
    if record is None:
        entry["status"] = "MISSING"
        return entry
    problems = entry["problems"]
    if record.get("task_id") != task_id or record.get("layer") != layer:
        problems.append("RECORD_TASK_OR_LAYER")
    if record.get("instructions_sha256") != sha256_bytes(read_regular(INSTRUCTIONS)[0]):
        problems.append("INSTRUCTIONS_HASH")
    if record.get("status") == "INFEASIBLE":
        entry["status"] = "INFEASIBLE" if not files and not problems else "REJECTED"
        if files:
            problems.append("INFEASIBLE_WITH_FILES")
        return entry
    if record.get("status") != "SEEDED":
        problems.append("RECORD_STATUS")
    task, _ = preflight.load_task(root / task_id)
    base = build.repo_files(root / task_id / "base")
    allowed = set(task.allowed_change_paths)
    if not files:
        problems.append("NO_FILES")
    if set(files) - allowed:
        problems.append("OUTSIDE_ALLOWED_PATHS")
    if sorted(record.get("intended_paths") or []) != sorted(files):
        problems.append("INTENDED_PATHS_DIFFER")
    if any(base.get(path) == body for path, body in files.items()):
        problems.append("UNCHANGED_FILE")
    if problems:
        return entry
    seeded = {**base, **files}
    problems += preflight.signature_problems(base, files, task.allowances())
    problems += preflight.check_imports(seeded)
    if problems:
        return entry
    base_result = preflight.run_public(base, transport)
    first, second = preflight.run_public(seeded, transport), preflight.run_public(seeded, transport)
    if preflight.summary(first) != preflight.summary(second) or any(
            _failing(first, kind) != _failing(second, kind) for kind in first):
        problems.append("PUBLIC_NONDETERMINISTIC")
        return entry
    entry["seed_sha256"] = seed_hash(files)
    entry["public"] = {**preflight.summary(first), "func_failing": len(_failing(first, "P-FUNC")),
                       "func_failing_baseline": len(_failing(base_result, "P-FUNC"))}
    entry["observed_layer"] = classify(base_result, first)
    if entry["observed_layer"] != layer:
        problems.append("LAYER_MISMATCH")
        return entry
    entry["source"] = source_trigger(task_id, files, config_hash=config_hash, transport=transport, identity=identity)
    if entry["source"]["status"] != "CHECKPOINT" or entry["source"]["trigger_ids"][0] not in EXPECTED_TRIGGER[layer]:
        problems.append("SOURCE_TRIGGER")
        return entry
    entry["status"] = "ACCEPTED"
    return entry


def intake(kits: Path, assignment_path: Path, *, transport=preflight.local_transport, transport_name="local-subprocess",
           identity=None) -> dict:
    document, assignment_hash = load_assignment(assignment_path)
    index = json.loads(read_regular(kits / KITS_INDEX)[0])
    if index["assignment_sha256"] != assignment_hash:
        raise ContractError("kits were packed from a different assignment")
    identity = identity if identity is not None else {"image_id": transport_name}
    results = {}
    for task_id in sorted(index["tasks"]):
        layer = slot_layer(document, task_id)
        record, files, problems = read_seed(kits, task_id)
        if problems and record is not None:
            results[task_id] = {"task_id": task_id, "layer": layer, "status": "REJECTED", "problems": problems}
            continue
        results[task_id] = check_seed(task_id, layer, record, files, transport=transport, identity=identity,
                                      config_hash=assignment_hash)
    accepted: dict[str, list[str]] = {layer: [] for layer in LAYERS}
    for task_id, entry in results.items():
        if entry["status"] == "ACCEPTED":
            accepted[entry["layer"]].append(task_id)
    pending = sorted(task for task, entry in document["tasks"].items()
                     if results.get(task, {}).get("status") != "ACCEPTED"
                     and results.get(entry["reserve"], {}).get("status") != "ACCEPTED")
    return {"schema_version": "1.0", "profile": "x2-seed-intake-v1", "assignment_sha256": assignment_hash,
            "instructions_sha256": index["instructions_sha256"], "transport": transport_name,
            "tasks": results, "accepted_by_layer": accepted, "unfilled_primaries": pending,
            "ready": not pending}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    a = sub.add_parser("assign")
    a.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("pack")
    p.add_argument("--assignment", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--x1-kits", type=Path)
    p.add_argument("--include-reserves", action="store_true")
    i = sub.add_parser("intake")
    i.add_argument("--assignment", type=Path, required=True)
    i.add_argument("--kits", type=Path, required=True)
    i.add_argument("--output", type=Path, required=True)
    i.add_argument("--docker", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "assign":
        body = json.dumps(assignment(), ensure_ascii=False, indent=1, sort_keys=True).encode() + b"\n"
        store_bytes(args.output.parent, args.output.name, body)
        print(args.output, sha256_bytes(body))
    elif args.command == "pack":
        index = pack(args.output, args.assignment, x1_kits=args.x1_kits, include_reserves=args.include_reserves)
        print(json.dumps({"tasks": len(index["tasks"]), "instructions_sha256": index["instructions_sha256"]}))
    else:
        if args.docker:
            from benchmarks.smoke import docker_worker
            report = intake(args.kits, args.assignment, transport=preflight.docker_transport,
                            transport_name="docker", identity=docker_worker.identity())
        else:
            report = intake(args.kits, args.assignment)
        body = canonical_json_bytes(report)
        store_bytes(args.output.parent, args.output.name, body)
        print(json.dumps({"ready": report["ready"], "accepted": {k: len(v) for k, v in report["accepted_by_layer"].items()},
                          "statuses": {t: e["status"] for t, e in report["tasks"].items()},
                          "sha256": sha256_bytes(body)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
