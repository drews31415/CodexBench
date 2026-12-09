"""Client-container entry point: start the loopback relay, then run Codex against it.

    python client_launch.py <relay argv as JSON> -- <codex argv...>

stdin is passed to Codex unchanged and Codex's stdout/stderr pass through; the exit code is
Codex's. ``CODEX_EXEC_SERVER_URL`` is the only variable added. Stdlib only (plus the mounted
``exec_relay.py``).
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, "/aah-relay")
from exec_relay import ExecRelay  # noqa: E402


async def main(relay_argv, codex_argv):
    if "-C" in codex_argv:  # Codex checks -C locally; the real directory lives in the task container
        os.makedirs(codex_argv[codex_argv.index("-C") + 1], exist_ok=True)
    async with ExecRelay(relay_argv) as relay:
        env = dict(os.environ, CODEX_EXEC_SERVER_URL=relay.url)
        process = await asyncio.create_subprocess_exec(*codex_argv, env=env, stdin=sys.stdin.fileno(),
                                                       stdout=sys.stdout.fileno(), stderr=sys.stderr.fileno())
        return await process.wait()


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 3 or args[1] != "--":
        raise SystemExit("usage: client_launch.py <relay argv JSON> -- <codex argv...>")
    sys.exit(asyncio.run(main(json.loads(args[0]), args[2:])))
