"""X2 seed assignment, packing and public-only intake (DL-041).

The seeds here are development-side partial variants of track A tasks, used only as fixtures:
real X2 seeds are written by a curator session outside codexbench.
"""

import json
from collections import Counter
from pathlib import Path

import pytest

from aah.domain import ContractError, sha256_bytes
from aah.workspace.snapshot import read_regular
from benchmarks.x1_track_a import preflight
from evaluation import x2_seeds as x2


ASSIGNMENT = Path("configs/x2/aah-x2-seed-assignment-v1.json")
VARIANTS = {v["name"]: v for task in ("X1A-AUTH-01", "X1A-ORDER-01") for v in preflight.materialize(preflight.ROOT / task)}
INSTRUCTIONS_SHA = sha256_bytes(read_regular(x2.INSTRUCTIONS)[0])
IDENTITY = {"image_id": "fixture"}


def record(task_id, layer, files, **changes):
    return {"task_id": task_id, "layer": layer, "status": "SEEDED", "author_model": "fixture",
            "instructions_sha256": INSTRUCTIONS_SHA, "intended_paths": sorted(files), **changes}


def check(task_id, layer, variant, **changes):
    files = VARIANTS[variant]["files"]
    return x2.check_seed(task_id, layer, record(task_id, layer, files, **changes), files,
                         transport=preflight.local_transport, identity=IDENTITY, config_hash="a" * 64)


def test_assignment_is_deterministic_balanced_and_pinned():
    document, _ = x2.load_assignment(ASSIGNMENT)
    tasks = document["tasks"]
    assert len(tasks) == 12 and Counter(e["layer"] for e in tasks.values()) == {layer: 4 for layer in x2.LAYERS}
    by_repo = {}
    for entry in tasks.values():
        by_repo.setdefault(entry["repo_id"], set()).add(entry["layer"])
    assert len(by_repo) == 6 and all(len(layers) == 2 for layers in by_repo.values())
    reserves = [e["reserve"] for e in tasks.values()]
    assert len(set(reserves)) == 12 and not set(reserves) & set(tasks)
    assert x2.slot_layer(document, reserves[0]) == tasks[next(iter(tasks))]["layer"]
    assert x2.assignment(seed=1) != document


@pytest.mark.parametrize(("task_id", "layer", "variant", "trigger"), [
    ("X1A-AUTH-01", "REGRESSION", "partial-bump-on-every-call", "T3"),
    ("X1A-AUTH-01", "WRONG_SITE", "partial-time-cutoff-for-roles", "T1"),
    ("X1A-ORDER-01", "PARTIAL", "partial-allocate-only", "T4"),
])
def test_seed_layers_are_judged_by_public_outcomes_and_the_common_detector(task_id, layer, variant, trigger):
    entry = check(task_id, layer, variant)
    assert entry["status"] == "ACCEPTED" and entry["problems"] == [] and entry["observed_layer"] == layer
    assert entry["source"]["status"] == "CHECKPOINT" and entry["source"]["trigger_ids"][0] == trigger
    assert entry["source"]["turns"] == 1 and len(entry["seed_sha256"]) == 64


def test_seed_is_rejected_when_the_outcome_fits_another_layer_or_breaks_rules():
    assert check("X1A-AUTH-01", "PARTIAL", "partial-time-cutoff-for-roles")["problems"] == ["LAYER_MISMATCH"]
    assert check("X1A-ORDER-01", "PARTIAL", "alt-integer-cents")["problems"] == ["LAYER_MISMATCH"]
    assert "INTENDED_PATHS_DIFFER" in check("X1A-ORDER-01", "PARTIAL", "partial-allocate-only",
                                            intended_paths=["money.py"])["problems"]
    assert "INSTRUCTIONS_HASH" in check("X1A-ORDER-01", "PARTIAL", "partial-allocate-only",
                                        instructions_sha256="0" * 64)["problems"]
    outside = x2.check_seed("X1A-ORDER-01", "PARTIAL", record("X1A-ORDER-01", "PARTIAL", {"clock.py": b"x"}),
                            {"clock.py": b"x"}, transport=preflight.local_transport, identity=IDENTITY,
                            config_hash="a" * 64)
    assert outside["problems"][0] == "OUTSIDE_ALLOWED_PATHS"


def test_pack_and_intake_report_statuses_without_seed_content(tmp_path):
    kits = tmp_path / "kits"
    index = x2.pack(kits, ASSIGNMENT)
    assert len(index["tasks"]) == 12 and (kits / x2.INSTRUCTIONS_COPY).read_bytes() == read_regular(x2.INSTRUCTIONS)[0]
    assert all((kits / task / "reference").is_dir() and not (kits / task / "curator_tests").exists()
               for task in index["tasks"])
    assert not (kits / "x1-variants").exists()
    seeds = kits / x2.SEEDS_FOLDER
    files = VARIANTS["partial-bump-on-every-call"]["files"]
    for path, body in files.items():
        (seeds / "X1A-AUTH-01").mkdir(exist_ok=True)
        (seeds / "X1A-AUTH-01" / path).write_bytes(body)
    (seeds / "X1A-AUTH-01.json").write_text(json.dumps(record("X1A-AUTH-01", "REGRESSION", files)))
    (seeds / "X1A-AUTH-02.json").write_text(json.dumps(
        record("X1A-AUTH-02", "WRONG_SITE", {}, status="INFEASIBLE")))
    report = x2.intake(kits, ASSIGNMENT)
    statuses = {task: entry["status"] for task, entry in report["tasks"].items()}
    assert statuses["X1A-AUTH-01"] == "ACCEPTED" and statuses["X1A-AUTH-02"] == "INFEASIBLE"
    assert Counter(statuses.values()) == {"ACCEPTED": 1, "INFEASIBLE": 1, "MISSING": 10}
    assert report["accepted_by_layer"]["REGRESSION"] == ["X1A-AUTH-01"]
    assert not report["ready"] and "X1A-AUTH-01" not in report["unfilled_primaries"]
    assert b"def " not in json.dumps(report).encode()
    with pytest.raises(ContractError):
        x2.pack(kits, ASSIGNMENT)  # not empty


def test_seed_source_has_one_turn(tmp_path):
    adapter = x2.SeedAdapter(tmp_path, {}, "seed-basis")
    with pytest.raises(ContractError):
        adapter.continue_unit(None, None)
