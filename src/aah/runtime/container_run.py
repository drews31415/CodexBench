"""Track B run lifecycle (DL-044 B1): start the containers, dispatch Codex turns, quiesce,
extract the ``/testbed`` patch and confirm cleanup.

Credentials: the caller names credential files (for example ``auth.json``). They are copied
into a private per-run host directory mounted only into the client container as
``CODEX_HOME``; they never appear in argv, environment variables or the task container. Every
captured stdout/stderr and the patch are scanned for their secret values, which are redacted
and flagged. The directory is deleted on close.

``dispatch`` returns a ``JobResult`` like the Windows job runner, so callers can share code.
"""

from dataclasses import dataclass, field
import hashlib
import json
import os
import re
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import tempfile
import time

from .container_overlay import container_overlay
from .container_exec import CODEX, WORKDIR, ContainerPlan
from .windows_job import JobResult

CODEX_HOME = "/codex-home"
LAUNCH = "/aah-bridge/client_launch.py"
MIN_SECRET = 12
GIT_SAFE = ("-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "core.excludesFile=/dev/null",
            "-c", "safe.directory=*")
# Lists live processes other than PID 1 and this probe ("pid cmdline" lines). Pids given as
# arguments are SIGKILLed first.
PROCESSES = r"""
import os, signal, sys
for pid in sys.argv[1:]:
    try:
        os.kill(int(pid), signal.SIGKILL)
    except OSError:
        pass
me = os.getpid()
for p in os.listdir("/proc"):
    if not p.isdigit() or int(p) in (1, me):
        continue
    try:
        state = open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()
        cmd = open(f"/proc/{p}/cmdline", "rb").read().replace(b"\0", b" ").decode(errors="replace").strip()
    except OSError:
        continue
    if state[0] != "Z" and int(state[1]) != me:
        print(p, cmd[:200])
"""


def _json_line(line):
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


class ContainerRunError(RuntimeError):
    pass


def secret_values(paths):
    """String values (at least MIN_SECRET chars) found in JSON credential files, else whole lines."""
    found = set()

    def walk(value):
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str) and len(value) >= MIN_SECRET:
            found.add(value)

    for path in paths:
        text = Path(path).read_text(encoding="utf-8")
        try:
            walk(json.loads(text))
        except ValueError:
            found.update(line.strip() for line in text.splitlines() if len(line.strip()) >= MIN_SECRET)
    return frozenset(found)


def redact(data, secrets):
    hit = False
    for secret in sorted(secrets, key=len, reverse=True):
        raw = secret.encode("utf-8")
        if raw in data:
            hit = True
            data = data.replace(raw, b"[REDACTED]")
    return data, hit


