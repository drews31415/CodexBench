"""Versioned public store for the web dashboard (model-free).

The committed store holds only track B Main (SWE-bench-Live). It must verify on its own; finalized data is
append-only; unfinished experiments are never presented as valid, and while verdicts arrive the numbers are
published as provisional (EVALUATION_IN_PROGRESS) with every unjudged slot left missing.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from analysis import public_export as pe
from analysis import submission_bundle as sb
from analysis import track_b_analysis as tb

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "public_data"
RAW = ROOT / tb.RAW
REGISTRY = pe.load_registry(ROOT)
EXPERIMENT = "aah-track-b-main-v1"


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- committed store (no results/ needed)

def test_committed_store_verifies_on_its_own():
    problems, lines = pe.verify_store(STORE, REGISTRY)
    assert problems == []
    assert sum(line.startswith(f"PUBLIC_RECOMPUTE {EXPERIMENT}") for line in lines) == 1


def test_store_holds_only_the_track_b_experiment():
    catalog = _json(STORE / "catalog.json")
    assert [e["key"] for e in catalog["experiments"]] == [EXPERIMENT]
    assert catalog["synthetic"] == [] and catalog["releases"] == [] and catalog["default_release"] is None
    assert sorted(p.name for p in STORE.iterdir()) == ["catalog.json", "experiments"]
    assert list(REGISTRY["experiments"]) == [EXPERIMENT] and REGISTRY["synthetic"] == {}
    export = _json(STORE / "experiments" / EXPERIMENT / "export.json")
    assert export["meta"]["benchmark"] == "SWE-bench-Live" and export["meta"]["repetitions"] == 3
    assert len(export["slots"]) == 120 and set(export["tasks"]) == {s["task_id"] for s in export["slots"]}


def test_provisional_numbers_never_fill_in_missing_verdicts():
    export = _json(STORE / "experiments" / EXPERIMENT / "export.json")
    p = export["progress"]
    judged = [s for s in export["slots"] if s["evaluation_status"] is not None]
    assert p["evaluated"] == len(judged) and p["planned"] == 120
    for c, m in export["conditions"].items():
        cell = [s for s in export["slots"] if s["condition"] == c]
        assert m["missing"] == sum(s["y"] is None for s in cell)
        assert m["successes"] == sum(s["y"] == 1 for s in cell)
    if not p["complete"]:
        assert export["status"] == "EVALUATION_IN_PROGRESS"
    for x in export["contrasts"]:  # a contrast uses only tasks whose every condition and repetition is judged
        for task, reason in x["excluded_tasks"].items():
            assert ":" in reason
        for task in {s["task_id"] for s in export["slots"]} - set(x["excluded_tasks"]):
            assert all(s["y"] is not None for s in export["slots"] if s["task_id"] == task and s["condition"] in x["conditions"])


def test_graph_details_are_slimmed_to_the_diagnosis_neighbourhood():
    export = _json(STORE / "experiments" / EXPERIMENT / "export.json")
    details = [iv["graph_detail"] for r in export["runs"].values() for iv in r["interventions"] if iv.get("graph_detail")]
    assert details
    for gd in details:
        ids = {n["id"] for n in gd["nodes"]}
        assert all(e["source"] in ids and e["target"] in ids for e in gd["edges"])
        assert gd["slimmed"]["nodes_total"] >= len(gd["nodes"])
        assert all(c["id"] in ids for c in (gd.get("trace") or {}).get("candidates") or [] if c.get("id"))


def test_slim_graph_keeps_evidence_paths_and_ancestors():
    n = lambda i, ns="repo": {"id": i, "namespace": ns}  # noqa: E731
    e = lambda s, t, rel, cross=False: {"id": s + t, "source": s, "target": t, "relation": rel, "cross": cross}  # noqa: E731
    detail = {"nodes": [n("file"), n("cls"), n("fn"), n("other"), n("x", "exec")],
              "edges": [e("file", "cls", "CONTAINS"), e("cls", "fn", "CONTAINS"), e("x", "fn", "FAILS_AT", True),
                        e("file", "other", "CONTAINS")],
              "trace": {"anchor_ids": ["x"], "candidates": [], "paths": []}, "warnings": ["w"] * 30}
    slim = tb.slim_graph(detail)
    assert {x["id"] for x in slim["nodes"]} == {"file", "cls", "fn", "x"}
    assert len(slim["edges"]) == 3 and len(slim["warnings"]) == tb.GRAPH_WARNINGS_KEPT
    assert slim["slimmed"] == {**slim["slimmed"], "nodes_total": 5, "edges_total": 4, "warnings_total": 30}


def test_status_resolution_never_assumes_validity():
    done, running = {"complete": True}, {"complete": False}
    assert pe.resolve_status(None, running, None)[0] == "IN_PROGRESS"
    status, source, warnings = pe.resolve_status({"status": "VALID"}, running, "a")
    assert (status, source) == ("IN_PROGRESS", "auto") and warnings
    assert pe.resolve_status({"status": "VALID"}, done, None)[0] == "ANALYSIS_PENDING"
    assert pe.resolve_status(None, done, None)[0] == "ANALYSIS_PENDING"
    assert pe.resolve_status(None, done, "a")[:2] == ("UNREVIEWED", "auto")
    assert pe.resolve_status({"status": "INVALID_INFRA_COMPROMISED"}, done, "a") == ("INVALID_INFRA_COMPROMISED", "registry", [])


def test_track_b_status_waits_for_every_verdict():
    ran = {"planned": 120, "attempted": 120, "evaluated": 25, "complete": False}
    judged = {**ran, "evaluated": 120, "complete": True}
    assert pe.resolve_track_b_status(None, {**ran, "attempted": 90})[0] == "IN_PROGRESS"
    assert pe.resolve_track_b_status(None, ran) == ("EVALUATION_IN_PROGRESS", "auto", [])
    status, source, warnings = pe.resolve_track_b_status({"status": "VALID_EXPLORATORY"}, ran)
    assert (status, source) == ("EVALUATION_IN_PROGRESS", "auto") and warnings
    assert pe.resolve_track_b_status({"status": ""}, judged)[:2] == ("UNREVIEWED", "auto")
    assert pe.resolve_track_b_status({"status": "VALID_EXPLORATORY"}, judged) == ("VALID_EXPLORATORY", "registry", [])
    assert "EVALUATION_IN_PROGRESS" in pe.OPEN and "EVALUATION_IN_PROGRESS" not in pe.FINAL


def _export(status: str, value: int) -> dict:
    return {"experiment_id": "x", "status": status, "status_label": status, "label": "X",
            "slots": [{"y": value}], "progress": {"planned": 1, "evaluated": value}}


def test_store_is_append_only_and_keeps_status_history(tmp_path):
    store = tmp_path / "store"
    t = [f"2026-12-0{i}T00:00:00Z" for i in range(1, 7)]
    assert pe.write_entry(store, "experiments", "x", _export("EVALUATION_IN_PROGRESS", 0), {}, {}, now=t[0]) == "WRITTEN"
    assert pe.write_entry(store, "experiments", "x", _export("EVALUATION_IN_PROGRESS", 0), {}, {}, now=t[1]) == "NO_CHANGE"
    assert pe.write_entry(store, "experiments", "x", _export("EVALUATION_IN_PROGRESS", 1), {}, {}, now=t[2]) == "UPDATED"
    assert pe.write_entry(store, "experiments", "x", _export("UNREVIEWED", 1), {}, {}, now=t[3]) == "STATUS_UPDATED"
    with pytest.raises(pe.StoreError):
        pe.write_entry(store, "experiments", "x", _export("UNREVIEWED", 2), {}, {}, now=t[4])
    manifest = _json(store / "experiments/x/MANIFEST.json")
    assert [h["to"] for h in manifest["status_history"]] == ["EVALUATION_IN_PROGRESS", "UNREVIEWED"]
    assert manifest["exported_at"] == t[2] and manifest["status_updated_at"] == t[3]
    pe.write_entry(store, "experiments", "y", _export("IN_PROGRESS", 0), {}, {}, now=t[0])
    pe.create_release(store, "r1", label="R1", kind="interim", experiments=["x"], primary="x", now=t[5])
    with pytest.raises(pe.StoreError):
        pe.create_release(store, "r1", label="again", kind="interim", experiments=["x"], primary="x")
    with pytest.raises(pe.StoreError):
        pe.create_release(store, "r2", label="open", kind="interim", experiments=["y"], primary="y")
    catalog = pe.write_catalog(store, REGISTRY)
    assert catalog["data_updated_at"] == t[5] and catalog["default_release"] == "r1"
    assert pe.verify_store(store, REGISTRY)[0] == []
    (store / "experiments/x/export.json").write_text("{}", encoding="utf-8")
    assert pe.verify_store(store, REGISTRY)[0]


def test_store_rejects_restricted_fields(tmp_path):
    bad = {**_export("IN_PROGRESS", 0), "timeline": [{"text": "agent message"}]}
    with pytest.raises(sb.BundleError):
        pe.write_entry(tmp_path, "experiments", "x", bad, {}, {})


# ---------------------------------------------------------------- raw records (results/ is local and restricted)

@pytest.mark.skipif(not (RAW / "slots.jsonl").exists(), reason="results/ is local and access restricted")
def test_committed_store_reproduces_from_raw_records():
    """A finalized store must match a fresh export exactly. While verdicts are still arriving the fresh export may
    only have more verdicts than the committed one; every committed verdict must still be there unchanged."""
    stored = _json(STORE / "experiments" / EXPERIMENT / "export.json")
    found = next(f for f in pe.discover(ROOT, REGISTRY) if f["experiment_id"] == EXPERIMENT)
    assert found["kind"] == "track_b"
    if stored["status"] in pe.FINAL:
        assert pe.check_store(ROOT) == []
        return
    rows, _, _ = tb.ingest(ROOT)
    fresh = {r["slot_id"]: r for r in rows}
    for slot in stored["slots"]:
        row = fresh[slot["slot_id"]]
        assert row["selected_run_id"] == slot["selected_run_id"] and row["model_tokens"] == slot["model_tokens"]
        if slot["evaluation_status"] is not None:
            assert (row["evaluation_status"], row["y"]) == (slot["evaluation_status"], slot["y"])
    assert sum(r["evaluation_status"] is not None for r in rows) >= stored["progress"]["evaluated"]
