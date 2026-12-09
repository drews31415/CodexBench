"""Runs inside the track B client container: what can it reach, directly and via the proxy?"""

import json
import os
import socket
import urllib.request

ALLOWED, OTHER, ALLOWED_IP = os.environ["ALLOWED_HOST"], os.environ["OTHER_HOST"], os.environ["ALLOWED_IP"]
PROXY = os.environ["HTTP_PROXY"]


def fetch(url, proxy):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": PROXY} if proxy else {}))
    try:
        return opener.open(url, timeout=5).status
    except urllib.error.HTTPError as error:
        return error.code
    except Exception as error:
        return type(error).__name__


def connect(target):
    host, port = PROXY.rsplit("/", 1)[1].split(":")
    with socket.create_connection((host, int(port)), timeout=5) as sock:
        sock.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode())
        return int(sock.recv(64).split()[1])


print(json.dumps({
    "direct_name": fetch(f"http://{ALLOWED}:8080/", False),
    "direct_ip": fetch(f"http://{ALLOWED_IP}:8080/", False),
    "direct_internet": fetch("http://1.1.1.1/", False),
    "proxy_allowed": fetch(f"http://{ALLOWED}:8080/", True),
    "proxy_other": fetch(f"http://{OTHER}:8080/", True),
    "proxy_internet": fetch("http://1.1.1.1/", True),
    "connect_other": connect(f"{OTHER}:443"),
    "connect_internet": connect("1.1.1.1:443"),
}))
