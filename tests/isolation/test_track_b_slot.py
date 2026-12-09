"""DL-044 B1: a track B slot feeds the existing evidence path (raw events, snapshot, diff,
Evidence Ledger, frozen patch) through the host mirror. Fake model, no real model call."""

import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
import uuid

import pytest

from aah.domain import Condition, FixedRequirements, RepositoryRef, RunRequest, resolve_condition, sha256_bytes
from aah.evidence.ledger import EvidenceLedger
from aah.reporting.store import RunStore
from aah.runtime.container_exec import ContainerPlan
from aah.runtime.container_slot import run_container_slot, turn_command
from aah.runtime.observer import Observer

from benchmarks.smoke import live_dev01
from benchmarks.smoke.live_s1 import Dev01EventRuntime

from test_track_b_run import DOCKER, Outside, leftovers


def test_turn_command_keeps_track_a_flags_and_turns_off_the_codex_sandbox():
    fresh = turn_command(("--model", "m"))
    assert fresh[:3] == ("exec", "--model", "m") and fresh[-2:] == ("--", "-") and "--ephemeral" in fresh
    assert 'sandbox_mode="danger-full-access"' in fresh and "--ignore-user-config" in fresh
    for command in (fresh, turn_command(("--model", "m"), session_id=str(uuid.uuid4()))):
        assert 'web_search="disabled"' in command and "features.multi_agent=false" in command
    sid = str(uuid.uuid4())
    resumed = turn_command(("--model", "m"), session_id=sid)
    assert resumed[:2] == ("exec", "resume") and resumed[-2:] == (sid, "-") and "--ephemeral" not in resumed


@DOCKER
def test_container_turn_reaches_the_evidence_ledger_through_the_host_mirror(tmp_path):
    from aah.runtime.container_slot import export_source
    image = os.environ["AAH_TRACK_B_TASK_IMAGE"]
    client = os.environ.get("AAH_TRACK_B_CLIENT_IMAGE", "python:3.12-slim")
    commit = export_source(image, tmp_path / "public" / "source")
    run = f"t{uuid.uuid4().hex[:10]}"
    script = ("echo '# aah' >> /testbed/CONTRIBUTING.md; mkdir -p /testbed/aah_dir; echo added > /testbed/aah_dir/new.txt; "
              "rm /testbed/LICENSE; echo done")
    request = RunRequest(str(uuid.uuid4()), "track-b-p01", "track-b-ledger-test",
                         RepositoryRef("p01", tmp_path / "public" / "source", commit),
                         FixedRequirements("track-b-p01", "probe", sha256_bytes(b"probe"), "track-b", ()),
                         resolve_condition(Condition.A), "0" * 64, "research")
    seen = {}
    with Outside(run, client, FAKE_SCRIPT=script, FAKE_LOG_TOOLS="1") as outside:
        plan = ContainerPlan(run, image, client, Path(os.environ["AAH_CODEX_LINUX_BIN"]),
                             egress_allow=(f"{outside.api}:8080",), egress_network=outside.network)
        config = outside.codex_args()[outside.codex_args().index("-c"):-1]
        config = tuple(a for a in config if a not in ("-s", "danger-full-access"))

        def experiment(manager, handle, dispatch, unchanged):
            store = RunStore(tmp_path / "runs" / request.run_id, request.run_id)
            ledger = EvidenceLedger(store)
            observer = Observer(store, ledger)
            runtime = Dev01EventRuntime(request, handle, store.root, None, dispatch, live_dev01._event_summary,
                                        live_dev01.EVENT_TYPES, unchanged)
            before = manager.snapshot(handle)
            turn = SimpleNamespace(turn_id="turn-0001")
            result = dispatch(b"run the probe", 120, persist=False, session_id=None)
            outcome = runtime.outcome(turn, result, lambda event: observer.receive(event, turn.turn_id))
            after = manager.snapshot(handle)
            diff = manager.diff(before, after)
            observer.collect(outcome, before, after, diff, ())
            seen.update(status=outcome.status, quiet=outcome.process_quiescent, changed=diff.changed_paths,
                        records=[r.kind for r in ledger.view().records], unchanged=unchanged(),
                        frozen=manager.freeze_patch(handle, after).changed_paths,
                        mirror_new=(handle.root / "aah_dir" / "new.txt").read_bytes(),
                        mirror_license=(handle.root / "LICENSE").exists())

        operator = {}
        run_container_slot(request, plan=plan, credentials=(), work_root=tmp_path / "work",
                           artifact_root=tmp_path / "artifacts", operator=operator, experiment=experiment,
                           config=config, turn_seconds=120)
        logs = subprocess.run(["docker", "logs", outside.api], capture_output=True, text=True).stdout.splitlines()
    offered = [json.loads(line)["tools"] for line in logs if line.startswith("{")]
    assert offered and all("web_search" not in tools and not any(t.startswith("multi_agent") for t in tools)
                           and "exec_command" in tools for tools in offered)
    print(json.dumps({**{k: v for k, v in seen.items() if k != "mirror_new"}, "operator": operator}, default=str))
    assert seen["status"] == "COMPLETED" and seen["quiet"] and seen["unchanged"]
    assert set(seen["changed"]) == {"CONTRIBUTING.md", "aah_dir/new.txt", "LICENSE"} == set(seen["frozen"])
    assert seen["mirror_new"].strip() == b"added" and not seen["mirror_license"]
    assert seen["records"], "the ledger recorded no evidence"
    assert operator["launch_attempts"] == 1 and operator["container_cleanup_confirmed"] and operator["workspace_cleaned"]
    assert operator["credential_leak"] is False and leftovers(run) == []
