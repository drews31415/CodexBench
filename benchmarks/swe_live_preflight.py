"""Run registered SWE-bench-Live public checks against the baseline snapshot."""

import argparse
from datetime import datetime, timezone
from hashlib import sha1, sha256
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
from time import monotonic
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "configs/followup/swe-bench-live-candidates.json"
OBSERVER = Path(__file__).with_name("swe_live_pytest_observer.py")
DOCKER = ("docker", "--context", "desktop-linux")
TEST_COMMAND = ("python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short")
RESTRICTIONS = (
    "--pull=never", "--network=none", "--read-only", "--user=65534:65534",
    "--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=128",
    "--memory=2g", "--log-driver=none", "--tmpfs=/tmp:rw,nosuid,nodev,size=64m,mode=1777",
    "--env=HOME=/tmp",
)
CHECK_BOOTSTRAP = r"""
set -eu
tar=/usr/bin/tar
if [ ! -x "$tar" ]; then
    tar=/bin/tar
fi
"$tar" -xf - -C /testbed
for python in /opt/miniconda3/envs/testbed/bin/python /opt/conda/envs/testbed/bin/python \
              /usr/local/bin/python /usr/bin/python3; do
    if [ -x "$python" ] && "$python" -c 'import pytest' >/dev/null 2>&1; then
        export PATH="${python%/*}:$PATH"
        exec "$python" "$@"
    fi
done
echo 'Could not locate a testbed Python environment with pytest' >&2
exit 125
"""
ARCHIVE_BOOTSTRAP = r"""
set -eu
test -d /testbed
test ! -L /testbed
test -d /testbed/.git
test ! -L /testbed/.git
HOME="$(mktemp -d /tmp/aah-git-XXXXXX)"
GIT_CONFIG_GLOBAL="$HOME/.gitconfig"
printf '[safe]\n\tdirectory = /testbed\n' > "$GIT_CONFIG_GLOBAL"
export HOME GIT_CONFIG_GLOBAL
exec /usr/bin/git -C /testbed archive --format=tar "$1"
"""


def docker(*args, input_data=None, timeout=15):
    return subprocess.run(
        [*DOCKER, *args], input=input_data if input_data is not None else b"",
        capture_output=True, timeout=timeout,
    )


def checked(result):
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip()[:1200])
    return result.stdout


def run_container(image, entrypoint, args, *, options=(), input_data=None):
    name = f"aah-swelive-{uuid4().hex}"
    label = f"aah.followup={name}"
    find = ("container", "ls", "-aq", "--no-trunc", "--filter", f"label={label}",
            "--filter", f"name=^/{name}$")
    cid = None
    try:
        try:
            created = checked(docker(
                "container", "create", "-i", "--name", name, "--label", label, *RESTRICTIONS,
                *options, "--entrypoint", entrypoint, image, *args, timeout=120,
            )).decode("ascii").strip()
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"Timed out during Docker creation for {name}; late creation cannot be ruled out") from error
        if not re.fullmatch(r"[0-9a-f]{64}", created):
            raise RuntimeError(f"Unexpected container identifier for {name}")
        cid = created
        return docker(
            "container", "start", "--attach", "--interactive", cid,
            input_data=input_data, timeout=120,
        )
    finally:
        if cid is not None:
            checked(docker("container", "rm", "-f", cid))
        else:
            for owned_id in checked(docker(*find)).decode("ascii").splitlines():
                if not re.fullmatch(r"[0-9a-f]{64}", owned_id):
                    raise RuntimeError(f"Unexpected container identifier for {name}")
                checked(docker("container", "rm", "-f", owned_id))
        if checked(docker(*find)).strip():
            raise RuntimeError(f"Could not verify cleanup for {name}")


