"""Track B execution path (DL-044 B1): a Linux Codex client container drives ``codex exec-server``
inside a network-free task container.

    client container                         task container (--network none)
    codex exec ──ws://127.0.0.1──> exec_relay ──stdio──> unix_pipe ═╗
                                                                     ║ unix socket (shared volume)
                                       unix_listen ──stdio──> codex exec-server ◄╝

With ``egress_allow`` set, the client sits on an ``--internal`` Docker network (no route out) and
reaches the outside only through ``egress_proxy.py``, which allows the listed ``host:port`` pairs
and nothing else. Without it the client has no network at all.

Only argv is built here; callers run it. Both containers drop all capabilities and forbid
privilege escalation. The task container never receives credentials or a network. The Codex
sandbox is off inside the task container (no bubblewrap there); the container is the boundary.
"""

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import re

from aah.runtime.container_bridge import DIRECTORY as BRIDGE

CODEX = "/opt/codex/codex"
# Codex looks for the code-mode host next to its own binary; without it real models cannot run tools.
CODE_MODE_HOST = "/opt/codex/codex-code-mode-host"
# The package's codex-path/rg, which Codex puts on the agent's PATH (track A has it too).
RIPGREP = "/usr/local/bin/rg"
BRIDGE_MOUNT = "/aah-bridge"
RELAY_MOUNT = "/aah-relay/exec_relay.py"
SOCKET_DIR = "/aah-sock"
SOCKET = f"{SOCKET_DIR}/exec.sock"
WORKDIR = "/testbed"
PROXY_PORT = 3128
HARDENING = ("--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "512")
NAME = re.compile(r"[a-z0-9][a-z0-9_.-]{0,62}")
PINNED = re.compile(r"[^\s@]+@sha256:[0-9a-f]{64}")


@dataclass(frozen=True)
class ContainerPlan:
    run_name: str
    task_image: str
    client_image: str
    codex_binary: Path
    egress_allow: tuple = ()
    egress_network: str = "bridge"
    workdir: str = WORKDIR
    code_mode_host: Path | None = None
    ripgrep: Path | None = None

    def __post_init__(self):
        if not NAME.fullmatch(self.run_name):
            raise ValueError("run name must be a lowercase Docker name")
        if not PINNED.fullmatch(self.task_image):
            raise ValueError("task image must be pinned by digest")
        if not PurePosixPath(self.workdir).is_absolute():
            raise ValueError("workdir must be an absolute container path")
        if self.egress_network in ("host", "none") or not NAME.fullmatch(self.egress_network):
            raise ValueError("egress network must be a named Docker network other than host/none")
        for item in self.egress_allow:
            host, sep, port = item.rpartition(":")
            if not sep or not host or not port.isdigit() or "/" in host:
                raise ValueError(f"egress allow entry must be host:port, got {item!r}")

    @property
    def volume(self):
        return f"aah-{self.run_name}-sock"

    @property
    def executor_name(self):
        return f"aah-{self.run_name}-exec"

    @property
    def client_name(self):
        return f"aah-{self.run_name}-client"

    @property
    def internal_network(self):
        return f"aah-{self.run_name}-int"

    @property
    def proxy_name(self):
        return f"aah-{self.run_name}-egress"

    @property
    def proxy_url(self):
        return f"http://{self.proxy_name}:{PROXY_PORT}"

    def egress_argv(self):
        """Setup commands, in order, for the internal network and the proxy (empty if no egress)."""
        if not self.egress_allow:
            return ()
        allow = [arg for item in self.egress_allow for arg in ("--allow", item)]
        return (("docker", "network", "create", "--internal", self.internal_network),
                ("docker", "run", "-d", "--rm", "--name", self.proxy_name, "--network", self.internal_network,
                 *HARDENING, "-v", f"{BRIDGE}:{BRIDGE_MOUNT}:ro", "--entrypoint", "python", self.client_image,
                 f"{BRIDGE_MOUNT}/egress_proxy.py", "--listen", f"0.0.0.0:{PROXY_PORT}", *allow),
                ("docker", "network", "connect", self.egress_network, self.proxy_name))

    def volume_argv(self):
        return ("docker", "volume", "create", self.volume)

    def executor_argv(self):
        return ("docker", "run", "-d", "--rm", "--name", self.executor_name, "--network", "none", *HARDENING,
                "-e", "CODEX_HOME=/tmp/codex-exec", "-w", self.workdir,
                *(("-v", f"{self.ripgrep}:{RIPGREP}:ro") if self.ripgrep else ()),
                "-v", f"{self.codex_binary}:{CODEX}:ro", "-v", f"{BRIDGE}:{BRIDGE_MOUNT}:ro",
                "-v", f"{self.volume}:{SOCKET_DIR}", "--entrypoint", "python", self.task_image,
                f"{BRIDGE_MOUNT}/unix_listen.py", SOCKET, "--", CODEX, "exec-server", "--listen", "stdio")

    def client_argv(self, command, *, mounts=(), env=(), writable=()):
        """``command`` runs in the client container; ``mounts`` are extra ``(host, container)``
        read-only pairs and ``writable`` read-write ones (the per-run Codex home only); ``env``
        are ``NAME=value`` strings (never credentials in argv)."""
        extra = [arg for host, target in mounts for arg in ("-v", f"{host}:{target}:ro")]
        extra += [arg for host, target in writable for arg in ("-v", f"{host}:{target}")]
        if self.egress_allow:
            proxy = (f"HTTP_PROXY={self.proxy_url}", f"HTTPS_PROXY={self.proxy_url}",
                     f"http_proxy={self.proxy_url}", f"https_proxy={self.proxy_url}",
                     "NO_PROXY=127.0.0.1,localhost", "no_proxy=127.0.0.1,localhost")
            env = (*proxy, *env)
        network = self.internal_network if self.egress_allow else "none"
        environment = [arg for item in env for arg in ("-e", item)]
        return ("docker", "run", "--rm", "-i", "--name", self.client_name, "--network", network,
                *HARDENING, *environment, "-v", f"{self.codex_binary}:{CODEX}:ro",
                "-v", f"{BRIDGE}:{BRIDGE_MOUNT}:ro",
                "-v", f"{Path(__file__).with_name('exec_relay.py')}:{RELAY_MOUNT}:ro",
                *(("-v", f"{self.code_mode_host}:{CODE_MODE_HOST}:ro") if self.code_mode_host else ()),
                "-v", f"{self.volume}:{SOCKET_DIR}", *extra, self.client_image, *command)

    def relay_command(self):
        """The stdio command the in-client relay starts per connection."""
        return ("python", f"{BRIDGE_MOUNT}/unix_pipe.py", SOCKET)

    def cleanup_argv(self):
        return (("docker", "rm", "-f", self.client_name, self.executor_name, self.proxy_name),
                ("docker", "network", "rm", self.internal_network),
                ("docker", "volume", "rm", "-f", self.volume))
