"""Curator-side track B evaluator (DL-044): judge one frozen track B patch with the hidden tests.

Runs only inside the curator boundary, as its own process, from the curator kit:

    <kit>/private/<candidate_id>/eval.json   test_patch, FAIL_TO_PASS, PASS_TO_PASS (dataset fields)
    <kit>/private/<candidate_id>/gold.patch  the dataset ``patch`` (calibration only)

``calibrate`` runs the hidden tests on the public base without and with the gold patch and writes
``calibration.json``: the FAIL_TO_PASS tests that fail at the base and pass with gold, and the
PASS_TO_PASS tests that pass with gold. Only those count. ``evaluate`` judges a run's frozen patch:

1. a fresh ``--network none`` container from the pinned task image rebuilds the public base commit
   (environment commit and public tests, ``container_overlay``) and checks it equals the request;
2. the agent's changed files from the run's artifacts are written, deletions applied;
3. files the test patch touches are reset to the public base, then the test patch is applied
   (the usual SWE-bench rule: the agent's own test edits never decide the verdict);
4. pytest runs the files of the calibrated test IDs (a missing node ID would abort a node-ID run)
   and the IDs are read from its JUnit report; functional = every FAIL_TO_PASS passes, regression = every
   PASS_TO_PASS passes.

Only ``EvaluationResult`` records and the manifest hash leave the kit. Messages never echo test
names or private content.
"""

import argparse
from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import sys
import tarfile
from time import monotonic
from uuid import uuid4

from aah.domain import CheckStatus, ContractError, EvaluationResult, EvaluationStatus, FrozenPatch, canonical_json_bytes, load_record, sha256_bytes
from aah.runtime.container_checks import MARKER, OUTPUT_LIMIT, _cases
from aah.runtime.container_exec import HARDENING, WORKDIR
from aah.runtime.container_overlay import SAFE, container_script, container_tar
from aah.workspace.patch import verified_bytes
from aah.workspace.snapshot import checked_path, disjoint, read_regular
from benchmarks.track_b import public
from evaluation.runner import EvaluationRequest, write_result

PROFILE = "track-b-curator-docker-v1"
CHECKOUT = Path(__file__).resolve().parents[1]
TIMEOUT_SECONDS = 1800
PYTEST = ("python", "-m", "pytest", "-p", "no:cacheprovider", "-q", "--tb=no", "--junitxml=/tmp/aah/junit.xml")
DIFF_PATH = re.compile(r"^diff --git a/(\S+) b/(\S+)$", re.MULTILINE)
EVAL_KEYS = {"candidate_id", "dataset_revision", "test_patch", "fail_to_pass", "pass_to_pass"}


def node_to_case(node_id):
    """pytest node ID -> the JUnit ``classname::name`` ID that ``_cases`` reports."""
    file, *rest = node_id.split("::")
    if not rest or not file.endswith(".py"):
        raise ContractError("a hidden test ID is not a pytest node ID")
    *classes, name = rest
    module = PurePosixPath(file[:-3]).as_posix().replace("/", ".")
    return ".".join((module, *classes)) + "::" + name


def patch_paths(text):
    paths = set()
    for a, b in DIFF_PATH.findall(text):
        paths.update((a, b))
    for path in paths:
        pure = PurePosixPath(path)
        if pure.is_absolute() or ".." in pure.parts or pure.parts[0] == ".git":
            raise ContractError("the test patch names an unsafe path")
    return sorted(paths)


def evaluator_sha256():
    sources = [Path(__file__), CHECKOUT / "src/aah/runtime/container_overlay.py",
               CHECKOUT / "src/aah/runtime/container_checks.py"]
    return sha256_bytes(canonical_json_bytes({p.name: sha256_bytes(p.read_bytes().replace(b"\r\n", b"\n"))
                                              for p in sources}))


@dataclass
class Submission:
    files: dict  # {path: bytes} written over the public base
    deleted: tuple = ()
    gold_patch: bytes | None = None  # calibration: applied with git apply instead