@dataclass
class ContainerRun:
    plan: ContainerPlan
    credentials: tuple = ()
    cleanup_seconds: float = 15.0
    output_limit: int = 4 * 1024 * 1024
    base_commit: str | None = None
    # (upstream base commit, {path: bytes}[, environment {path: bytes}]): the image's own uncommitted
    # changes and the public test files, committed on top before the run (B2, container_overlay).
    overlay: tuple | None = None
    credential_leak: bool = False
    dispatches: list = field(default_factory=list)
    egress_log: list = field(default_factory=list)
    # True when Codex rewrote a copied credential file (e.g. a token refresh); the copy is discarded,
    # so the host login may need renewing. Only hashes are compared, never contents.
    credentials_refreshed: bool = False
    _credential_hashes: dict = field(default_factory=dict)
    _home: Path | None = None
    _secrets: frozenset = frozenset()
    _started: bool = False

    # -- lifecycle -------------------------------------------------------------------------
    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def start(self):
        if self._started:
            raise ContainerRunError("run already started")
        self._started = True
        try:
            self._home = Path(tempfile.mkdtemp(prefix=f"aah-{self.plan.run_name}-home-"))
            for source in self.credentials:
                source = Path(source)
                if not source.is_file() or source.is_symlink():
                    raise ContainerRunError("credential paths must be regular files")
                target = self._home / source.name
                shutil.copyfile(source, target)
                os.chmod(target, stat.S_IRUSR | stat.S_IWUSR)
                self._credential_hashes[source.name] = hashlib.sha256(target.read_bytes()).hexdigest()
            self._secrets = secret_values(self._home / Path(p).name for p in self.credentials)
            self._docker(*self.plan.volume_argv()[1:])
            for argv in self.plan.egress_argv():
                self._docker(*argv[1:])
            self._docker(*self.plan.executor_argv()[1:])
            self._wait_listening()
            if self.overlay is not None:
                upstream, files, *environment = self.overlay
                container_overlay(self.plan.executor_name, upstream, files, self.plan.workdir,
                                  environment[0] if environment else None)
            head = self._exec("git", *GIT_SAFE, "-C", self.plan.workdir, "rev-parse", "HEAD").strip()
            dirty = self._exec("git", *GIT_SAFE, "-C", self.plan.workdir, "status", "--porcelain")
            if not re.fullmatch(r"[0-9a-f]{40}", head) or dirty.strip():
                raise ContainerRunError("task container /testbed is not a clean git checkout")
            self.base_commit = head
        except Exception:
            self.close()
            raise
        return self

    def dispatch(self, codex_args, message, seconds):
        """Run one Codex turn (``codex_args`` follow the binary, e.g. ``("exec", "--json", ..., "-")``)."""
        if not self._started or self.base_commit is None:
            raise ContainerRunError("run not started")
        if seconds <= 0 or any(not isinstance(a, str) or "\0" in a for a in codex_args):
            raise ContainerRunError("invalid dispatch")
        command = ("python", LAUNCH, json.dumps(list(self.plan.relay_command())), "--",
                   CODEX, "-C", self.plan.workdir, *codex_args)
        argv = self.plan.client_argv(command, env=(f"CODEX_HOME={CODEX_HOME}",),
                                     writable=((self._home, CODEX_HOME),))
        process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        status = "EXITED"
        try:
            out, err = process.communicate(message, timeout=seconds)
        except subprocess.TimeoutExpired:
            status = "TIMED_OUT"
            subprocess.run(["docker", "kill", self.plan.client_name], capture_output=True)
            try:
                out, err = process.communicate(timeout=self.cleanup_seconds)
            except subprocess.TimeoutExpired:
                process.kill()
                out, err = process.communicate()
        client_left = self._exists(self.plan.client_name)
        stray = self.quiesce()
        out, leak_out = redact(out[: self.output_limit], self._secrets)
        err, leak_err = redact(err[: self.output_limit], self._secrets)
        self.credential_leak |= leak_out or leak_err
        result = JobResult(status, None if status == "TIMED_OUT" else process.returncode, out, err,
                           total_processes=1 + len(stray), remaining_process_count=int(client_left))
        self.dispatches.append({"status": status, "exit_code": result.exit_code, "stray_killed": len(stray),
                                "credential_leak": leak_out or leak_err})
        return result

    def quiesce(self):
        """Kill task-container processes left after a turn; returns their descriptions."""
        def listed(*kill):
            return [line for line in self._exec("python", "-c", PROCESSES, *kill, check=False).splitlines() if line.strip()]

        settle = time.monotonic() + 3  # the per-connection exec-server exits once the client is gone
        while (stray := listed()) and time.monotonic() < settle:
            time.sleep(0.2)
        if stray:
            listed(*(line.split()[0] for line in stray))
            deadline = time.monotonic() + self.cleanup_seconds
            while listed() and time.monotonic() < deadline:
                time.sleep(0.2)
            if listed():
                raise ContainerRunError("task container did not quiesce")
        return stray

    def patch(self):
        """Binary diff of /testbed against the base commit, untracked files included, built in a
        throwaway index so the task repository's own index is not touched."""
        if self.base_commit is None:
            raise ContainerRunError("run not started")
        index = "/tmp/aah-patch.index"
        git = shlex.join(("git", *GIT_SAFE))
        script = (f"set -e; cd {shlex.quote(self.plan.workdir)}; export GIT_INDEX_FILE={index}; rm -f {index}; "
                  f"{git} read-tree {self.base_commit}; {git} add -A; "
                  f"{git} diff --cached --binary {self.base_commit}; rm -f {index}")
        result = subprocess.run(["docker", "exec", self.plan.executor_name, "sh", "-c", script],
                                capture_output=True, timeout=120)
        if result.returncode != 0:
            raise ContainerRunError("patch extraction failed")
        data, leak = redact(result.stdout, self._secrets)
        self.credential_leak |= leak
        return data

    def close(self):
        """Remove containers, network, volume and the credential directory; True if confirmed.
        With egress, the proxy's decisions (host, port, verdict per request) are kept in
        ``egress_log`` first."""
        if self.plan.egress_allow and self._exists(self.plan.proxy_name):
            logs = subprocess.run(["docker", "logs", self.plan.proxy_name], capture_output=True, timeout=60)
            self.egress_log = [entry for entry in (_json_line(line) for line in logs.stdout.splitlines())
                               if entry is not None and "verdict" in entry]
        for argv in self.plan.cleanup_argv():
            subprocess.run(argv, capture_output=True, timeout=60)
        if self._home is not None:
            for name, digest in self._credential_hashes.items():
                copy = self._home / name
                if not copy.is_file() or hashlib.sha256(copy.read_bytes()).hexdigest() != digest:
                    self.credentials_refreshed = True
            shutil.rmtree(self._home, ignore_errors=True)
        names = [n for n in (self.plan.client_name, self.plan.executor_name, self.plan.proxy_name) if self._exists(n)]
        nets = subprocess.run(["docker", "network", "ls", "-q", "--filter", f"name={self.plan.internal_network}"],
                              capture_output=True, text=True).stdout.strip()
        vols = subprocess.run(["docker", "volume", "ls", "-q", "--filter", f"name={self.plan.volume}"],
                              capture_output=True, text=True).stdout.strip()
        return not (names or nets or vols or (self._home is not None and self._home.exists()))

    # -- helpers ---------------------------------------------------------------------------
    def _docker(self, *args):
        result = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            raise ContainerRunError(f"docker {args[0]} failed")
        return result.stdout

    def _exec(self, *argv, check=True):
        result = subprocess.run(["docker", "exec", self.plan.executor_name, *argv],
                                capture_output=True, text=True, timeout=60)
        if check and result.returncode != 0:
            raise ContainerRunError(f"task container command failed: {argv[0]}")
        return result.stdout

    def _exists(self, name):
        return bool(subprocess.run(["docker", "ps", "-a", "-q", "--filter", f"name=^{name}$"],
                                   capture_output=True, text=True).stdout.strip())

    def _wait_listening(self):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if "listening" in subprocess.run(["docker", "logs", self.plan.executor_name],
                                             capture_output=True, text=True).stdout:
                return
            time.sleep(0.2)
        raise ContainerRunError("task container listener did not start")
