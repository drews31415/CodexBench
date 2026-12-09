"""Task-container side: accept on a unix socket; per connection run argv and copy bytes.

    python unix_listen.py <socket path> -- <argv...>
"""
import asyncio
import os
import sys

CHUNK = 65536


async def copy(read, write, finish):
    try:
        while True:
            data = await read(CHUNK)
            if not data:
                break
            await write(data)
    finally:
        finish()


def make_client(argv):
    async def client(reader, writer):
        process = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.PIPE,
                                                       stdout=asyncio.subprocess.PIPE)

        async def to_socket(data):
            writer.write(data)
            await writer.drain()

        async def to_process(data):
            process.stdin.write(data)
            await process.stdin.drain()

        await asyncio.gather(copy(process.stdout.read, to_socket, writer.close),
                             copy(reader.read, to_process, process.stdin.close), return_exceptions=True)
        if process.returncode is None:
            process.kill()
        await process.wait()
    return client


async def serve(path, argv):
    if os.path.exists(path):
        os.unlink(path)
    server = await asyncio.start_unix_server(make_client(argv), path)
    os.chmod(path, 0o600)
    print("listening", path, flush=True)
    async with server:
        await server.serve_forever()


def main(args):
    if len(args) < 3 or args[1] != "--":
        raise SystemExit("usage: unix_listen.py <socket> -- <argv...>")
    asyncio.run(serve(args[0], args[2:]))


if __name__ == "__main__":
    main(sys.argv[1:])
