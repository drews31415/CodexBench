"""Bind DEV-07/08 public checks to pinned inputs and to the submitted snapshot."""

import json
from pathlib import Path
import subprocess
from time import monotonic
from uuid import uuid4

from aah.domain import ApprovedCheckSpec, CheckResult, CheckStatus, ContractError, canonical_json_bytes, sha256_bytes
from aah.workspace import WorkspaceError, export_revision, read_snapshot_file
from aah.workspace.checks import PublicCheckRunner
from aah.workspace.patch import read_manifest
from benchmarks.smoke import docker_worker

from . import dev_candidates_preflight, dev_snapshot_worker
from .dev_candidates_preflight import ROOT, FLAGS, PUBLIC_KINDS, TIMEOUT_MS, case_result


DRAFT = ROOT / "configs/followup/dev07-dev08-review-draft.json"
ENTRY_POINTS = {"DEV-07": "preview_enabled", "DEV-08": "load_layout"}
PROFILE = "dev-public-snapshot-docker-v1"
PARSER = "dev-public-snapshot-frames-v1"


def public_runner(task_id, *, identity=None, transport=None):
    entry = ENTRY_POINTS[task_id]
    draft_bytes = DRAFT.read_bytes()
    pin = json.loads(draft_bytes)["candidates"][task_id]
    task_path = ROOT / "benchmarks/followup" / task_id / "task.json"
    task_bytes = task_path.read_bytes()
    task = json.loads(task_bytes)
    base = task_path.parent / "base"
    revision = export_revision(base)
    if (pin["task"] != {"path": task_path.relative_to(ROOT).as_posix(), "sha256": sha256_bytes(task_bytes)}
            or revision != pin["baseline_revision"] or task["task_id"] != task_id
            or task["task_family_id"] != pin["task_family_id"] or set(task["public_checks"]) != set(PUBLIC_KINDS)):
        raise ContractError("Dev public benchmark inputs do not match their draft")
    selectors = {kind: tuple(selector.split("::")) for kind, selector in task["public_checks"].items()}
    suites = {path: (base / path).read_bytes() for path, _ in selectors.values()}
    modules = task["modules"]
    worker = Path(dev_snapshot_worker.__file__).read_bytes().replace(b"\r\n", b"\n")
    checker = Path(__file__).read_bytes().replace(b"\r\n", b"\n")
    receipt_parser = Path(dev_candidates_preflight.__file__).read_bytes().replace(b"\r\n", b"\n")
    environment = {"docker": identity if identity is not None else docker_worker.identity(), "flags": FLAGS,
                   "worker_sha256": sha256_bytes(worker), "checker_sha256": sha256_bytes(checker),
                   "receipt_parser_sha256": sha256_bytes(receipt_parser)}
    environment_hash = sha256_bytes(canonical_json_bytes(environment))
    specs = [ApprovedCheckSpec(
        check_id=f"{task_id}-{kind}", kind=kind, argv=("python", *FLAGS, "dev_snapshot_worker.py"), cwd=".",
        timeout_ms=TIMEOUT_MS, parser_id=PARSER, required=True, check_version="1", environment_profile_id=PROFILE,
        trusted_test_ref=(base / path).relative_to(ROOT).as_posix(), trusted_test_hash=sha256_bytes(suites[path]),
    ) for kind, (path, _) in selectors.items()]
    run_worker = transport or docker_worker.run

    def check(snapshot, check_id, artifact_root, *, deadline, turn_id):
        def execute(bound, spec, stop_at, active_turn):
            started = monotonic()
            path, test_name = selectors[spec.kind]

            def result(status, *, warning=None, case=None):
                return CheckResult(
                    str(uuid4()), spec.check_id, spec.check_definition_hash, active_turn, bound.snapshot_id, status,
                    "TRUSTED_RUNNER" if case else "UNVERIFIED_OBSERVATION", 0 if case else None,
                    int((monotonic() - started) * 1_000), environment_hash, PARSER, (case,) if case else (),
                    None, None, (warning,) if warning else (),
                )

            if (bound.repo_id, bound.base_commit) != (task_id, revision):
                raise ContractError("Public check snapshot does not belong to the registered Dev task")
            try:
                manifest = read_manifest(artifact_root, bound)
                present = {item["path"] for item in manifest["files"] if item["state"] == "present"}
                if present != {*modules, *suites}:
                    return result(CheckStatus.NOT_RUN, warning="CANDIDATE_FILE_SET_CHANGED")
                if read_snapshot_file(artifact_root, bound, path) != suites[path]:
                    return result(CheckStatus.NOT_RUN, warning="PUBLIC_TEST_CHANGED")
                sources = {module: read_snapshot_file(artifact_root, bound, module) for module in modules}
                if any(len(body) > 8_192 for body in sources.values()):
                    return result(CheckStatus.NOT_RUN, warning="CANDIDATE_TOO_LARGE")
                try:
                    files = {key: raw.decode("utf-8") for key, raw in {**sources, path: suites[path]}.items()}
                except UnicodeDecodeError:
                    return result(CheckStatus.NOT_RUN, warning="CANDIDATE_ENCODING_UNSUPPORTED")
                payload = canonical_json_bytes(
                    {"files": files, "modules": modules, "entry": entry, "test_path": path, "test_name": test_name})
                if len(payload) > 32_768:
                    return result(CheckStatus.NOT_RUN, warning="CANDIDATE_PAYLOAD_TOO_LARGE")
                receipt = run_worker(worker, FLAGS, payload, stop_at)
                if receipt.returncode == 2:
                    return result(CheckStatus.NOT_RUN, warning="SUBMISSION_BOUNDARY_UNVERIFIED")
                if receipt.returncode or len(receipt.stdout) > 4_096:
                    raise ValueError("Public Docker worker did not return a bounded test receipt")
                observed = json.loads(receipt.stdout)
                if not isinstance(observed, dict) or observed.keys() != {"error_type", "frames"}:
                    raise ValueError("Invalid public Docker worker observation")
                case = case_result(task["public_checks"][spec.kind], observed, sources, modules)
                return result(case.status, case=case)
            except docker_worker.CleanupUnconfirmed:
                raise
            except (TimeoutError, subprocess.TimeoutExpired):
                return result(CheckStatus.TIMEOUT, warning="DEV_PUBLIC_WORKER_TIMEOUT")
            except (WorkspaceError, OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
                return result(CheckStatus.INFRA_ERROR, warning="DEV_PUBLIC_CHECK_UNAVAILABLE")

        return PublicCheckRunner(specs, environment_hash=environment_hash, execute=execute).run_approved(
            snapshot, check_id, deadline, turn_id=turn_id)

    evidence = {
        "task_id": task_id, "baseline_revision": revision, "draft_sha256": sha256_bytes(draft_bytes),
        "environment": environment, "environment_hash": environment_hash,
        "check_definition_hashes": {spec.check_id: spec.check_definition_hash for spec in specs},
        "check_ids": sorted(spec.check_id for spec in specs),
    }
    return check, evidence
