"""Track B public checks (DL-044 B1): run approved pytest selectors on a *snapshot* in a fresh,
network-free container from the pinned task image.

Same callable shape as the track A check runners: ``check(snapshot, check_id, artifact_root, *,
deadline, turn_id) -> CheckResult``. The agent's own container is never used: the snapshot's
changes against the base (from the Evidence Ledger artifacts) are copied into a new container,
the public test files are always staged from the pinned base (as the track A Main runner reads its
suites from the pinned base; an agent edit is recorded as ``PUBLIC_TEST_RESTORED``), and pytest
writes JUnit XML that is parsed into test cases.

Which selectors are public is a curator decision (B2); this module only runs what it is given.
"""

from dataclasses import dataclass
import io
import re
import subprocess
import tarfile
from time import monotonic
from pathlib import Path
from uuid import uuid4
import xml.etree.ElementTree as ET

from aah.domain import (
    ApprovedCheckSpec, CheckResult, CheckStatus, ContractError, TestCaseResult, canonical_json_bytes, sha256_bytes,
)
from aah.workspace import WorkspaceError
from aah.workspace.checks import PublicCheckRunner
from aah.workspace.patch import read_manifest, read_snapshot_file

from .container_exec import HARDENING, PINNED, WORKDIR

PARSER = "swe-live-pytest-junit-v1"
PROFILE = "swe-live-container-v1"
MARKER = b"\n@@AAH-JUNIT@@\n"
OUTPUT_LIMIT = 8 * 1024 * 1024
PYTEST = ("python", "-m", "pytest", "-p", "no:cacheprovider", "-q", "--tb=short", "--junitxml=/tmp/aah/junit.xml")
# A "--tb=short" traceback line naming a frame: "path.py:LINE: in func" or "path.py:LINE: Error".
FRAME = re.compile(r"^(\S[^:\n]*\.py):(\d+): ", re.MULTILINE)
# Applies the staged snapshot (files/ and a NUL-separated deleted list), runs pytest, then prints
# the JUnit report after a marker. The pytest exit code is the container's exit code.
SCRIPT = ("set -e; mkdir -p /tmp/aah; tar -xf - -C /tmp/aah; cd " + WORKDIR + "; "
          "if [ -s /tmp/aah/deleted ]; then xargs -0 rm -f -- < /tmp/aah/deleted; fi; "
          "if [ -d /tmp/aah/files ]; then cp -a /tmp/aah/files/. " + WORKDIR + "/; fi; "
          "set +e; \"$@\" > /tmp/aah/out.txt 2>&1; code=$?; tail -c 200000 /tmp/aah/out.txt; "
          "printf '\\n@@AAH-JUNIT@@\\n'; cat /tmp/aah/junit.xml 2>/dev/null; exit $code")


@dataclass(frozen=True)
class PytestCheck:
    check_id: str
    kind: str  # "P-FUNC" or "P-REG"
    selectors: tuple
    trusted_paths: tuple  # public test files that must stay unchanged
    timeout_ms: int = 300_000


def frames(text):
    """``(path, line)`` frames of a short traceback, outermost first; ``/testbed/`` stripped."""
    out = []
    for match in FRAME.finditer(text or ""):
        path = match.group(1)
        if path.startswith(WORKDIR + "/"):
            path = path[len(WORKDIR) + 1:]
        out.append((path, int(match.group(2))))
    return out


def stable_frame(found, snapshot_file):
    """Deepest frame inside the snapshot with the line in range (the track A rule); else None.
    ``snapshot_file(path)`` returns the snapshot's bytes or None."""
    for path, line in reversed(found):
        if path.startswith("/") or ".." in path.split("/"):
            continue
        body = snapshot_file(path)
        if body is not None and 1 <= line <= len(body.splitlines()):
            return {"path": path, "line": line}
    return None


