"""Bounded local readiness probe. No credentials, external requests or SQL jobs."""
import http.client
import json
import os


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
    probe("127.0.0.1", web, "/api/health")
    probe("127.0.0.1", web, "/")
    print("ready: web, API, storage")
