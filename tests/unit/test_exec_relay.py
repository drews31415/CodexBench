"""DL-044 B1: loopback WebSocket <-> stdio relay for ``codex exec-server``."""

import asyncio
import base64
import json
import os
import struct
import sys

import pytest

from aah.runtime.exec_relay import ExecRelay, accept_key

ECHO = [sys.executable, "-c",
        "import sys,json\nfor line in sys.stdin:\n"
        "    m=json.loads(line); print(json.dumps({'id':m.get('id'),'echo':m}), flush=True)"]


def client_frame(opcode, payload, fin=True):
    mask = os.urandom(4)
    size = len(payload)
    head = struct.pack("!B", (0x80 if fin else 0) | opcode)
    head += struct.pack("!B", 0x80 | size) if size < 126 else struct.pack("!BH", 0x80 | 126, size)
    return head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))


async def server_frame(reader):
    first, second = await reader.readexactly(2)
    size = second & 0x7F
    if size == 126:
        size, = struct.unpack("!H", await reader.readexactly(2))
    return first & 0x0F, await reader.readexactly(size)


async def connect(url, origin=None):
    host, port = url[len("ws://"):].split(":")
    reader, writer = await asyncio.open_connection(host, int(port))
    key = base64.b64encode(os.urandom(16)).decode()
    extra = f"Origin: {origin}\r\n" if origin else ""
    writer.write(f"GET / HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                 f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n{extra}\r\n".encode())
    status = await reader.readuntil(b"\r\n\r\n")
    return reader, writer, key, status.decode()


def run(coro):
    return asyncio.run(coro)


def test_accept_key_matches_rfc6455_example():
    assert accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="


def test_round_trip_fragmentation_ping_and_cleanup():
    async def scenario():
        async with ExecRelay(ECHO) as relay:
            assert relay.url.startswith("ws://127.0.0.1:")
            reader, writer, key, status = await connect(relay.url)
            assert status.startswith("HTTP/1.1 101") and accept_key(key) in status
            writer.write(client_frame(0x1, json.dumps({"id": 1, "method": "initialize"}).encode()))
            opcode, body = await server_frame(reader)
            assert opcode == 0x1 and json.loads(body)["echo"]["method"] == "initialize"
            text = json.dumps({"id": 2, "method": "x"}).encode()
            writer.write(client_frame(0x1, text[:5], fin=False) + client_frame(0x0, text[5:]))
            assert json.loads((await server_frame(reader))[1])["id"] == 2
            writer.write(client_frame(0x9, b"hi"))
            assert await server_frame(reader) == (0xA, b"hi")
            assert len(relay.processes) == 1
            writer.write(client_frame(0x8, b""))
            await writer.drain()
            for _ in range(50):
                if not relay.processes:
                    break
                await asyncio.sleep(0.05)
            assert not relay.processes
            writer.close()
    run(scenario())


def test_browser_origin_and_non_upgrade_are_refused_without_starting_the_command():
    async def scenario():
        async with ExecRelay(ECHO) as relay:
            reader, writer, _, status = await connect(relay.url, origin="http://evil.example")
            assert status.startswith("HTTP/1.1 403")
            writer.close()
            reader, writer = await asyncio.open_connection("127.0.0.1", int(relay.url.rsplit(":", 1)[1]))
            writer.write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
            assert (await reader.readuntil(b"\r\n\r\n")).startswith(b"HTTP/1.1 400")
            writer.close()
            assert not relay.processes and ("connected", relay.argv) not in relay.log
    run(scenario())


def test_relay_exit_kills_a_running_command():
    async def scenario():
        async with ExecRelay(ECHO) as relay:
            reader, writer, _, _ = await connect(relay.url)
            writer.write(client_frame(0x1, b'{"id":1}'))
            await server_frame(reader)
            process = next(iter(relay.processes))
        assert process.returncode is not None
    run(scenario())


def test_empty_command_is_rejected():
    with pytest.raises(ValueError):
        ExecRelay([])
