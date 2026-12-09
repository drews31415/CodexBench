"""Track B slot wiring (DL-044 B1): give the existing experiment code the same
``experiment(manager, handle, dispatch, unchanged)`` contract as the Windows Main runner.

The agent edits ``/testbed`` in the task container. The host keeps a mirror workspace
(``WorkspaceManager``) that starts from the same commit; after every dispatch the container's
changes relative to the base commit are copied into the mirror before the turn result returns.
The orchestrator then snapshots, diffs, checks and records evidence from the mirror exactly as in
track A, so raw events, snapshots, diffs and the frozen patch flow into the Evidence Ledger
unchanged.

The host source is the image's ``/testbed/.git`` only (``read_base`` reads git objects, never a
checkout), exported once per task.
"""

import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import shlex
import subprocess
import tarfile
from uuid import UUID

from aah.workspace.manager import WorkspaceManager
from aah.workspace.snapshot import checked_path, read_base

from .container_run import GIT_SAFE, ContainerRun, ContainerRunError

SANDBOX = ("-c", 'sandbox_mode="danger-full-access"')
# DL-044 (2026-12-09): off in every track B condition. web_search runs on the provider side, past
# the egress proxy, and could reach the task's upstream fix; multi_agent spawns sub-agents.
TOOLS_OFF = ("-c", 'web_search="disabled"', "-c", "features.multi_agent=false")
FLAGS = ("--ignore-user-config", "--ignore-rules", "--skip-git-repo-check", "--json")


def turn_command(config, *, persist=False, session_id=None):
    """Codex argv after the binary; mirrors the track A turn command with the container sandbox."""
    if session_id is not None:
        return ("exec", "resume", *config, *SANDBOX, *TOOLS_OFF, *FLAGS, "--", str(UUID(session_id)), "-")
    return ("exec", *config, *SANDBOX, *TOOLS_OFF, *FLAGS, "--color", "never", *(() if persist else ("--ephemeral",)), "--", "-")


def export_source(image, destination):
    """Copy ``/testbed/.git`` from ``image`` into ``destination/.git``; returns the HEAD commit."""
    destination = checked_path(destination, allow_missing=True)
    if destination.exists():
        raise ContainerRunError("source export destination must not exist")
    name = f"aah-export-{os.urandom(5).hex()}"
    subprocess.run(["docker", "create", "--name", name, "--network", "none", image, "true"],
                   capture_output=True, check=True, timeout=300)
    try:
        destination.mkdir(parents=True)
        subprocess.run(["docker", "cp", f"{name}:/testbed/.git", str(destination / ".git")],
                       capture_output=True, check=True, timeout=600)
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
    head = subprocess.run(["git", "-C", str(destination), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()
    return head


def changed_paths(run):
    """Paths whose content differs from the base commit (added, modified or deleted)."""
    index = "/tmp/aah-sync.index"
    git = shlex.join(("git", *GIT_SAFE))
    script = (f"set -e; cd {shlex.quote(run.plan.workdir)}; export GIT_INDEX_FILE={index}; rm -f {index}; "
              f"{git} read-tree {run.base_commit}; {git} add -A; "
              f"{git} diff --cached --no-renames --name-status -z {run.base_commit}; rm -f {index}")
    result = subprocess.run(["docker", "exec", run.plan.executor_name, "sh", "-c", script], capture_output=True,
                            timeout=120)
    if result.returncode != 0:
        raise ContainerRunError("change listing failed")
    fields = result.stdout.split(b"\0")
    out = {}
    for status, path in zip(fields[0::2], fields[1::2]):
        if status:
            out[path.decode("utf-8")] = status.decode()[0]
    return out


def _safe(path):
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts or not pure.parts or pure.parts[0] == ".git":
        raise ContainerRunError(f"unsafe path from the task container: {path!r}")
    return pure


def sync(run, root, base, previous):
    """Make the host mirror ``root`` equal base + the container's changes. ``previous`` is the
    set of paths synced last time (reverted ones are restored from ``base``). Returns the new set
    and the paths that could not be mirrored (non-regular files)."""
    current = changed_paths(run)
    present = sorted(p for p, s in current.items() if s != "D")
    files = {}
    if present:
        listing = "\0".join(present).encode("utf-8") + b"\0"
        result = subprocess.run(["docker", "exec", "-i", "-w", run.plan.workdir, run.plan.executor_name,
                                 "tar", "-cf", "-", "--null", "--no-recursion", "-T", "-"],
                                input=listing, capture_output=True, timeout=300)
        if result.returncode != 0:
            raise ContainerRunError("tar export failed")
        with tarfile.open(fileobj=io.BytesIO(result.stdout)) as archive:
            for member in archive.getmembers():
                files[member.name] = archive.extractfile(member).read() if member.isreg() else None
    unsupported = sorted(p for p in present if files.get(p) is None)
    for path in sorted(set(previous) | set(current)):
        target = Path(root, *_safe(path).parts)
        if path in current and current[path] != "D" and files.get(path) is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(files[path])
        elif path in base and (path not in current or path in unsupported):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(base[path].data)
        elif target.is_file():
            target.unlink()
    return frozenset(current), unsupported


def run_container_slot(request, *, plan, credentials, work_root, artifact_root, operator, experiment, config,
                       turn_seconds, cleanup_seconds=15.0, overlay=None):
    """Prepare one track B slot and hand ``experiment`` the track A contract."""
    base_commit = request.repository.initial_commit
    manager_quiet = True
    manager = WorkspaceManager(request.repository.source_path, work_root, artifact_root,
                               quiescence_check=lambda _: manager_quiet)
    handle = manager.prepare(request)
    base = read_base(request.repository.source_path, base_commit)
    container = ContainerRun(plan, credentials=tuple(credentials), cleanup_seconds=cleanup_seconds, overlay=overlay)
    synced = frozenset()
    operator.setdefault("launch_attempts", 0)
    operator["track"] = "B"
    operator["dispatches"] = container.dispatches
    try:
        container.start()
        if container.base_commit != base_commit:
            raise ContainerRunError("task container base commit differs from the request")
        operator["container_base_commit"] = container.base_commit

        def dispatch(message, seconds, *, persist, session_id):
            nonlocal manager_quiet, synced
            operator["launch_attempts"] += 1
            manager_quiet = False
            result = container.dispatch(turn_command(config, persist=persist, session_id=session_id), message,
                                        min(seconds, turn_seconds))
            synced, unsupported = sync(container, handle.root, base, synced)
            container.dispatches[-1]["synced_paths"] = len(synced)
            container.dispatches[-1]["unsupported_paths"] = unsupported
            manager_quiet = result.remaining_process_count == 0
            return result

        def unchanged():
            return manager_quiet and not container.credential_leak

        experiment(manager, handle, dispatch, unchanged)
        operator["container_patch_sha256"] = hashlib.sha256(container.patch()).hexdigest()
    finally:
        operator["credential_leak"] = container.credential_leak
        operator["container_cleanup_confirmed"] = container.close()
        operator["credentials_refreshed"] = container.credentials_refreshed
        # Host:port and verdict only; the proxy never sees request paths or bodies (CONNECT).
        operator["egress"] = sorted({(e.get("host"), e.get("port"), e.get("verdict")): None
                                     for e in container.egress_log})
        if manager_quiet:
            operator["workspace_cleaned"] = manager.cleanup(handle).confirmed
        else:
            operator["workspace_cleaned"] = False
            operator["workspace_preserved"] = True
    return handle
