"""Track B execution path (DL-044 B1): a Linux Codex client container drives ``codex exec-server``
inside a network-free task container.

    client container                         task container (--network none)
    codex exec ──ws://127.0.0.1──> exec_relay ──stdio──> unix_pipe ═╗
                                                                     ║ unix socket (shared volume)
                                       unix_listen ──stdio──> codex exec-server ◄╝

Only argv is built here; callers run it. Both containers drop all capabilities and forbid
privilege escalation. The task container never receives credentials or a network. The Codex
sandbox is off inside the task container (no bubblewrap there); the container is the boundary.
"""

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import re

from aah.runtime.container_bridge import DIRECTORY as BRIDGE

CODEX = "/opt/codex/codex"
BRIDGE_MOUNT = "/aah-bridge"
RELAY_MOUNT = "/aah-relay/exec_relay.py"
SOCKET_DIR = "/aah-sock"
SOCKET = f"{SOCKET_DIR}/exec.sock"
WORKDIR = "/testbed"
HARDENING = ("--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "512")
NAME = re.compile(r"[a-z0-9][a-z0-9_.-]{0,62}")
PINNED = re.compile(r"[^\s@]+@sha256:[0-9a-f]{64}")


@dataclass(frozen=True)
class ContainerPlan:
    run_name: str
    task_image: str
    client_image: str
    codex_binary: Path
    client_network: str = "none"
    workdir: str = WORKDIR

    def __post_init__(self):
        if not NAME.fullmatch(self.run_name):
            raise ValueError("run name must be a lowercase Docker name")
        if not PINNED.fullmatch(self.task_image):
            raise ValueError("task image must be pinned by digest")
        if not PurePosixPath(self.workdir).is_absolute():
            raise ValueError("workdir must be an absolute container path")
        if self.client_network == "host":
            raise ValueError("the client container may not share the host network")

    @property
    def volume(self):
        return f"aah-{self.run_name}-sock"

    @property
    def executor_name(self):
        return f"aah-{self.run_name}-exec"

    @property
    def client_name(self):
        return f"aah-{self.run_name}-client"

    def volume_argv(self):
        return ("docker", "volume", "create", self.volume)

    def executor_argv(self):
        return ("docker", "run", "-d", "--rm", "--name", self.executor_name, "--network", "none", *HARDENING,
                "-e", "CODEX_HOME=/tmp/codex-exec", "-w", self.workdir,
                "-v", f"{self.codex_binary}:{CODEX}:ro", "-v", f"{BRIDGE}:{BRIDGE_MOUNT}:ro",
                "-v", f"{self.volume}:{SOCKET_DIR}", "--entrypoint", "python", self.task_image,
                f"{BRIDGE_MOUNT}/unix_listen.py", SOCKET, "--", CODEX, "exec-server", "--listen", "stdio")

    def client_argv(self, command, *, mounts=(), env=()):
        """``command`` runs in the client container; ``mounts`` are extra ``(host, container)``
        read-only pairs; ``env`` are ``NAME=value`` strings (never credentials in argv)."""
        extra = [arg for host, target in mounts for arg in ("-v", f"{host}:{target}:ro")]
        environment = [arg for item in env for arg in ("-e", item)]
        return ("docker", "run", "--rm", "-i", "--name", self.client_name, "--network", self.client_network,
                *HARDENING, *environment, "-v", f"{self.codex_binary}:{CODEX}:ro",
                "-v", f"{BRIDGE}:{BRIDGE_MOUNT}:ro",
                "-v", f"{Path(__file__).with_name('exec_relay.py')}:{RELAY_MOUNT}:ro",
                "-v", f"{self.volume}:{SOCKET_DIR}", *extra, self.client_image, *command)

    def relay_command(self):
        """The stdio command the in-client relay starts per connection."""
        return ("python", f"{BRIDGE_MOUNT}/unix_pipe.py", SOCKET)

    def cleanup_argv(self):
        return (("docker", "rm", "-f", self.client_name, self.executor_name),
                ("docker", "volume", "rm", "-f", self.volume))
