"""Client-container side: connect to a unix socket and copy stdin/stdout through it.

    python unix_pipe.py <socket path>
"""
import asyncio
import sys

CHUNK = 65536


async def main(path):
    reader, writer = await asyncio.open_unix_connection(path)
    loop = asyncio.get_running_loop()
    stdin = asyncio.StreamReader()
    await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(stdin), sys.stdin)

    async def up():
        while True:
            data = await stdin.read(CHUNK)
            if not data:
                break
            writer.write(data)
            await writer.drain()
        writer.write_eof()

    async def down():
        while True:
            data = await reader.read(CHUNK)
            if not data:
                break
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()

    await asyncio.gather(up(), down(), return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
