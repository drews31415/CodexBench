"""UT08 boundary for T2 under DL-036: integer duplicate count (policy v3) next to the v1 ratio rule."""

import pytest

from aah.diagnosis.detector import detect
from aah.domain import CheckStatus, ContractError, load_policy_version, sha256_bytes
from aah.evidence.ledger import EvidenceLedger
from aah.reporting.store import RunStore
from aah.runtime.observer import Observer

from tests.unit.test_s3_graphs import RUN, event, receipt, snapshot


V3 = load_policy_version("configs/policy/aah-policy-v3.json")[0]


def searches(tmp_path, queries, *, digests=None):
    """Two comparable PASS checks around ``queries`` searches on one unchanged snapshot."""
    snap = snapshot(tmp_path, {"entry.py": "def entry(): return 1\n"})
    store = RunStore(tmp_path / RUN, RUN)
    ledger = EvidenceLedger(store)
    observer = Observer(store, ledger)
    observer.collect_check(receipt("p1", "before", snap.snapshot_id, status=CheckStatus.PASS), "before")
    digests = digests or [sha256_bytes(q.encode()) for q in queries]
    ledger.append_batch(event(f"s{i}", "SEARCH", snap.snapshot_id,
                              {"query": q, "scope": ".", "result_digest": d, "result_ref": None})
                        for i, (q, d) in enumerate(zip(queries, digests)))
    observer.collect_check(receipt("p2", "t", snap.snapshot_id, status=CheckStatus.PASS), "t")
    return ledger.view(), snap


def kinds(tmp_path, queries, **kw):
    view, snap = searches(tmp_path, queries)
    detection = detect(view, snap, "t", ("check",), **kw)
    return [s.kind for s in detection.signals], detection.coverage_gaps


def window(duplicates):
    """Six searches with exactly ``duplicates`` repeats (6 - duplicates distinct keys)."""
    distinct = [f"q{i}" for i in range(6 - duplicates)]
    return distinct + [distinct[0]] * duplicates


def test_v3_config_sets_four_of_six():
    assert V3.t2_min_duplicates == 4 and "DL-036" in V3.decision_ids


@pytest.mark.parametrize(("duplicates", "v1", "v3"), [(3, False, False), (4, False, True), (5, True, True)])
def test_duplicate_count_boundary(tmp_path, duplicates, v1, v3):
    assert ("T2" in kinds(tmp_path / "v1", window(duplicates))[0]) is v1
    assert ("T2" in kinds(tmp_path / "v3", window(duplicates), t2_min_duplicates=V3.t2_min_duplicates)[0]) is v3


def test_same_query_with_new_results_is_not_stagnation(tmp_path):
    queries = ["q0"] * 6
    view, snap = searches(tmp_path, queries, digests=[c * 64 for c in "aaaabb"])
    assert not detect(view, snap, "t", ("check",), t2_min_duplicates=4).signals


def test_fewer_than_six_searches_stay_unverified(tmp_path):
    signals, gaps = kinds(tmp_path, ["q0"] * 5, t2_min_duplicates=4)
    assert not signals and "T2_STAGNATION_UNVERIFIED" in gaps


@pytest.mark.parametrize("count", [0, 6])
def test_duplicate_count_must_fit_the_window(tmp_path, count):
    view, snap = searches(tmp_path, window(5))
    with pytest.raises(ContractError):
        detect(view, snap, "t", ("check",), t2_min_duplicates=count)
