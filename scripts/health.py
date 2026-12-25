"""Bounded local readiness probe. No credentials, external requests or SQL jobs."""
import http.client
import json
import os
from pathlib import Path
import socket
import sys


def verify_listeners(web, api, lan, lan_port):
    # With host networking another container can answer on an occupied port.
    # Check the listening socket inode against the local worker's file descriptors.
    if not sys.platform.startswith("linux"):
        return
    data = Path(os.environ.get("WREN_UI_DATA", "data"))
    pids = json.loads((data / "services.json").read_text())
    expected = [("web", "127.0.0.1", web), ("api", "127.0.0.1", api)]
    if lan:
        expected.append(("web", lan, lan_port))
    listeners = {}
    for line in Path("/proc/net/tcp").read_text().splitlines()[1:]:
        fields = line.split()
        if fields[3] == "0A":  # TCP_LISTEN
            listeners[fields[1]] = f"socket:[{fields[9]}]"
    for worker, host, port in expected:
        address = socket.inet_aton(host)[::-1].hex().upper()
        target = listeners.get(f"{address}:{int(port):04X}")
        fds = Path("/proc") / str(int(pids[worker])) / "fd"
        if target and fds.is_dir():
            for fd in fds.iterdir():
                try:
                    if os.readlink(fd) == target:
                        break
                except FileNotFoundError:
                    continue
            else:
                raise SystemExit(f"Port conflict: {host}:{port} is not owned by this {worker} worker")
        else:
            raise SystemExit(f"Missing {worker} listener on {host}:{port}")


def probe(host, port, path):
    conn = http.client.HTTPConnection(host, int(port), timeout=2)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        body = response.read(4096)
        if response.status != 200 or not body:
            raise SystemExit(f"{host}:{port}{path} HTTP {response.status} or empty")
        if path == "/api/health" and json.loads(body).get("status") != "ready":
            raise SystemExit("storage not ready")
    finally:
        conn.close()


if __name__ == "__main__":
    web = os.getenv("WREN_WEB_PORT", "3018")
    lan = os.getenv("WREN_LAN_HOST")
    port = os.getenv("WREN_LAN_PORT", "13018")
    verify_listeners(web, os.getenv("WREN_API_PORT", "8018"), lan, port)
    if lan and os.getenv("WREN_LAN_CLIENT") in (None, "", lan):
        probe(lan, port, "/api/health")
    probe("127.0.0.1", web, "/api/health")
    probe("127.0.0.1", web, "/")
    print("ready: web, API, storage")
