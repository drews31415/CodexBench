"""Track B public base (DL-044 B2): add the curator's public test files on top of the upstream base
commit as one deterministic commit, built the same way on the host source and in the task container.

Both sides use git plumbing with fixed identity, dates and message and ``hash-object --no-filters``,
so the commit ID is a pure function of (base commit, files) and the two sides can be compared.
The files must be new paths (the curator rule); existing files are never overwritten.
"""

import io
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import tarfile
import tempfile

IDENTITY = {"GIT_AUTHOR_NAME": "AAH track B", "GIT_AUTHOR_EMAIL": "aah-track-b@invalid",
            "GIT_AUTHOR_DATE": "2026-12-09T00:00:00+0000", "GIT_COMMITTER_NAME": "AAH track B",
            "GIT_COMMITTER_EMAIL": "aah-track-b@invalid", "GIT_COMMITTER_DATE": "2026-12-09T00:00:00+0000"}
MESSAGE = "AAH track B public checks (DL-044 B2)"
SAFE = ("-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "safe.directory=*")


class OverlayError(RuntimeError):
    pass


def checked_files(files):
    out = {}
    for path, data in sorted(files.items()):
        pure = PurePosixPath(path)
        if (pure.is_absolute() or not pure.parts or ".." in pure.parts or pure.parts[0] == ".git"
                or str(pure) != path or not isinstance(data, bytes)):
            raise OverlayError(f"unsafe overlay path {path!r}")
        out[path] = data
    if not out:
        raise OverlayError("an overlay needs at least one file")
    return out


def _git(gitdir, *args, data=None, env=None):
    result = subprocess.run(["git", *SAFE, "--git-dir", str(gitdir), *args], input=data, capture_output=True,
                            env={**os.environ, **IDENTITY, **(env or {})}, timeout=120)
    if result.returncode != 0:
        raise OverlayError(f"git {args[0]} failed")
    return result.stdout.decode("utf-8").strip()


def host_overlay(source, base_commit, files):
    """Write the overlay commit into ``source/.git`` (objects only, no ref); return its ID."""
    files = checked_files(files)
    gitdir = Path(source) / ".git"
    if not re.fullmatch(r"[0-9a-f]{40}", base_commit):
        raise OverlayError("base commit must be a full ID")
    for path in files:
        exists = subprocess.run(["git", *SAFE, "--git-dir", str(gitdir), "cat-file", "-e", f"{base_commit}:{path}"],
                                capture_output=True)
        if exists.returncode == 0:
            raise OverlayError(f"overlay path already exists at the base: {path}")
    with tempfile.TemporaryDirectory(prefix="aah-overlay-") as temp:
        env = {"GIT_INDEX_FILE": str(Path(temp) / "index")}
        _git(gitdir, "read-tree", base_commit, env=env)
        for path, data in files.items():
            blob = _git(gitdir, "hash-object", "-w", "--no-filters", "--stdin", data=data, env=env)
            _git(gitdir, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
        tree = _git(gitdir, "write-tree", env=env)
        return _git(gitdir, "commit-tree", tree, "-p", base_commit, "-m", MESSAGE, env=env)


def container_script(base_commit, paths, workdir):
    """Shell run in the task container with a tar of the files on stdin; prints the commit ID."""
    git = shlex.join(("git", *SAFE))
    exports = " ".join(f"export {k}={shlex.quote(v)};" for k, v in IDENTITY.items())
    lines = [f"set -e; cd {shlex.quote(workdir)}; {exports}",
             f'[ "$({git} rev-parse HEAD)" = {base_commit} ]',
             *(f"! {git} cat-file -e {base_commit}:{shlex.quote(p)} 2>/dev/null" for p in paths),
             *(f"[ ! -e {shlex.quote(p)} ]" for p in paths),
             "tar -xf - --no-same-owner",
             "export GIT_INDEX_FILE=/tmp/aah-overlay.index; rm -f $GIT_INDEX_FILE",
             f"{git} read-tree {base_commit}"]
    for path in paths:
        quoted = shlex.quote(path)
        lines.append(f"blob=$({git} hash-object -w --no-filters -- {quoted}); "
                     f"{git} update-index --add --cacheinfo 100644,$blob,{quoted}")
    lines += [f"tree=$({git} write-tree)",
              f"commit=$({git} commit-tree $tree -p {base_commit} -m {shlex.quote(MESSAGE)})",
              "rm -f $GIT_INDEX_FILE; unset GIT_INDEX_FILE",
              f"{git} update-ref HEAD $commit; {git} read-tree $commit; echo $commit"]
    return "\n".join(lines)


def container_tar(files):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for path, data in checked_files(files).items():
            info = tarfile.TarInfo(path)
            info.size, info.mode = len(data), 0o644
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def container_overlay(executor_name, base_commit, files, workdir):
    files = checked_files(files)
    result = subprocess.run(["docker", "exec", "-i", executor_name, "sh", "-c",
                             container_script(base_commit, list(files), workdir)],
                            input=container_tar(files), capture_output=True, timeout=120)
    commit = result.stdout.decode("utf-8").strip().splitlines()[-1:] if result.returncode == 0 else []
    if not commit or not re.fullmatch(r"[0-9a-f]{40}", commit[0]):
        raise OverlayError("container overlay failed")
    return commit[0]