def _cases(xml_bytes, check_id="", snapshot_file=lambda path: None):
    if not xml_bytes.strip():
        return ()
    root = ET.fromstring(xml_bytes)
    cases = []
    for case in root.iter("testcase"):
        test_id = f"{case.get('classname', '')}::{case.get('name', '')}"
        problem = next((child for child in case if child.tag in ("failure", "error")), None)
        skipped = next((child for child in case if child.tag == "skipped"), None)
        if problem is not None:
            kind = problem.get("type") or problem.tag
            message = (problem.get("message") or "").splitlines()[0][:500] if problem.get("message") else None
            frame = stable_frame(frames(problem.text), snapshot_file)
            fingerprint = sha256_bytes(canonical_json_bytes((check_id, test_id, kind, message, frame)))
            cases.append(TestCaseResult(test_id, CheckStatus.FAIL, kind, message, frame, fingerprint))
        elif skipped is not None:
            cases.append(TestCaseResult(test_id, CheckStatus.NOT_RUN, None, None, None, None))
        else:
            cases.append(TestCaseResult(test_id, CheckStatus.PASS, None, None, None, None))
    unique = {}
    for case in cases:
        unique.setdefault(case.test_id, case)
    return tuple(unique.values())


def _changes(artifact_root, snapshot, base):
    """``(present entries, changed paths, deleted paths)`` of the snapshot relative to ``base``."""
    manifest = read_manifest(artifact_root, snapshot)
    present = {e["path"]: e for e in manifest["files"] if e["state"] == "present"}
    changed = sorted(p for p, e in present.items() if p not in base or base[p].digest != e["sha256"])
    deleted = sorted(p for p in base if p not in present)
    return present, changed, deleted


def _stage(artifact_root, snapshot, base, pinned=None):
    """Tar of the files changed relative to ``base`` under files/, plus the deleted list.
    ``pinned`` (``{path: base entry}``) are trusted test files: always staged with their pinned
    bytes, whatever the snapshot holds (the track A Main rule: suites never come from the agent)."""
    pinned = pinned or {}
    present, changed, deleted = _changes(artifact_root, snapshot, base)
    deleted = [p for p in deleted if p not in pinned]
    changed = sorted(set(changed) - set(pinned))
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as archive:
        listing = b"".join(p.encode("utf-8") + b"\0" for p in deleted)
        info = tarfile.TarInfo("deleted")
        info.size = len(listing)
        archive.addfile(info, io.BytesIO(listing))
        for path in changed:
            data = read_snapshot_file(artifact_root, snapshot, path)
            info = tarfile.TarInfo("files/" + path)
            info.size = len(data)
            info.mode = 0o755 if present[path]["mode"] == "100755" else 0o644
            archive.addfile(info, io.BytesIO(data))
        for path, entry in sorted(pinned.items()):
            info = tarfile.TarInfo("files/" + path)
            info.size = len(entry.data)
            info.mode = 0o755 if entry.mode == "100755" else 0o644
            archive.addfile(info, io.BytesIO(entry.data))
    return buffer.getvalue()


