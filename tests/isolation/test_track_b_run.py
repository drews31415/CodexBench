"""DL-044 B1: track B run lifecycle (credentials, turn, timeout, quiescence, patch, cleanup).

The pure checks always run. The Docker checks use a fake model on a stand-in outside network
(no real model call, no internet) and need ``AAH_TRACK_B_DOCKER=1``, ``AAH_CODEX_LINUX_BIN`` and
``AAH_TRACK_B_TASK_IMAGE`` (a SWE-bench-Live image whose /testbed is a clean git checkout).
"""

import json
import os
from pathlib import Path
import subprocess
import uuid

import pytest

from aah.runtime.container_exec import ContainerPlan
from aah.runtime.container_run import ContainerRun, ContainerRunError, redact, secret_values

FIXTURE = Path(__file__).parents[1] / "fixtures" / "runtime"
SECRET = "synthetic-secret-token-ABC123"


def test_secret_values_reads_json_strings_and_redact_flags_hits(tmp_path):
    auth = tmp_path / "auth.json"
    auth.write_text(json.dumps({"tokens": {"access_token": SECRET, "id": "short"}, "list": ["another-long-value-1"]}))
    secrets = secret_values([auth])
    assert secrets == {SECRET, "another-long-value-1"}
    data, hit = redact(f"x {SECRET} y".encode(), secrets)
    assert hit and data == b"x [REDACTED] y"
    assert redact(b"clean", secrets) == (b"clean", False)


def test_codex_home_is_the_only_writable_client_mount_and_carries_no_secret_in_argv():
    plan = ContainerPlan("t1", "img@sha256:" + "0" * 64, "python:3.12-slim", Path("/bin/codex"))
    argv = plan.client_argv(("true",), env=("CODEX_HOME=/codex-home",), writable=((Path("/h"), "/codex-home"),))
    mounts = [argv[i + 1] for i, a in enumerate(argv) if a == "-v"]
    writable = [m for m in mounts if not m.endswith(":ro") and not m.startswith(plan.volume)]
    assert writable == [f"{Path('/h')}:/codex-home"]
    assert "/codex-home" not in " ".join(plan.executor_argv())


def test_dispatch_before_start_is_refused():
    plan = ContainerPlan("t2", "img@sha256:" + "0" * 64, "python:3.12-slim", Path("/bin/codex"))
    with pytest.raises(ContainerRunError):
        ContainerRun(plan).dispatch(("exec",), b"hi", 5)


DOCKER = pytest.mark.skipif(
    os.environ.get("AAH_TRACK_B_DOCKER") != "1" or not os.environ.get("AAH_CODEX_LINUX_BIN")
    or "@sha256:" not in os.environ.get("AAH_TRACK_B_TASK_IMAGE", ""),
    reason="set AAH_TRACK_B_DOCKER=1, AAH_CODEX_LINUX_BIN and a pinned AAH_TRACK_B_TASK_IMAGE")


def docker(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=True, timeout=300)


class Outside:
    """A stand-in outside network with one fake model API container."""

    def __init__(self, run, image, **env):
        self.network, self.api = f"aah-{run}-ext", f"aah-{run}-api"
        self.image, self.env = image, env

    def __enter__(self):
        docker("network", "create", self.network)
        flags = [a for k, v in self.env.items() for a in ("-e", f"{k}={v}")]
        docker("run", "-d", "--rm", "--name", self.api, "--network", self.network, *flags,
               "-v", f"{FIXTURE}:/aah-fixture:ro", self.image, "python", "/aah-fixture/fake_responses.py", "8080")
        return self

    def __exit__(self, *exc):
        subprocess.run(["docker", "rm", "-f", self.api], capture_output=True)
        subprocess.run(["docker", "network", "rm", self.network], capture_output=True)

    def codex_args(self):
        provider = (f'model_providers.fake={{name="fake",base_url="http://{self.api}:8080/v1",'
                    'wire_api="responses",requires_openai_auth=false}')
        return ("exec", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check", "--ephemeral", "--json",
                "-s", "danger-full-access", "-c", 'model_provider="fake"', "-c", 'model="fake-model"',
                "-c", provider, "-c", 'approval_policy="never"', "-")