def submission_from_artifacts(patch, artifacts):
    """The agent's changed files, read from the run's content-addressed artifacts."""
    verified_bytes(artifacts, "patches", patch.patch_hash)
    snapshot = json.loads(verified_bytes(artifacts, "snapshots", patch.snapshot_id))
    if snapshot["base_commit"] != patch.base_commit or not snapshot["complete"]:
        raise ContractError("the frozen patch snapshot does not match its base")
    present = {e["path"]: e for e in snapshot["files"] if e["state"] == "present"}
    files, deleted = {}, []
    for path in patch.changed_paths:
        if path in present:
            files[path] = verified_bytes(artifacts, "blobs", present[path]["sha256"])
        else:
            deleted.append(path)
    return Submission(files, tuple(sorted(deleted)))


class TrackBKit:
    def __init__(self, kit, candidate_id):
        self.kit = checked_path(kit)
        disjoint(CHECKOUT, self.kit)
        self.task = public.load(candidate_id)
        self.directory = self.kit / "private" / candidate_id
        raw = read_regular(self.directory / "eval.json")[0]
        spec = json.loads(raw)
        if (set(spec) != EVAL_KEYS or spec["candidate_id"] != candidate_id
                or spec["dataset_revision"] != public.DATASET_REVISION or not spec["fail_to_pass"]):
            raise ContractError("eval.json does not match the track B kit format")
        self.spec, self.spec_sha256 = spec, sha256_bytes(raw)
        self.test_patch = spec["test_patch"].encode("utf-8")
        self.reset_paths = patch_paths(spec["test_patch"])
        self.environment = public.ENVIRONMENT.get(candidate_id, {})
        self.environment_hash = sha256_bytes(canonical_json_bytes(
            {"profile": PROFILE, "image": self.task.image, "hardening": list(HARDENING), "pytest": list(PYTEST)}))

    # -- calibration --------------------------------------------------------------------------
    def calibration(self):
        path = self.directory / "calibration.json"
        raw = read_regular(path)[0]
        record = json.loads(raw)
        if record.get("eval_sha256") != self.spec_sha256 or record.get("evaluator_sha256") != evaluator_sha256():
            raise ContractError("calibration.json is stale; run calibrate again")
        return record, sha256_bytes(raw)

    def manifest_hash(self):
        _, calibration_sha256 = self.calibration()
        return sha256_bytes(canonical_json_bytes({
            "profile": PROFILE, "candidate_id": self.task.candidate_id, "image": self.task.image,
            "public_record_sha256": self.task.record_sha256, "environment": self.environment,
            "eval_sha256": self.spec_sha256, "calibration_sha256": calibration_sha256,
            "evaluator_sha256": evaluator_sha256()}))

    def calibrate(self):
        ids = sorted(set(self.spec["fail_to_pass"]) | set(self.spec["pass_to_pass"]))
        base, _ = self.run(Submission({}), ids)
        gold, commit = self.run(Submission({}, gold_patch=read_regular(self.directory / "gold.patch")[0]), ids)
        if base is None or gold is None:
            raise ContractError("calibration could not run the hidden tests")
        f2p = [t for t in self.spec["fail_to_pass"] if base.get(t) != "PASS" and gold.get(t) == "PASS"]
        p2p = [t for t in self.spec["pass_to_pass"] if gold.get(t) == "PASS"]
        if not f2p:
            raise ContractError("no FAIL_TO_PASS test fails at the public base and passes with gold")
        record = {"schema_version": "1.0", "candidate_id": self.task.candidate_id, "public_commit": commit,
                  "eval_sha256": self.spec_sha256, "evaluator_sha256": evaluator_sha256(),
                  "fail_to_pass": f2p, "pass_to_pass": p2p,
                  "dropped": {"fail_to_pass": len(self.spec["fail_to_pass"]) - len(f2p),
                              "pass_to_pass": len(self.spec["pass_to_pass"]) - len(p2p)}}
        (self.directory / "calibration.json").write_bytes(canonical_json_bytes(record))
        return record

    # -- one container run ----------------------------------------------------------------------
    def run(self, submission, node_ids):
        """Returns ({node ID: PASS|FAIL|NOT_RUN}, public commit) or (None, reason)."""
        overlay = container_script(self.task.upstream_base, list(self.task.overlay), WORKDIR,
                                   tuple(sorted(self.environment.items())))
        git = shlex.join(("git", *SAFE))
        bundle = io.BytesIO()
        with tarfile.open(fileobj=bundle, mode="w", format=tarfile.PAX_FORMAT) as archive:
            def add(name, data, mode=0o644):
                info = tarfile.TarInfo(name)
                info.size, info.mode = len(data), mode
                archive.addfile(info, io.BytesIO(data))
            add("overlay.sh", overlay.encode("utf-8"))
            add("public.tar", container_tar(self.task.overlay))
            add("test.patch", self.test_patch)
            add("deleted", b"".join(p.encode("utf-8") + b"\0" for p in submission.deleted))
            add("reset", b"".join(p.encode("utf-8") + b"\0" for p in self.reset_paths))
            if submission.gold_patch is not None:
                add("gold.patch", submission.gold_patch)
            for path, data in sorted(submission.files.items()):
                add("files/" + path, data)
        script = "\n".join((
            "set -e; mkdir -p /tmp/aah; tar -xf - -C /tmp/aah; cd " + WORKDIR,
            "commit=$(sh /tmp/aah/overlay.sh < /tmp/aah/public.tar | tail -n 1); echo \"AAH_COMMIT $commit\"",
            "if [ -d /tmp/aah/files ]; then cp -a /tmp/aah/files/. ./; fi",
            "xargs -0 -r rm -f -- < /tmp/aah/deleted",
            f"if [ -f /tmp/aah/gold.patch ]; then {git} apply --whitespace=nowarn /tmp/aah/gold.patch "
            "|| { echo AAH_GOLD_REJECTED; exit 0; }; fi",
            f"while IFS= read -r -d '' p; do if {git} cat-file -e \"$commit:$p\" 2>/dev/null; "
            f"then {git} checkout \"$commit\" -- \"$p\"; else rm -f -- \"$p\"; fi; done < /tmp/aah/reset",
            f"{git} apply --whitespace=nowarn /tmp/aah/test.patch || {{ echo AAH_TEST_PATCH_REJECTED; exit 0; }}",
            "set +e; \"$@\" > /tmp/aah/pytest.out 2>&1; code=$?",
            "printf '\\n@@AAH-JUNIT@@\\n'; cat /tmp/aah/junit.xml 2>/dev/null; exit 0"))
        name = f"aah-eval-{uuid4().hex[:12]}"
        argv = ["docker", "run", "-i", "--rm", "--name", name, "--network", "none", *HARDENING,
                "--entrypoint", "bash", self.task.image, "-c", script, "aah-eval", *PYTEST,
                *sorted({node.split("::")[0] for node in node_ids})]
        try:
            done = subprocess.run(argv, input=bundle.getvalue(), capture_output=True, timeout=TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", name], capture_output=True)
            return None, "EVALUATOR_TIMEOUT_REVIEW"
        out = done.stdout[-OUTPUT_LIMIT:]
        found = re.search(rb"AAH_COMMIT ([0-9a-f]{40})", out)
        if found is None:
            return None, "PUBLIC_BASE_UNAVAILABLE"
        commit = found.group(1).decode()
        if b"AAH_GOLD_REJECTED" in out:
            return None, "GOLD_PATCH_REJECTED"
        if b"AAH_TEST_PATCH_REJECTED" in out:
            return None, "TEST_PATCH_REJECTED"
        if MARKER not in out:
            return None, "EVALUATOR_ENV_ERROR"
        cases = {c.test_id: c.status for c in _cases(out.rsplit(MARKER, 1)[1])}
        return {node: cases.get(node_to_case(node), "NOT_RUN") for node in node_ids}, commit

    # -- verdict --------------------------------------------------------------------------------
    def evaluate(self, request, artifacts):
        started = monotonic()
        manifest = self.manifest_hash()
        calibration, calibration_sha256 = self.calibration()
        bundle_hash = sha256_bytes(canonical_json_bytes({"eval": self.spec_sha256, "calibration": calibration_sha256}))
        patch = request.patch
        not_run = (CheckStatus.NOT_RUN,) * 3

        def result(status, suites, reason, patch_hash=None):
            return EvaluationResult(request.run_id, self.task.candidate_id, request.base_commit, patch_hash, manifest,
                                    bundle_hash, self.environment_hash, status, *suites,
                                    int((monotonic() - started) * 1000), reason, None)

        if (request.task_id, request.manifest_hash) != (self.task.candidate_id, manifest):
            return result(EvaluationStatus.NOT_RUN, not_run, "REQUEST_IDENTITY_MISMATCH")
        if patch is None or not patch.applicable:
            return result(EvaluationStatus.NOT_EVALUABLE, not_run, "NO_EVALUABLE_PATCH")
        if (patch.run_id, patch.base_commit) != (request.run_id, request.base_commit):
            return result(EvaluationStatus.NOT_RUN, not_run, "REQUEST_IDENTITY_MISMATCH")
        try:
            submission = submission_from_artifacts(patch, checked_path(artifacts))
        except (ContractError, OSError, ValueError, KeyError):
            return result(EvaluationStatus.INFRA_ERROR, not_run, "PATCH_REPLAY_ERROR")
        f2p, p2p = calibration["fail_to_pass"], calibration["pass_to_pass"]
        statuses, commit = self.run(submission, sorted(set(f2p) | set(p2p)))
        if statuses is None:
            return result(EvaluationStatus.INFRA_ERROR, not_run, commit, patch.patch_hash)
        if commit != request.base_commit or commit != calibration["public_commit"]:
            return result(EvaluationStatus.NOT_RUN, not_run, "PUBLIC_BASE_MISMATCH")
        functional = CheckStatus.PASS if all(statuses[t] == "PASS" for t in f2p) else CheckStatus.FAIL
        regression = CheckStatus.PASS if all(statuses[t] == "PASS" for t in p2p) else CheckStatus.FAIL
        passed = functional == regression == CheckStatus.PASS
        reason = None if passed else "FUNCTIONAL_FAILURE" if functional == CheckStatus.FAIL else "REGRESSION_FAILURE"
        # Track B has no instruction suite: the request only asks to resolve the issue.
        return result(EvaluationStatus.PASS if passed else EvaluationStatus.FAIL, (functional, regression, CheckStatus.PASS), reason,
                      patch.patch_hash)


def dev_request(run, candidate_id, manifest):
    """Dev only: the request for a recorded run directory, bound to the kit that judges it."""
    report = json.loads(read_regular(checked_path(run) / "report.json")[0])
    patch = report.get("frozen_patch")
    frozen = load_record(FrozenPatch, canonical_json_bytes({"schema_version": "1.0", **patch})) if patch else None
    base = frozen.base_commit if frozen else None
    if base is None or report["run_id"] != frozen.run_id:
        raise ContractError("the run has no frozen patch to judge")
    return EvaluationRequest(report["run_id"], candidate_id, base, manifest, frozen)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("calibrate", "manifest", "evaluate"))
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--request", type=Path, help="EvaluationRequest JSON (Main)")
    parser.add_argument("--run", type=Path, help="a Dev run directory (<results>/<run_id>/); the request is "
                        "built from its report.json and bound to this kit's manifest")
    parser.add_argument("--artifacts", type=Path)
    parser.add_argument("--results", type=Path)
    args = parser.parse_args(argv)
    try:
        kit = TrackBKit(args.kit, args.task)
        if args.mode == "calibrate":
            record = kit.calibrate()
            print("TRACK_B_CALIBRATED", args.task, len(record["fail_to_pass"]), len(record["pass_to_pass"]),
                  "dropped", record["dropped"]["fail_to_pass"], record["dropped"]["pass_to_pass"])
            return 0
        if args.mode == "manifest":
            print("TRACK_B_CURATOR_MANIFEST", args.task, kit.manifest_hash())
            return 0
        if args.results is None or (args.request is None) == (args.run is None):
            parser.error("evaluate needs --results and exactly one of --request or --run")
        if args.run is not None:
            request, artifacts = dev_request(args.run, args.task, kit.manifest_hash()), args.run / "artifacts"
        else:
            if args.artifacts is None:
                parser.error("--request needs --artifacts")
            request, artifacts = load_record(EvaluationRequest, read_regular(args.request)[0]), args.artifacts
        verdict = kit.evaluate(request, artifacts)
        write_result(args.results, verdict)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print("TRACK_B_CURATOR_BLOCKED", str(error) if isinstance(error, ContractError) else type(error).__name__,
              file=sys.stderr)
        return 2
    print("TRACK_B_CURATOR_VERDICT", verdict.run_id, verdict.status, verdict.error_code or "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
