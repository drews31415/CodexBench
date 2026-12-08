"""DL-040 (policy v4): a normal end of an exec turn with a final agent message is an implicit
completion declaration, so a later required public check failure is T4. v1–v3 are unchanged."""

import json
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from aah.diagnosis.detector import detect
from aah.domain import (
    POLICY_V1, CheckStatus, ContractError, PolicyVersion, RawEvent, TriggerId, UnitStatus, dump_record,
    load_policy_version, sha256_bytes,
)
from aah.evidence.ledger import EvidenceLedger
from aah.reporting.store import RunStore
from aah.runtime.observer import Observer

from tests.integration.test_s1_workflow import NOW, SNAPSHOT, check, outcome


V3, V3_HASH = load_policy_version(Path("configs/policy/aah-policy-v3.json"))
V4, _ = load_policy_version(Path("configs/policy/aah-policy-v4.json"))

PAYLOADS = {
    "turn.completed": {"type": "turn.completed", "usage": None},
    "message": {"type": "item.completed", "item": {"id": "m", "type": "agent_message", "text": "Done."}},
    "empty": {"type": "item.completed", "item": {"id": "e", "type": "agent_message", "text": "  "}},
    "command": {"type": "item.completed", "item": {"id": "c", "type": "command_execution", "status": "completed"}},
}


def observed(tmp_path, rule, kinds, **turn):
    run_id = str(uuid4())
    store = RunStore(tmp_path / run_id, run_id)
    ledger = EvidenceLedger(store)
    item = Observer(store, ledger, completion_rule=rule)
    folder = store.root / "restricted"
    folder.mkdir()
    refs = []
    for seq, kind in enumerate(kinds, 1):
        payload = PAYLOADS[kind]
        (folder / f"{seq}.json").write_bytes(json.dumps(payload).encode())
        raw = RawEvent(run_id, "t1", f"raw{seq}", seq, NOW, f"p{seq}", payload["type"],
                       f"restricted/{seq}.json", "OK")
        item.receive(raw, "t1")
        refs.append(raw.raw_id)
    declared = item.collect(outcome("t1", tuple(refs), **turn), SNAPSHOT, SNAPSHOT, None, (check("t1", "fail"),))
    return declared, ledger.view()


def completion(view):
    return next(r for r in view.records if r.kind == "COMPLETION")


def test_v4_turn_end_with_final_message_declares_and_fires_t4(tmp_path):
    declared, view = observed(tmp_path, V4.completion_rule, ("command", "message", "turn.completed"))
    record = completion(view)
    assert declared is True and record.observation_status == "observed"
    assert record.payload == {"declared": True, "source_ref": "raw3", "basis_id": "raw2"}
    assert record.raw_refs == ("raw3",) and record.warnings == ("COMPLETION_TURN_END_IMPLICIT",)
    detection = detect(view, SNAPSHOT, "t1", ("check",))
    assert [s.kind for s in detection.signals] == [TriggerId.T4]
    assert "T4_COMPLETION_UNVERIFIED" not in detection.coverage_gaps


def test_v3_keeps_completion_unknown_for_the_same_events(tmp_path):
    declared, view = observed(tmp_path, V3.completion_rule, ("command", "message", "turn.completed"))
    assert declared is None and completion(view).payload["declared"] is None
    detection = detect(view, SNAPSHOT, "t1", ("check",))
    assert detection.signals == () and "T4_COMPLETION_UNVERIFIED" in detection.coverage_gaps


@pytest.mark.parametrize(("kinds", "turn"), [
    (("command", "turn.completed"), {}),                       # no final message
    (("empty", "turn.completed"), {}),                         # blank final message
    (("message",), {}),                                        # no terminal event
    (("message", "turn.completed", "turn.completed"), {}),     # ambiguous terminal event
    (("message", "turn.completed"), {"process_quiescent": False}),
    (("message", "turn.completed"), {"status": UnitStatus.UNKNOWN}),
])
def test_v4_needs_a_clean_turn_end_and_a_final_message(tmp_path, kinds, turn):
    declared, view = observed(tmp_path, V4.completion_rule, kinds, **turn)
    assert declared is None
    assert all(r.payload["declared"] is None for r in view.records if r.kind == "COMPLETION")


def test_policy_versions_load_and_v1_to_v3_keep_their_bytes():
    assert V4.version_id == "aah-policy-v4" and V4.completion_rule == "exec_turn_end"
    assert "DL-040" in V4.decision_ids and V4.t2_min_duplicates == V3.t2_min_duplicates
    assert V3.completion_rule is None and V3_HASH.startswith("39758946")
    assert b"completion_rule" not in dump_record(V3) and b"completion_rule" not in dump_record(POLICY_V1)
    assert POLICY_V1.is_v1
    with pytest.raises(ContractError):
        replace(V4, completion_rule="any_turn")
    with pytest.raises(ContractError):
        Observer(None, None, completion_rule="any_turn")


def test_older_schema_policy_file_may_not_name_completion_rule(tmp_path):
    path = tmp_path / "policy.json"
    document = json.loads(Path("configs/policy/aah-policy-v3.json").read_bytes())
    path.write_bytes(json.dumps({**document, "completion_rule": "exec_turn_end"}).encode())
    with pytest.raises(ContractError):
        load_policy_version(path)
    path.write_bytes(json.dumps({**document, "schema_version": "1.2"}).encode())
    with pytest.raises(ContractError):
        load_policy_version(path)  # 1.2 requires the field
    assert sha256_bytes(Path("configs/policy/aah-policy-v3.json").read_bytes()) == V3_HASH