def plan_for(run, outside):
    client = os.environ.get("AAH_TRACK_B_CLIENT_IMAGE", "python:3.12-slim")
    return ContainerPlan(run, os.environ["AAH_TRACK_B_TASK_IMAGE"], client, Path(os.environ["AAH_CODEX_LINUX_BIN"]),
                         egress_allow=(f"{outside.api}:8080",), egress_network=outside.network)


def leftovers(run):
    found = []
    for kind in ("ps -a", "network ls", "volume ls"):
        found += subprocess.run(["docker", *kind.split(), "-q", "--filter", f"name=aah-{run}"],
                                capture_output=True, text=True).stdout.split()
    return found


@DOCKER
def test_turn_patch_credentials_and_cleanup(tmp_path):
    run = f"t{uuid.uuid4().hex[:10]}"
    script = ("echo added > /testbed/aah_new.txt; echo '# aah' >> /testbed/CONTRIBUTING.md; "
              "ls /codex-home 2>&1 | head -1; echo env-secret=$(env | grep -c ABC123); "
              f"echo {SECRET}; (sleep 300 >/dev/null 2>&1 &) ; echo done")
    auth = tmp_path / "auth.json"
    auth.write_text(json.dumps({"tokens": {"access_token": SECRET}}))
    with Outside(run, os.environ.get("AAH_TRACK_B_CLIENT_IMAGE", "python:3.12-slim"), FAKE_SCRIPT=script) as outside:
        plan = plan_for(run, outside)
        container = ContainerRun(plan, credentials=(auth,))
        with container:
            home = container._home
            inspect = docker("inspect", plan.executor_name).stdout
            result = container.dispatch(outside.codex_args(), b"run the probe", 120)
            patch = container.patch()
            docker("exec", "-d", plan.executor_name, "sleep", "300")
            planted = container.quiesce()
            confirmed = container.close()
    events = [json.loads(line) for line in result.stdout.decode().splitlines() if line.startswith("{")]
    command = next(e["item"] for e in events
                   if e.get("type") == "item.completed" and e["item"].get("type") == "command_execution")
    output = command["aggregated_output"]
    assert result.status == "EXITED" and result.exit_code == 0 and result.remaining_process_count == 0
    assert "No such file" in output and "env-secret=0" in output and "[REDACTED]" in output and SECRET not in output
    assert container.credential_leak and SECRET.encode() not in result.stdout + result.stderr
    assert SECRET not in inspect and str(home) not in inspect
    assert b"+added" in patch and b"aah_new.txt" in patch and b"+# aah" in patch and b"CONTRIBUTING.md" in patch
    assert confirmed and not home.exists() and leftovers(run) == []
    assert container.dispatches[0]["stray_killed"] == 0  # exec-server reaps backgrounded commands itself
    assert planted and planted[0].split()[1:] == ["sleep", "300"]
    print(json.dumps({"dispatches": container.dispatches, "patch_bytes": len(patch), "base": container.base_commit}))


@DOCKER
def test_timeout_kills_the_client_and_still_cleans_up():
    run = f"t{uuid.uuid4().hex[:10]}"
    with Outside(run, os.environ.get("AAH_TRACK_B_CLIENT_IMAGE", "python:3.12-slim"), FAKE_DELAY="600") as outside:
        container = ContainerRun(plan_for(run, outside), cleanup_seconds=10)
        with container:
            result = container.dispatch(outside.codex_args(), b"run the probe", 8)
            patch = container.patch()
            confirmed = container.close()
    assert result.status == "TIMED_OUT" and result.exit_code is None and result.remaining_process_count == 0
    assert patch == b"" and confirmed and leftovers(run) == []
