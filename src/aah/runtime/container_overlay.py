"""Track B public base (DL-044 B2): commits on top of the upstream base commit, built the same way on
the host source and in the task container.

Two layers, each one commit:

* environment (optional): the image's own uncommitted changes to tracked files (e.g. a pinned
  dependency in ``setup.py``). The image is installed in that state, so it is fixed as a commit and
  never shows up in an agent's patch. In the container the files are not written; their bytes must
  already match.
* public: the curator's public test files. These must be new paths; nothing is overwritten.

Both sides use git plumbing with fixed identity, dates and messages and ``hash-object --no-filters``,
so every commit ID is a pure function of (base commit, files) and the two sides can be compared.
"""

import hashlib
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
ENVIRONMENT_MESSAGE = "AAH track B task image environment (DL-044 B2)"
SAFE = ("-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "safe.directory=*")
FULL_ID = re.compile(r"[0-9a-f]{40}")


class OverlayError(RuntimeError):
    pass


def checked_files(files, *, allow_empty=False):
    out = {}
    for path, data in sorted(files.items()):
        pure = PurePosixPath(path)
        if (pure.is_absolute() or not pure.parts or ".." in pure.parts or pure.parts[0] == ".git"
                or str(pure) != path or not isinstance(data, bytes)):
            raise OverlayError(f"unsafe overlay path {path!r}")
        out[path] = data
    if not out and not allow_empty:
        raise OverlayError("an overlay needs at least one file")
    return out


def blob_id(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _git(gitdir, *args, data=None, env=None):
    result = subprocess.run(["git", *SAFE, "--git-dir", str(gitdir), *args], input=data, capture_output=True,
                            env={**os.environ, **IDENTITY, **(env or {})}, timeout=120)
    if result.returncode != 0:
        raise OverlayError(f"git {args[0]} failed")
    return result.stdout.decode("utf-8").strip()


def _host_layer(gitdir, parent, files, message, *, replace):
    with tempfile.TemporaryDirectory(prefix="aah-overlay-") as temp:
        env = {"GIT_INDEX_FILE": str(Path(temp) / "index")}
        _git(gitdir, "read-tree", parent, env=env)
        for path, data in files.items():
            entry = _git(gitdir, "ls-tree", parent, "--", path)
            if replace and not entry.startswith("100644 blob "):
                raise OverlayError(f"environment file is not a regular base file: {path}")
            if not replace and entry:
                raise OverlayError(f"overlay path already exists at the base: {path}")
            blob = _git(gitdir, "hash-object", "-w", "--no-filters", "--stdin", data=data, env=env)
            _git(gitdir, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
        tree = _git(gitdir, "write-tree", env=env)
        return _git(gitdir, "commit-tree", tree, "-p", parent, "-m", message, env=env)


def host_overlay(source, base_commit, files, environment=None):
    """Write the commits into ``source/.git`` (objects only, no ref). Returns
    ``(environment commit, public commit)``; without environment files the first is the base."""
    files, environment = checked_files(files), checked_files(environment or {}, allow_empty=True)
    if not FULL_ID.fullmatch(base_commit):
        raise OverlayError("base commit must be a full ID")
    gitdir = Path(source) / ".git"
    parent = base_commit
    if environment:
        parent = _host_layer(gitdir, base_commit, environment, ENVIRONMENT_MESSAGE, replace=True)
    return parent, _host_layer(gitdir, parent, files, MESSAGE, replace=False)


def container_script(base_commit, paths, workdir, environment=()):
    """Shell run in the task container with a tar of the public files on stdin; prints the commit ID.
    ``environment`` is ``((path, blob id), ...)`` of files already present in the working tree."""
    git = shlex.join(("git", *SAFE))
    exports = " ".join(f"export {k}={shlex.quote(v)};" for k, v in IDENTITY.items())
    lines = [f"set -e; cd {shlex.quote(workdir)}; {exports}",
             f'[ "$({git} rev-parse HEAD)" = {base_commit} ]',
             "export GIT_INDEX_FILE=/tmp/aah-overlay.index; rm -f $GIT_INDEX_FILE",
             f"parent={base_commit}"]
    if environment:
        lines.append(f"{git} read-tree $parent")
        for path, blob in environment:
            quoted = shlex.quote(path)
            lines += [f'[ "$({git} ls-tree $parent -- {quoted} | cut -c1-12)" = "100644 blob " ]',
                      f'[ "$({git} hash-object -w --no-filters -- {quoted})" = {blob} ]',
                      f"{git} update-index --add --cacheinfo 100644,{blob},{quoted}"]
        lines.append(f"parent=$({git} commit-tree $({git} write-tree) -p $parent "
                     f"-m {shlex.quote(ENVIRONMENT_MESSAGE)})")
    lines += [*(f"! {git} cat-file -e $parent:{shlex.quote(p)} 2>/dev/null" for p in paths),
              *(f"[ ! -e {shlex.quote(p)} ]" for p in paths),
              "tar -xf - --no-same-owner",
              f"{git} read-tree $parent"]
    for path in paths:
        quoted = shlex.quote(path)
        lines.append(f"blob=$({git} hash-object -w --no-filters -- {quoted}); "
                     f"{git} update-index --add --cacheinfo 100644,$blob,{quoted}")
    lines += [f"commit=$({git} commit-tree $({git} write-tree) -p $parent -m {shlex.quote(MESSAGE)})",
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


def container_overlay(executor_name, base_commit, files, workdir, environment=None):
    files, environment = checked_files(files), checked_files(environment or {}, allow_empty=True)
    script = container_script(base_commit, list(files), workdir,
                              tuple((p, blob_id(d)) for p, d in environment.items()))
    result = subprocess.run(["docker", "exec", "-i", executor_name, "sh", "-c", script],
                            input=container_tar(files), capture_output=True, timeout=120)
    commit = result.stdout.decode("utf-8").strip().splitlines()[-1:] if result.returncode == 0 else []
    if not commit or not FULL_ID.fullmatch(commit[0]):
        raise OverlayError("container overlay failed")
    return commit[0]


def image_environment(image, workdir="/testbed"):
    """The image's uncommitted changes to tracked files, ``{path: bytes}``. Only modifications of
    tracked files are accepted; anything else (untracked, deleted, renamed) is refused."""
    base = ["docker", "run", "--rm", "-i", "--network", "none", "--entrypoint", "sh", image, "-c"]
    git = shlex.join(("git", *SAFE))
    status = subprocess.run([*base, f"cd {shlex.quote(workdir)} && {git} status --porcelain=v1 -z "
                             "--untracked-files=all"], capture_output=True, timeout=300)
    if status.returncode != 0:
        raise OverlayError("could not read the image's git status")
    entries = [e for e in status.stdout.decode("utf-8").split("\0") if e]
    if any(not e.startswith(" M ") for e in entries):
        raise OverlayError("the image has uncommitted changes other than modified tracked files")
    paths = sorted(e[3:] for e in entries)
    if not paths:
        return {}
    checked_files({p: b"" for p in paths})
    archive = subprocess.run([*base, f"cd {shlex.quote(workdir)} && tar -cf - -- "
                              + " ".join(shlex.quote(p) for p in paths)], capture_output=True, timeout=300)
    if archive.returncode != 0:
        raise OverlayError("could not read the image's changed files")
    out = {}
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        for member in tar.getmembers():
            if not member.isreg() or member.name not in paths:
                raise OverlayError(f"unexpected entry in the image's changed files: {member.name!r}")
            out[member.name] = tar.extractfile(member).read()
    if sorted(out) != paths:
        raise OverlayError("the image's changed files are incomplete")
    return out