def container_checks(task_image, base, checks, *, repo_id, base_commit, runner_source=None, image_base=None):
    """Build the check callable and its evidence for ``checks`` (``PytestCheck``) on ``task_image``.

    ``base`` is the run's base (with B2 public test files, the public base commit); trusted test
    files are compared against it. ``image_base`` is what the image's /testbed holds (the upstream
    commit); the snapshot is staged against it. It defaults to ``base``."""
    image_base = base if image_base is None else image_base
    if not PINNED.fullmatch(task_image):
        raise ContractError("task image must be pinned by digest")
    if not re.fullmatch(r"[0-9a-f]{40}", base_commit):
        raise ContractError("base commit must be a full git commit ID")
    source = runner_source if runner_source is not None else Path(__file__).read_bytes().replace(b"\r\n", b"\n")
    environment = {"image": task_image, "runner_sha256": sha256_bytes(source), "hardening": list(HARDENING),
                   "network": "none", "pytest": list(PYTEST)}
    environment_hash = sha256_bytes(canonical_json_bytes(environment))
    by_id, specs = {}, []
    for item in checks:
        for path in item.trusted_paths:
            if path not in base:
                raise ContractError(f"trusted public test {path!r} is not in the base commit")
        trusted = canonical_json_bytes({p: base[p].digest for p in sorted(item.trusted_paths)})
        spec = ApprovedCheckSpec(
            check_id=item.check_id, kind=item.kind, argv=(*PYTEST, *item.selectors), cwd=".",
            timeout_ms=item.timeout_ms, parser_id=PARSER, required=True, check_version="1",
            environment_profile_id=PROFILE, trusted_test_ref=sorted(item.trusted_paths)[0],
            trusted_test_hash=sha256_bytes(trusted))
        by_id[item.check_id] = item
        specs.append(spec)

    def check(snapshot, check_id, artifact_root, *, deadline, turn_id):
        def execute(bound, spec, stop_at, active_turn):
            started = monotonic()
            item = by_id[spec.check_id]
            notes = []

            def result(status, *, warning=None, cases=(), exit_code=None):
                return CheckResult(
                    str(uuid4()), spec.check_id, spec.check_definition_hash, active_turn, bound.snapshot_id, status,
                    "TRUSTED_RUNNER" if cases else "UNVERIFIED_OBSERVATION", exit_code,
                    int((monotonic() - started) * 1000), environment_hash, PARSER, cases, None, None,
                    tuple(notes) + ((warning,) if warning else ()))

            if (bound.repo_id, bound.base_commit) != (repo_id, base_commit):
                raise ContractError("public check snapshot does not belong to this track B task")
            name = f"aah-check-{uuid4().hex[:12]}"
            try:
                _, changed, deleted = _changes(artifact_root, bound, base)
                # DL-044: like the track A Main runner, run the pinned public tests even when the agent
                # edited them; the edit is recorded as a warning, not a reason to skip the check.
                if set(item.trusted_paths) & (set(changed) | set(deleted)):
                    notes.append("PUBLIC_TEST_RESTORED")
                remaining = stop_at - monotonic()
                if remaining <= 0:
                    return result(CheckStatus.NOT_RUN, warning="DEADLINE_EXHAUSTED")
                staged = _stage(artifact_root, bound, image_base, {p: base[p] for p in item.trusted_paths})
                argv = ["docker", "run", "-i", "--rm", "--name", name, "--network", "none", *HARDENING,
                        "--entrypoint", "sh", task_image, "-c", SCRIPT, "aah-check", *spec.argv]
                try:
                    done = subprocess.run(argv, input=staged, capture_output=True, timeout=remaining)
                except subprocess.TimeoutExpired:
                    subprocess.run(["docker", "kill", name], capture_output=True)
                    return result(CheckStatus.TIMEOUT, warning="PUBLIC_CHECK_TIMEOUT")
                out = done.stdout[-OUTPUT_LIMIT:]
                if MARKER not in out:
                    return result(CheckStatus.INFRA_ERROR, warning="PUBLIC_CHECK_UNAVAILABLE", exit_code=done.returncode)
                def snapshot_file(path):
                    if path in item.trusted_paths:
                        return base[path].data
                    try:
                        return read_snapshot_file(artifact_root, bound, path)
                    except (WorkspaceError, ValueError, ContractError):
                        return None

                cases = _cases(out.rsplit(MARKER, 1)[1], spec.check_id, snapshot_file)
                code = done.returncode
                if code == 0 and cases:
                    status = CheckStatus.PASS
                elif code in (1, 2) and any(c.status == CheckStatus.FAIL for c in cases):
                    status = CheckStatus.FAIL  # failing tests, or collection errors the change caused
                elif code == 5 or not cases:
                    return result(CheckStatus.INFRA_ERROR, warning="NO_TESTS_COLLECTED", exit_code=code)
                else:
                    return result(CheckStatus.INFRA_ERROR, warning="PYTEST_ERROR", exit_code=code)
                return result(status, cases=cases, exit_code=code)
            except (WorkspaceError, OSError, ValueError, ET.ParseError, subprocess.SubprocessError):
                return result(CheckStatus.INFRA_ERROR, warning="PUBLIC_CHECK_UNAVAILABLE")
            finally:
                subprocess.run(["docker", "rm", "-f", name], capture_output=True)

        return PublicCheckRunner(specs, environment_hash=environment_hash, execute=execute).run_approved(
            snapshot, check_id, deadline, turn_id=turn_id)

    evidence = {"environment": environment, "environment_hash": environment_hash,
                "check_definition_hashes": {s.check_id: s.check_definition_hash for s in specs},
                "check_ids": sorted(by_id)}
    return check, evidence
