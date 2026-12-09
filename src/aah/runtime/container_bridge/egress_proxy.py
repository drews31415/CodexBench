"""Allowlist egress proxy for the track B client container (DL-044 B1). Stdlib only.

    python egress_proxy.py --listen 0.0.0.0:3128 --allow api.example.com:443 [--allow host:port ...]

Supports ``CONNECT host:port`` (HTTPS tunnels) and absolute-form plain HTTP requests. Anything not
on the allowlist gets 403. One JSON line per decision goes to stdout with method, host, port and
verdict only: never paths, headers or bodies, which may carry credentials. Plain HTTP requests
are forwarded with ``Connection: close`` so a kept-alive connection cannot switch hosts.
"""
import asyncio
import json
import sys
import time
from urllib.parse import urlsplit

CHUNK = 65536
HEAD_LIMIT = 65536
DROP = (b"proxy-connection", b"proxy-authorization", b"connection", b"keep-alive")


def log(method, host, port, verdict):
    print(json.dumps({"ts": round(time.time(), 3), "method": method, "host": host, "port": port,
                      "verdict": verdict}), flush=True)


def parse_allow(items):
    allowed = set()
    for item in items:
        host, sep, port = item.rpartition(":")
        if not sep or not host or not port.isdigit():
            raise SystemExit(f"bad --allow {item!r}: need host:port")
        allowed.add((host.lower(), int(port)))
    return frozenset(allowed)


async def pipe(reader, writer):
    try:
        while True:
            data = await reader.read(CHUNK)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (ConnectionError, OSError):
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def refuse(writer, status=b"403 Forbidden"):
    writer.write(b"HTTP/1.1 " + status + b"\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
    try:
        await writer.drain()
    finally:
        writer.close()


def make_client(allowed):
    async def client(reader, writer):
        try:
            head = await reader.readuntil(b"\r\n\r\n")
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
            writer.close()
            return
        lines = head.split(b"\r\n")
        try:
            method, target, version = lines[0].decode("latin-1").split(" ")
        except ValueError:
            await refuse(writer, b"400 Bad Request")
            return
        if method == "CONNECT":
            host, _, port = target.rpartition(":")
            port = int(port) if port.isdigit() else 0
        else:
            url = urlsplit(target)
            if url.scheme != "http" or not url.hostname:
                log(method, None, None, "malformed")
                await refuse(writer, b"400 Bad Request")
                return
            host, port = url.hostname, url.port or 80
        host = host.strip("[]").lower()
        if (host, port) not in allowed:
            log(method, host, port, "denied")
            await refuse(writer)
            return
        try:
            up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(host, port), 15)
        except (OSError, asyncio.TimeoutError):
            log(method, host, port, "upstream_error")
            await refuse(writer, b"502 Bad Gateway")
            return
        log(method, host, port, "allowed")
        if method == "CONNECT":
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await writer.drain()
        else:
            path = url.path or "/"
            if url.query:
                path += "?" + url.query
            kept = [line for line in lines[1:] if line and line.split(b":", 1)[0].strip().lower() not in DROP]
            up_writer.write(b"\r\n".join([f"{method} {path} {version}".encode("latin-1"), *kept,
                                          b"Connection: close", b"", b""]))
            await up_writer.drain()
        await asyncio.gather(pipe(reader, up_writer), pipe(up_reader, writer))
    return client


async def serve(listen, allowed):
    host, _, port = listen.rpartition(":")
    server = await asyncio.start_server(make_client(allowed), host, int(port), limit=HEAD_LIMIT)
    print(json.dumps({"listening": listen, "allow": sorted(f"{h}:{p}" for h, p in allowed)}), flush=True)
    async with server:
        await server.serve_forever()


def main(argv):
    listen, allow = "0.0.0.0:3128", []
    it = iter(argv)
    for arg in it:
        if arg == "--listen":
            listen = next(it)
        elif arg == "--allow":
            allow.append(next(it))
        else:
            raise SystemExit(f"unknown argument {arg!r}")
    if not allow:
        raise SystemExit("at least one --allow host:port is required")
    asyncio.run(serve(listen, parse_allow(allow)))


if __name__ == "__main__":
    main(sys.argv[1:])
