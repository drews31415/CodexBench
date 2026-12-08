import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from aah.domain import Condition, ContractError, UnitStatus, canonical_json_bytes, resolve_condition, sha256_bytes
from aah.runtime.windows_job import JobResult
from benchmarks.followup import dev06_live_source as live


def test_source_requires_separate_execution_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "APPROVAL", tmp_path / "missing-authorization.json")

    def unexpected(*args, **kwargs):
        pytest.fail("Source workspace was prepared without execution approval")

    monkeypatch.setattr(live, "_run", unexpected)
    with pytest.raises(ContractError, match="model execution approval is missing"):
        live.run_source()


def test_source_authorization_is_bound_to_manifest_and_v2_scope(tmp_path, monkeypatch):
    approval = tmp_path / "fixture-authorization.json"
    monkeypatch.setattr(live, "APPROVAL", approval)
    source = live.load_public_source(source_v2=True)
    draft = json.loads((live.ROOT / "configs/followup/dev06-source-v2-draft.json").read_bytes())
    curator_digest = "a" * 64
    record = {"kind": "DEV06_V2_SOURCE_EXECUTION_AUTHORIZATION", "status": "AUTHORIZED",
              "approved_draft_sha256": source.draft_sha256, "curator_manifest_sha256": curator_digest,
              "source_scope": {**draft["source_scope"], "task_id": "DEV-06", "condition": "B"},
              "authorization_evidence": "Synthetic test record outside the operator approval path"}
    reports = {
        "dev06-source-v2-draft.json": draft,
        "dev06-curator-manifest-approval.json": {"kind": "DEV06_CURATOR_MANIFEST_APPROVAL", "task_id": "DEV-06",
                                                 "status": "APPROVED", "manifest_sha256": curator_digest,
                                                 "handoff": "handoff"},
        "dev06-public-review-v2.json": {"task_id": "DEV-06", "verdict": "APPROVE",
                                        "revised_draft": {"sha256": source.draft_sha256}},
        "report.json": {"codex_version": live.s4.LIVE_CONFIG.runtime_version,
                        "runtime_checks": {"RT03": {"passed": True}}},
    }
    pinned = {
        "handoff": {"vault_lock_confirmed": True, "guest_clean_shutdown_confirmed": True,
                    "curator_manifest_sha256": curator_digest, "public_preflight": "probe", "public_checker": "checker"},
        "probe": {"status": "PREFLIGHT_PASS", "draft_sha256": source.draft_sha256,
                  "public_task_sha256": source.task_sha256, "model_calls": 0, "workspace_cleanup_confirmed": True},
        "checker": {},
    }
    monkeypatch.setattr(live, "_read", lambda path: json.loads(path.read_bytes()) if path == approval else reports[path.name])
    monkeypatch.setattr(live, "_pinned", lambda pin: canonical_json_bytes(pinned[pin]))
    approval.write_bytes(canonical_json_bytes(record))
    assert live.source_authorization() == record
    record["source_scope"]["max_source_runs"] += 1
    approval.write_bytes(canonical_json_bytes(record))
    with pytest.raises(ContractError, match="differs from the reviewed scope"):
        live.source_authorization()


def test_source_reserves_one_initial_dispatch(tmp_path, monkeypatch):
    public = live.load_public_source(source_v2=True)
    request = SimpleNamespace(run_id=str(uuid4()), task_id="DEV-06", config_hash=public.draft_sha256,
                              policies=resolve_condition(Condition.B))
    handle = object()
    store = SimpleNamespace(root=tmp_path / request.run_id)
    store.root.mkdir()
    monkeypatch.setattr(live, "OUTPUT", tmp_path)
    monkeypatch.setattr(live, "source_authorization", lambda: {"approved_draft_sha256": public.draft_sha256})
    fixtures = []

    def synthetic_dispatch(message, seconds, *, persist, session_id):
        assert (tmp_path / live.CLAIM).is_file()
        assert persist and session_id is None and seconds > 0
        fixtures.append(message)
        events = b"\n".join(canonical_json_bytes(event) for event in (
            {"type": "thread.started", "thread_id": str(uuid4())},
            {"type": "turn.started"},
            {"type": "turn.completed"},
        ))
        return JobResult("EXITED", 0, events, b"", 1, 0)

    def exercise(request, *, runtime, handle, capture_checkpoint, **kwargs):
        assert capture_checkpoint and kwargs["baseline_checks"]
        runtime.open_run(request, handle)
        prompt = "public DEV-06 fixture"
        turn = SimpleNamespace(run_id=request.run_id, turn_id="turn-0001", workspace=handle,
                               kind="INITIAL", session_ref=None, intervention_id=None, deadline_ms_remaining=1000,
                               message=prompt, message_hash=sha256_bytes(prompt.encode()))
        assert runtime.run_unit(turn, lambda _: None).status == UnitStatus.COMPLETED
        with pytest.raises(ContractError, match="excludes recovery"):
            runtime.continue_unit(turn, lambda _: None)
        with pytest.raises(ContractError, match="already used"):
            runtime.run_unit(turn, lambda _: None)
        return "synthetic fixture"

    def verify_prepared_source(output, *, source_v2, prepared_source):
        assert output == tmp_path and source_v2
        return prepared_source(request, None, handle, store, public, {"fixture": True}, synthetic_dispatch, lambda: True)

    monkeypatch.setattr(live, "run_prepared_experiment", exercise)
    monkeypatch.setattr(live, "_run", verify_prepared_source)
    assert live.run_source() == "synthetic fixture"
    with pytest.raises(ContractError, match="already reserved"):
        live.run_source()
    assert fixtures == [b"public DEV-06 fixture"]
