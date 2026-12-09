"""Loopback WebSocket relay to a ``codex exec-server --listen stdio`` process (DL-044 B1).

The host Codex client reaches its executor through ``CODEX_EXEC_SERVER_URL`` and accepts plain
``ws://`` only for a loopback destination. The task container has no network, so its exec-server
speaks JSON-RPC over stdio. This relay binds ``127.0.0.1`` only, and for each WebSocket connection
starts the given stdio command (e.g. ``docker exec -i <container> /opt/codex/codex exec-server
--listen stdio``) and copies messages: one WebSocket text frame <-> one stdout/stdin line.

Standard library only (RFC 6455 server side: handshake, masked client frames, fragmentation,
ping/pong, close). Browser-originated connections (``Origin`` header) are refused.
"""

import asyncio
import base64
import hashlib
import struct

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MESSAGE = 64 * 1024 * 1024
LOOPBACK = "127.0.0.1"


class RelayError(Exception):
    pass


def accept_key(key: str) -> str:
    return base64.b64encode(hashlib.sha1((key + GUID).encode("ascii")).digest()).decode("ascii")


def frame(opcode: int, payload: bytes) -> bytes:
    """Server-to-client frame: FIN set, never masked."""
    size = len(payload)
    if size < 126:
        head = struct.pack("!BB", 0x80 | opcode, size)
    elif size < 1 << 16:
        head = struct.pack("!BBH", 0x80 | opcode, 126, size)
    else:
        head = struct.pack("!BBQ", 0x80 | opcode, 127, size)
    return head + payload


async def read_frame(reader):
    first, second = await reader.readexactly(2)
    fin, opcode, masked, size = first & 0x80, first & 0x0F, second & 0x80, second & 0x7F
    if not masked:
        raise RelayError("client frames must be masked")
    if size == 126:
        size, = struct.unpack("!H", await reader.readexactly(2))
    elif size == 127:
        size, = struct.unpack("!Q", await reader.readexactly(8))
    if size > MAX_MESSAGE:
        raise RelayError("frame too large")
    mask = await reader.readexactly(4)
    data = bytearray(await reader.readexactly(size))
    for i in range(size):
        data[i] ^= mask[i % 4]
    return bool(fin), opcode, bytes(data)


async def handshake(reader, writer):
    request = await reader.readuntil(b"\r\n\r\n")
    lines = request.decode("latin-1").split("\r\n")
    headers = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:] if line)}
    if not lines[0].startswith("GET ") or headers.get("upgrade", "").lower() != "websocket" \
            or "sec-websocket-key" not in headers:
        writer.write(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
        raise RelayError("not a WebSocket upgrade")
    if "origin" in headers:
        writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
        raise RelayError("browser origin refused")
    writer.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Accept: {accept_key(headers['sec-websocket-key'])}\r\n\r\n").encode("ascii"))
    await writer.drain()


class ExecRelay:
    """``async with ExecRelay(argv) as relay: relay.url`` -> ``ws://127.0.0.1:<port>``."""

    def __init__(self, argv, *, port=0, log=None):
        if not argv:
            raise ValueError("relay needs a stdio command")
        self.argv = tuple(argv)
        self.port = port
        self.log = log if log is not None else []
        self.server = None
        self.processes = set()
        self.handlers = set()

    @property
    def url(self):
        return f"ws://{LOOPBACK}:{self.server.sockets[0].getsockname()[1]}"

    async def __aenter__(self):
        self.server = await asyncio.start_server(self._client, LOOPBACK, self.port)
        return self

    async def __aexit__(self, *exc):
        # Since Python 3.12 ``wait_closed`` waits for open connection handlers; stop them first.
        self.server.close()
        for task in list(self.handlers):
            task.cancel()
        await asyncio.gather(*self.handlers, return_exceptions=True)
        for process in list(self.processes):
            await self._stop(process)
        await self.server.wait_closed()

    async def _stop(self, process):
        if process.returncode is None:
            process.kill()
        await process.wait()
        self.processes.discard(process)

    async def _client(self, reader, writer):
        process = None
        self.handlers.add(asyncio.current_task())
        try:
            if writer.get_extra_info("peername")[0] != LOOPBACK:
                raise RelayError("non-loopback peer")
            await handshake(reader, writer)
            process = await asyncio.create_subprocess_exec(
                *self.argv, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, limit=MAX_MESSAGE)
            self.processes.add(process)
            self.log.append(("connected", self.argv))
            upstream = asyncio.create_task(self._to_process(reader, writer, process))
            downstream = asyncio.create_task(self._to_client(writer, process))
            done, pending = await asyncio.wait({upstream, downstream}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in done:
                if task.exception() and not isinstance(task.exception(), (asyncio.IncompleteReadError,
                                                                          ConnectionError)):
                    self.log.append(("error", repr(task.exception())))
        except (RelayError, asyncio.IncompleteReadError, ConnectionError) as exc:
            self.log.append(("refused" if isinstance(exc, RelayError) else "closed", str(exc)))
        finally:
            self.handlers.discard(asyncio.current_task())
            if process is not None:
                await self._stop(process)
            try:
                writer.write(frame(0x8, b""))
                writer.close()
            except (ConnectionError, RuntimeError):
                pass

    async def _to_process(self, reader, writer, process):
        parts, kind = [], None
        while True:
            fin, opcode, data = await read_frame(reader)
            if opcode == 0x8:
                return
            if opcode == 0x9:
                writer.write(frame(0xA, data))
                await writer.drain()
                continue
            if opcode == 0xA:
                continue
            if opcode in (0x1, 0x2):
                parts, kind = [data], opcode
            elif opcode == 0x0 and kind is not None:
                parts.append(data)
            else:
                raise RelayError(f"unexpected opcode {opcode}")
            if fin:
                message = b"".join(parts)
                if b"\n" in message:
                    raise RelayError("message contains a newline")
                process.stdin.write(message + b"\n")
                await process.stdin.drain()
                parts, kind = [], None

    async def _to_client(self, writer, process):
        while True:
            line = await process.stdout.readline()
            if not line:
                return
            writer.write(frame(0x1, line.rstrip(b"\r\n")))
            await writer.drain()


def main(argv=None):
    """``python -m aah.runtime.exec_relay --port 0 -- docker exec -i <container> ...``: prints the URL."""
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command

    async def serve():
        async with ExecRelay(command, port=args.port) as relay:
            print(relay.url, flush=True)
            await asyncio.Event().wait()

    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
