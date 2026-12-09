"""Loopback fake of the Responses API (SSE) for model-free runtime probes (DL-044 B1).

First request: one shell tool call running ``FAKE_SCRIPT`` (env). Later requests: a final
assistant message. Every request body is kept in ``state.requests``. Stdlib only, since it runs
inside the client container.
"""

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_SCRIPT = "pwd"


def shell_call(body, script):
    for tool in body.get("tools") or []:
        name = tool.get("name") or ""
        props = (tool.get("parameters") or {}).get("properties") or {}
        if name == "exec_command" and "cmd" in props:
            return name, {"cmd": script, **({"workdir": os.environ.get("FAKE_WORKDIR", "/testbed")}
                                            if "workdir" in props else {})}
    return None, None


class State:
    def __init__(self):
        self.requests = []
        self.lock = threading.Lock()


def handler(state, script):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"data":[],"models":[]}')

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                body = json.loads(raw)
            except ValueError:
                body = {}
            if os.environ.get("FAKE_LOG_TOOLS"):
                print(json.dumps({"path": self.path, "tools": [t.get("name") or t.get("type")
                                                              for t in body.get("tools") or []]}), flush=True)
            with state.lock:
                state.requests.append({"path": self.path, "body": body})
                turn = sum(r["path"].endswith("/responses") for r in state.requests)
            if turn == 1 and os.environ.get("FAKE_DELAY"):
                time.sleep(float(os.environ["FAKE_DELAY"]))
            if not self.path.endswith("/responses"):
                self.send_response(404)
                self.end_headers()
                return
            name, args = shell_call(body, script) if turn == 1 else (None, None)
            item = ({"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": name,
                     "arguments": json.dumps(args)} if name else
                    {"type": "message", "role": "assistant", "id": f"msg_{turn}",
                     "content": [{"type": "output_text", "text": "probe finished"}]})
            rid = f"resp_{turn}"
            usage = {"input_tokens": 10, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 5,
                     "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 15}
            events = [{"type": "response.created", "response": {"id": rid}},
                      {"type": "response.output_item.added", "output_index": 0, "item": item},
                      {"type": "response.output_item.done", "output_index": 0, "item": item},
                      {"type": "response.completed", "response": {"id": rid, "usage": usage}}]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in events:
                self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
            self.wfile.flush()
    return Handler


def start(script=None, host="127.0.0.1", port=0):
    state = State()
    server = ThreadingHTTPServer((host, port), handler(state, script or os.environ.get("FAKE_SCRIPT", DEFAULT_SCRIPT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, state


if __name__ == "__main__":  # standalone "outside world" model server for egress tests
    import sys
    _, state = start(host="0.0.0.0", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8080)
    print("serving", flush=True)
    while True:
        time.sleep(3600)
