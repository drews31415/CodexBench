"""Runs inside the track B client container: fake model + relay + Linux Codex. Prints one JSON line."""

import asyncio
import json
import os
import pathlib
import sys
import tempfile

sys.path[:0] = ["/aah-fixture", "/aah-relay"]
from exec_relay import ExecRelay  # noqa: E402
from fake_responses import start  # noqa: E402

RELAY_COMMAND = json.loads(os.environ["RELAY_COMMAND"])
WORKDIR = os.environ.get("FAKE_WORKDIR", "/testbed")


async def main():
    remote = os.environ.get("MODEL_BASE_URL")
    server, state = (None, None) if remote else start()
    base_url = remote or f"http://127.0.0.1:{server.server_address[1]}/v1"
    home = tempfile.mkdtemp(prefix="codex-home-", dir="/root")
    pathlib.Path(home, "config.toml").write_text(
        'model = "fake-model"\nmodel_provider = "fake"\napproval_policy = "never"\n'
        f'[model_providers.fake]\nname = "fake"\nbase_url = "{base_url}"\n'
        'wire_api = "responses"\nrequires_openai_auth = false\n', encoding="utf-8")
    os.makedirs(WORKDIR, exist_ok=True)
    log = []
    async with ExecRelay(RELAY_COMMAND, log=log) as relay:
        env = dict(os.environ, CODEX_HOME=home, CODEX_EXEC_SERVER_URL=relay.url)
        process = await asyncio.create_subprocess_exec(
            "/opt/codex/codex", "-C", WORKDIR, "exec", "--skip-git-repo-check", "--ephemeral", "--ignore-rules",
            "--json", "-s", os.environ.get("SANDBOX", "danger-full-access"), "run the probe", env=env,
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, _ = await asyncio.wait_for(process.communicate(), 180)
    commands = []
    for line in out.decode("utf-8", "replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        item = event.get("item") or {}
        if event.get("type") == "item.completed" and item.get("type") == "command_execution":
            commands.append({k: item.get(k) for k in ("command", "aggregated_output", "exit_code", "status")})
    first = next((r["body"] for r in state.requests if r["path"].endswith("/responses")), {}) if state else {}
    print(json.dumps({"exit_code": process.returncode, "relay": [entry[0] for entry in log], "commands": commands,
                      "tools": [t.get("name") or t.get("type") for t in first.get("tools") or []],
                      "client_workdir": sorted(os.listdir(WORKDIR))}))
    if server:
        server.shutdown()


asyncio.run(main())
