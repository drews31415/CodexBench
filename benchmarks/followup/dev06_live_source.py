"""Guarded operator entry point for a single DEV-06 v2 source attempt."""

from datetime import datetime, timezone
import json
from pathlib import PurePosixPath

from aah.domain import Condition, ContractError, canonical_json_bytes, resolve_condition, sha256_bytes
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run_prepared_experiment
from aah.workspace.snapshot import checked_path, read_regular
from benchmarks.smoke import live_dev01, s4

from .dev06_checks import ROOT, load_public_source, public_runner
from .dev06_preflight import _run


APPROVAL = ROOT / "configs/followup/dev06-source-v2-execution-authorization.json"
OUTPUT = ROOT / "results/followup-dev06-live-source"
CLAIM = "v2-source-claim.json"


def _read(path):
    return json.loads(read_regular(checked_path(path))[0])


def _pinned(pin):
    ref = PurePosixPath(pin["path"])
    if ref.is_absolute() or ".." in ref.parts or "\\" in pin["path"] or ":" in pin["path"]:
        raise ContractError("Unexpected DEV-06 public artifact path")
    path = checked_path(ROOT.joinpath(*ref.parts))
    raw = read_regular(path)[0]
    if not path.is_relative_to(ROOT) or sha256_bytes(raw) != pin["sha256"]:
        raise ContractError("DEV-06 public artifact differs from its reviewed hash")
    return raw


def source_authorization():
    if not APPROVAL.is_file():
        raise ContractError("DEV-06 v2 model execution approval is missing")
    authorization = _read(APPROVAL)
    source = load_public_source(source_v2=True)
    draft = _read(ROOT / "configs/followup/dev06-source-v2-draft.json")
    curator = _read(ROOT / "configs/followup/dev06-curator-manifest-approval.json")
    if ((authorization["kind"], authorization["status"], authorization["approved_draft_sha256"])
            != ("DEV06_V2_SOURCE_EXECUTION_AUTHORIZATION", "AUTHORIZED", source.draft_sha256)
            or authorization["source_scope"] != {**draft["source_scope"], "task_id": "DEV-06", "condition": "B"}
            or not authorization["authorization_evidence"]
            or (curator["kind"], curator["task_id"], curator["status"])
            != ("DEV06_CURATOR_MANIFEST_APPROVAL", "DEV-06", "APPROVED")
            or authorization["curator_manifest_sha256"] != curator["manifest_sha256"]):
        raise ContractError("DEV-06 source authorization differs from the reviewed scope")

    review = _read(ROOT / "configs/followup/dev06-public-review-v2.json")
    handoff = json.loads(_pinned(curator["handoff"]))
    _pinned(handoff["public_checker"])
    probe = json.loads(_pinned(handoff["public_preflight"]))
    history = _read(ROOT / s4.LIVE_PROBE)
    if ((review["task_id"], review["verdict"], review["revised_draft"]["sha256"])
            != ("DEV-06", "APPROVE", source.draft_sha256)
            or not handoff["vault_lock_confirmed"] or not handoff["guest_clean_shutdown_confirmed"]
            or handoff["curator_manifest_sha256"] != curator["manifest_sha256"]
            or (probe["status"], probe["draft_sha256"], probe["public_task_sha256"], probe["model_calls"])
            != ("PREFLIGHT_PASS", source.draft_sha256, source.task_sha256, 0)
            or not probe["workspace_cleanup_confirmed"]
            or history["codex_version"] != s4.LIVE_CONFIG.runtime_version
            or history["runtime_checks"]["RT03"]["passed"] is not True):
        raise ContractError("DEV-06 isolation, review, or runtime evidence is incomplete")
    return authorization


class SourceRuntime(s4.LiveRuntime):
    def open_run(self, request, workspace):
        if (self.opened or request != self.request or workspace != self.workspace
                or request.task_id != "DEV-06" or request.policies != resolve_condition(Condition.B)
                or not self.safe_to_finalize()):
            raise ContractError("Unbound DEV-06 source workspace or policy")
        self.opened = True

    def continue_unit(self, turn, on_event):
        raise ContractError("DEV-06 source authorization excludes recovery turns")


def run_source():
    authorization = source_authorization()
    # This fixed root owns the one-shot reservation, regardless of a run's UUID.
    claim = checked_path(OUTPUT / CLAIM, allow_missing=True)
    if claim.exists():
        raise ContractError("The DEV-06 v2 source slot is already reserved")

    def prepared(request, manager, handle, store, public, docker_identity, dispatch, unchanged):
        if request.config_hash != authorization["approved_draft_sha256"]:
            raise ContractError("DEV-06 draft changed after operator authorization")
        proposed = public.limits
        limits = Limits(**{key: proposed[key] for key in (
            "wall_ms", "max_turns", "max_recoveries", "max_transitions", "cleanup_reserve_ms")})
        check = public_runner(identity=docker_identity, source_v2=True, draft_sha256=request.config_hash)

        def require_observed_baseline(snapshot, check_id, artifact_root, **kwargs):
            result = check(snapshot, check_id, artifact_root, **kwargs)
            if kwargs["turn_id"] is None and result.status != ("FAIL" if check_id == "DEV-06-P-FUNC" else "PASS"):
                raise ContractError("DEV-06 public baseline differs from the observed task state")
            return result

        def reserve_and_dispatch(message, seconds, *, persist, session_id):
            with claim.open("xb") as reserved:
                reserved.write(canonical_json_bytes({"schema_version": "1.0", "run_id": request.run_id,
                                                     "draft_sha256": request.config_hash,
                                                     "message_sha256": sha256_bytes(message),
                                                     "reserved_at": datetime.now(timezone.utc).isoformat()}))
            return dispatch(message, seconds, persist=persist, session_id=session_id)

        runtime = SourceRuntime(request, handle, store.root, s4.LIVE_CONFIG, reserve_and_dispatch,
                                live_dev01._event_summary, live_dev01.EVENT_TYPES, unchanged)
        return run_prepared_experiment(request, runtime=runtime, config=s4.LIVE_CONFIG, manager=manager,
                                       handle=handle, store=store, limits=limits, check=require_observed_baseline,
                                       supplement_cap=proposed["supplement_cap"], baseline_checks=True,
                                       capture_checkpoint=True)

    return _run(OUTPUT, source_v2=True, prepared_source=prepared)


def main():
    try:
        report, path = run_source()
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("DEV06_SOURCE_BLOCKED", str(error))
        return 1
    print(report["status"], path)
    return 0 if report["status"] == "SOURCE_REPORT_RECORDED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