def verify_archive(data, public_blobs):
    remaining = dict(public_blobs)
    seen = set()
    regular_files = set()
    links = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        for item in archive:
            path = PurePosixPath(item.name)
            if (path.is_absolute() or ".." in path.parts or ".git" in path.parts
                    or "\\" in item.name or path in seen or not (item.isfile() or item.isdir() or item.issym())):
                raise ValueError(f"Unexpected entry in the baseline archive: {item.name!r}")
            seen.add(path)
            if item.isfile():
                regular_files.add(path)
            if item.issym():
                if (not re.fullmatch(r"[a-zA-Z0-9_.-]+", item.linkname)
                        or item.linkname in {".", "..", ".git"}):
                    raise ValueError(f"Expected a sibling file for archive symlink: {path}")
                links[path] = path.parent / item.linkname
            expected = remaining.pop(path.as_posix(), None)
            if expected is not None:
                if not item.isfile():
                    raise ValueError(f"Expected a regular public file: {path}")
                with archive.extractfile(item) as file:
                    content = file.read()
                digest = sha1(f"blob {len(content)}\0".encode("ascii") + content).hexdigest()
                if digest != expected:
                    raise ValueError(f"Git blob mismatch: {path}")
    if links:
        for path, target in links.items():
            if target not in regular_files:
                raise ValueError(f"Archive symlink target is not a regular file: {path}")
        for path in seen:
            if any(parent in links for parent in path.parents):
                raise ValueError(f"Archive entry is nested under a symlink: {path}")
    if remaining:
        raise ValueError(f"Missing public files: {', '.join(sorted(remaining))}")


