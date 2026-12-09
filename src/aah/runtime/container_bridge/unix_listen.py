"""Task-container side: accept on a unix socket; per connection run argv and copy bytes.

    python unix_listen.py <socket path> -- <argv...>

Plain sockets and threads so it runs on every task image's Python (3.6 included).
"""
import os
import socket
import subprocess
import sys
import threading

CHUNK = 65536


def pump(read, write, finish):
    try:
        while True:
            data = read(CHUNK)
            if not data:
                break
            write(data)
    except OSError:
        pass
    finally:
        try:
            finish()
        except OSError:
            pass


def serve_one(connection, argv):
    process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)

    def to_process(data):
        process.stdin.write(data)
        process.stdin.flush()

    outbound = threading.Thread(target=pump, args=(process.stdout.read, connection.sendall,
                                                   lambda: connection.shutdown(socket.SHUT_WR)), daemon=True)
    inbound = threading.Thread(target=pump, args=(connection.recv, to_process, process.stdin.close), daemon=True)
    outbound.start()
    inbound.start()
    outbound.join()
    if process.poll() is None:
        process.kill()
    process.wait()
    connection.close()


def serve(path, argv):
    if os.path.exists(path):
        os.unlink(path)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    os.chmod(path, 0o600)
    server.listen(16)
    print("listening", path, flush=True)
    while True:
        connection, _ = server.accept()
        threading.Thread(target=serve_one, args=(connection, argv), daemon=True).start()


def main(args):
    if len(args) < 3 or args[1] != "--":
        raise SystemExit("usage: unix_listen.py <socket> -- <argv...>")
    serve(args[0], args[2:])


if __name__ == "__main__":
    main(sys.argv[1:])
