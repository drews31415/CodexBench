"""DL-044 B1: track B container execution path.

The argv checks always run. The Docker end-to-end check (fake loopback model, no real model call)
runs only with ``AAH_TRACK_B_DOCKER=1`` and ``AAH_CODEX_LINUX_BIN`` (path to the pinned Linux
``codex`` 0.166.0 binary); it needs a running Docker engine and pulls nothing beyond the images
named in ``AAH_TRACK_B_TASK_IMAGE`` / ``AAH_TRACK_B_CLIENT_IMAGE`` if absent.
"""

import json
import os
from pathlib import Path
import subprocess
import uuid

import pytest

from aah.runtime.container_exec import CODEX, HARDENING, SOCKET, ContainerPlan

FIXTURE = Path(__file__).parents[1] / "fixtures" / "runtime"
DIGEST = "python:3.12-slim@sha256:" + "0" * 64
PROBE = ("pwd; id -u; grep CapEff /proc/self/status; "
         "echo w > /testbed/aah_probe.txt && echo testbed-write-ok; "
         "(echo x > /etc/aah_probe 2>/dev/null && echo etc-write-ok || echo etc-write-denied); "
         "python -c \"import urllib.request as u\ntry:\n u.urlopen('http://1.1.1.1', timeout=3); print('net-ok')\n"
         "except Exception: print('net-blocked')\"; "
         "echo credential-env=$(env | grep -ciE 'openai|api_key|token|auth'); "
         "echo codex-home-files=$(ls -A /root/.codex 2>/dev/null | wc -l)")


def plan(**kw):
    return ContainerPlan("t1", kw.pop("task_image", DIGEST), "python:3.12-slim", Path("/bin/codex"), **kw)


def test_executor_has_no_network_drops_capabilities_and_mounts_codex_read_only():
    argv = plan().executor_argv()
    assert argv[argv.index("--network") + 1] == "none"
    assert all(flag in argv for flag in HARDENING)
    assert any(a.endswith(f":{CODEX}:ro") for a in argv)
    assert argv[-4:] == (CODEX, "exec-server", "--listen", "stdio") and SOCKET in argv
    assert not any("OPENAI" in a or "auth" in a.lower() for a in argv)


def test_client_shares_only_the_socket_volume_and_never_the_host_network():
    p = plan()
    argv = p.client_argv(("python", "probe.py"), env=("A=1",))
    assert all(flag in argv for flag in HARDENING) and f"{p.volume}:/aah-sock" in argv
    assert argv[argv.index("--network") + 1] == "none"
    with pytest.raises(ValueError):
        plan(client_network="host")


@pytest.mark.parametrize("image", ["python:3.12-slim", "img@sha256:abc"])
def test_task_image_must_be_pinned(image):
    with pytest.raises(ValueError):
        plan(task_image=image)


def docker(*args, check=True, timeout=300):
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check, timeout=timeout)


def pinned(image):
    if "@sha256:" in image:
        return image
    docker("pull", image)
    return json.loads(docker("image", "inspect", "--format", "{{json .RepoDigests}}", image).stdout)[0]


@pytest.mark.skipif(os.environ.get("AAH_TRACK_B_DOCKER") != "1" or not os.environ.get("AAH_CODEX_LINUX_BIN"),
                    reason="set AAH_TRACK_B_DOCKER=1 and AAH_CODEX_LINUX_BIN to run the Docker path")
def test_fake_model_command_runs_only_in_the_network_free_task_container():
    client_image = os.environ.get("AAH_TRACK_B_CLIENT_IMAGE", "python:3.12-slim")
    task_image = pinned(os.environ.get("AAH_TRACK_B_TASK_IMAGE", "python:3.12-slim"))
    p = ContainerPlan(f"t{uuid.uuid4().hex[:10]}", task_image, client_image, Path(os.environ["AAH_CODEX_LINUX_BIN"]))
    try:
        docker(*p.volume_argv()[1:])
        docker(*p.executor_argv()[1:])
        result = subprocess.run(
            p.client_argv(("python", "/aah-fixture/container_client_probe.py"), mounts=((FIXTURE, "/aah-fixture"),),
                          env=(f"RELAY_COMMAND={json.dumps(list(p.relay_command()))}", f"FAKE_SCRIPT={PROBE}")),
            capture_output=True, text=True, timeout=300)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        output = report["commands"][0]["aggregated_output"].split("\n")
        executor_file = docker("exec", p.executor_name, "cat", "/testbed/aah_probe.txt", check=False).stdout
    finally:
        for argv in p.cleanup_argv():
            subprocess.run(argv, capture_output=True)
    assert report["exit_code"] == 0 and report["relay"] == ["connected"]
    assert report["commands"][0]["exit_code"] == 0
    assert output[0] == "/testbed" and "testbed-write-ok" in output
    assert "net-blocked" in output and "credential-env=0" in output and "codex-home-files=0" in output
    assert "CapEff:\t0000000000000000" in output
    assert executor_file.strip() == "w" and report["client_workdir"] == []
    assert "apply_patch" not in report["tools"]
    leftover = docker("ps", "-a", "--filter", f"name={p.run_name}", "--format", "{{.Names}}").stdout.strip()
    volumes = docker("volume", "ls", "-q", "--filter", f"name={p.volume}").stdout.strip()
    assert leftover == "" and volumes == ""
    print(json.dumps({"probe_output": output, "tools": report["tools"]}))