def registered_inputs(candidate):
    instance = candidate["upstream_id"]
    if not re.fullmatch(r"[a-z0-9.-]+__[a-z0-9.-]+-[0-9]+", instance):
        raise ValueError("Invalid SWE-bench-Live instance ID")
    image_ref = "starryzhang/sweb.eval.x86_64." + instance.replace("__", "_1776_")
    if candidate["image_ref"] != image_ref:
        raise ValueError("Unexpected image for the registered instance")
    if not re.fullmatch(r"[a-f0-9]{40}", candidate["base_commit"]):
        raise ValueError("Invalid baseline commit")

    public_blobs = {}
    for entry in candidate["public_files_verified"]:
        path, digest = entry["path"], entry["git_blob_sha"]
        if (not re.fullmatch(r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*", path)
                or any(part in {".", "..", ".git"} for part in path.split("/"))
                or path.startswith("-") or path in public_blobs
                or not re.fullmatch(r"[a-f0-9]{40}", digest)):
            raise ValueError(f"Invalid registered public file: {path!r}")
        public_blobs[path] = digest
    argv = candidate["public_check_argv"]
    if not argv or tuple(argv[:len(TEST_COMMAND)]) != TEST_COMMAND:
        raise ValueError("Expected a registered pytest command")
    selectors = argv[len(TEST_COMMAND):]
    if not selectors or len(set(selectors)) != len(selectors):
        raise ValueError("Public check must use registered baseline test files")
    for selector in selectors:
        path, separator, node = selector.partition("::")
        if (path not in public_blobs or not path.endswith(".py")
                or not {"test", "tests"}.intersection(path.split("/")[:-1])
                or (separator and not re.fullmatch(r"(?:[A-Za-z_]\w*::)?test_\w+", node))):
            raise ValueError("Public check must use registered baseline test files and pytest test IDs")
    return image_ref, public_blobs, argv


def parse_test_summary(stdout, selectors):
    heading = re.search(r"(?m)^=+ short test summary info =+\s*$", stdout)
    outcomes = {"FAILED": [], "PASSED": []}
    if heading is None:
        return outcomes
    for status, path, node in re.findall(
            r"(?m)^(FAILED|PASSED|ERROR) ([^\s:]+)::([^\[\s]+(?:\[[^\r\n]*?\])?)(?: - [^\r\n]*)?\r?$",
            stdout[heading.end():]):
        if path in selectors or f"{path}::{node.split('[', 1)[0]}" in selectors:
            outcomes["FAILED" if status == "ERROR" else status].append(f"{path}::{node}")
    outcomes["FAILED"] = list(dict.fromkeys(outcomes["FAILED"]))
    failed = set(outcomes["FAILED"])
    outcomes["PASSED"] = [test_id for test_id in dict.fromkeys(outcomes["PASSED"]) if test_id not in failed]
    return outcomes


def verified_failure_frames(records, failures, baseline_archive):
    if not isinstance(records, list):
        raise ValueError("Expected a list of pytest failure observations")
    contents = {}
    observations = {test_id: [] for test_id in failures}
    with tarfile.open(fileobj=io.BytesIO(baseline_archive), mode="r:") as archive:
        for record in records:
            test_id = record["test_id"]
            if test_id not in observations or record["phase"] not in {"setup", "call", "teardown"}:
                continue
            verified = []
            for frame in record["frames"]:
                path, line = frame["path"], frame["line"]
                if not isinstance(path, str) or type(line) is not int or line < 1:
                    continue
                if path not in contents:
                    try:
                        member = archive.getmember(path)
                    except KeyError:
                        contents[path] = None
                    else:
                        contents[path] = None
                        if member.isfile():
                            with archive.extractfile(member) as stream:
                                data = stream.read()
                            contents[path] = (sha256(data).hexdigest(), len(data.splitlines()))
                info = contents[path]
                if info and frame["sha256"] == info[0] and line <= info[1]:
                    verified.append({"path": path, "line": line, "sha256": info[0]})
            observations[test_id].append({"phase": record["phase"], "error_type": record["error_type"],
                                          "frames": verified or None})
    return {test_id: entries or None for test_id, entries in observations.items()}


def run_public_check(image, baseline_archive, argv, report, *, execution_archive=None, options=()):
    marker = f"AAH_PYTEST_FRAMES_{uuid4().hex}:"
    observer = OBSERVER.read_bytes()
    report["observer_sha256"] = sha256(observer).hexdigest()
    pytest_argv = [*argv, "-rA"]
    report["pytest_argv"] = pytest_argv
    result = run_container(
        image, "/bin/bash", ("--noprofile", "--norc", "-c", CHECK_BOOTSTRAP, "aah",
                             "-c", observer.decode("utf-8"), marker, *pytest_argv[3:]),
        options=("--tmpfs=/testbed:rw,nosuid,nodev,size=256m,mode=1777", "--workdir=/testbed",
                 "--env=PYTHONPATH=/testbed", "--env=PYTHONDONTWRITEBYTECODE=1", *options),
        input_data=baseline_archive if execution_archive is None else execution_archive,
    )
    stdout = result.stdout.decode("utf-8", errors="replace")
    stderr = result.stderr.decode("utf-8", errors="replace")
    outcomes = parse_test_summary(stdout, set(argv[len(TEST_COMMAND):]))
    passes, failures = outcomes["PASSED"], outcomes["FAILED"]
    observed = (result.returncode == 0 and bool(passes) and not failures) or (result.returncode == 1 and bool(failures))
    payloads = [line.removeprefix(marker) for line in stderr.splitlines() if line.startswith(marker)]
    report.update(status="PUBLIC_TESTS_OBSERVED" if observed else "PUBLIC_TESTS_UNVERIFIED",
                  container_returncode=result.returncode,
                  pytest_returncode=result.returncode if 0 <= result.returncode <= 5 else None,
                  passed_test_ids=passes, failed_test_ids=failures, failure_observations=None,
                  stdout=stdout, stderr=stderr)
    if len(payloads) == 1:
        try:
            report["failure_observations"] = verified_failure_frames(json.loads(payloads[0]), failures, baseline_archive)
        except (ValueError, TypeError, KeyError):
            report["failure_observation_error"] = "Invalid pytest failure observations"


def preflight(candidate, report, *, pull_image):
    image_ref, public_blobs, argv = registered_inputs(candidate)
    version_format = "{{.Server.Version}} {{.Server.Os}}/{{.Server.Arch}}"
    report["docker_server"] = checked(docker("version", "--format", version_format)).decode().strip()
    digest_pattern = r"(?:docker\.io/)?" + re.escape(image_ref) + r"@sha256:[a-f0-9]{64}"
    pinned_image = candidate["image_digest"]
    if pinned_image is not None and not re.fullmatch(digest_pattern, pinned_image):
        raise ValueError("Invalid pinned image digest")
    image_source = pinned_image or image_ref
    if pull_image:
        checked(docker("pull", "--platform=linux/amd64", image_source, timeout=600))
    if pinned_image is None:
        raw_digests = checked(docker("image", "inspect", "--format", "{{json .RepoDigests}}", image_source))
        digests = sorted(d for d in (json.loads(raw_digests) or []) if re.fullmatch(digest_pattern, d))
        if len({digest.partition("@")[2] for digest in digests}) != 1:
            raise ValueError("Could not identify a single immutable repository digest for the image")
        pinned_image = digests[0]
    image = pinned_image
    inspect_format = '{{json .Os}} {{json .Architecture}} {{json .Config.Volumes}}'
    image_config = checked(docker("image", "inspect", "--format", inspect_format, image)).decode().split(maxsplit=2)
    if len(image_config) != 3 or image_config[:2] != ['"linux"', '"amd64"'] or json.loads(image_config[2]):
        raise ValueError("Expected a Linux amd64 image without declared volumes")
    report["image_digest"] = image

    base = candidate["base_commit"]
    archive = checked(run_container(image, "/bin/bash", (
        "--noprofile", "--norc", "-c", ARCHIVE_BOOTSTRAP, "aah", base,
    )))
    verify_archive(archive, public_blobs)
    report["baseline_public_blobs_verified"] = True
    report["baseline_archive_sha256"] = sha256(archive).hexdigest()

    if candidate["candidate_id"] == "SWELIVE-P02":
        from benchmarks.swe_live_matplotlib import prepare

        execution, options = prepare(image, base, archive, report, run_container=run_container, checked=checked)
        run_public_check(image, archive, argv, report, execution_archive=execution, options=options)
    else:
        run_public_check(image, archive, argv, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", default="SWELIVE-P01", help="Candidate ID from the public preflight registry")
    parser.add_argument("--pull-image", action="store_true", help="Fetch the published public image before running")
    args = parser.parse_args()
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    candidate = next((c for c in registry["candidates"] if c["candidate_id"] == args.candidate), None)
    if candidate is None:
        parser.error(f"unknown candidate: {args.candidate}")
    now = datetime.now(timezone.utc)
    start = monotonic()
    output = ROOT / "results/swe-live-public-preflight" / f"{now:%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}.json"
    report = {"schema_version": "1.0", "created_at": now.isoformat(), "status": "BLOCKED",
              "model_calls": 0, "candidate_id": candidate["candidate_id"],
              "dataset_revision": registry["source"]["revision"],
              "runner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
              "base_commit": candidate["base_commit"], "public_check_argv": candidate["public_check_argv"]}
    try:
        preflight(candidate, report, pull_image=args.pull_image)
    except subprocess.TimeoutExpired as exc:
        docker_args = exc.cmd[len(DOCKER):]
        stage = " ".join(docker_args[:2]) if docker_args[0] == "container" else docker_args[0]
        report.update(error=f"Docker command timed out after {exc.timeout:g} seconds",
                      timed_out_stage=stage,
                      partial_command_stdout=(exc.stdout or b"").decode("utf-8", errors="replace"),
                      partial_command_stderr=(exc.stderr or b"").decode("utf-8", errors="replace"))
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, tarfile.TarError) as exc:
        report["error"] = str(exc)
    report["elapsed_ms"] = round((monotonic() - start) * 1000)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(report["status"], output.relative_to(ROOT))
    return 0 if report["status"] == "PUBLIC_TESTS_OBSERVED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
