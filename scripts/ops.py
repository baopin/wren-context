"""Host-side checks and offline snapshots for local Linux Docker Engine."""
import datetime
import ipaddress
import json
import os
import socket
from urllib.parse import urlsplit
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DC = ["docker", "compose", "--env-file", ".env", "-f", "compose.yaml"]


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def dedicated(path):
    require(path.is_absolute() and len(path.parts) >= 3 and path.resolve() == path
            and path != ROOT and ROOT not in path.parents and path not in ROOT.parents
            and not any(c in str(path) for c in ",:\n"), "Use an absolute, dedicated path outside the checkout")
    return path


def directory(path, create=False):
    require(not path.is_symlink(), f"Symlink rejected: {path}")
    if create and not path.exists():
        path.mkdir(mode=0o700)
        if os.getuid() == 0:
            os.chown(path, 1000, 1000)
    require(path.is_dir() and path.stat().st_uid == 1000 and
            path.stat().st_mode & 0o777 == 0o700, f"Expected a UID 1000 directory with mode 0700: {path}")


def main():
    os.chdir(ROOT)
    os.umask(0o077)
    action = sys.argv[1]
    cfg = json.loads(subprocess.check_output(DC + ["config", "--format", "json"]))
    svc = cfg["services"]["ui"]
    env = svc["environment"]
    data = Path(env["WREN_UI_DATA"])
    root = dedicated(data.parent)
    require(data == root / "data", "Unexpected data path")
    ports = [int(env[key]) for key in ("WREN_WEB_PORT", "WREN_API_PORT", "WREN_LAN_PORT")]
    require(len(set(ports)) == 3 and all(1024 <= p <= 65535 for p in ports), "Invalid or duplicate port")
    host, client = env.get("WREN_LAN_HOST"), env.get("WREN_LAN_CLIENT")
    origin = env.get("WREN_MCP_PUBLIC_ORIGIN")
    if origin:
        parsed = urlsplit(origin)
        require(parsed.scheme == "https" and parsed.hostname and parsed.path in ("", "/")
                and parsed.username is None and not parsed.query and not parsed.fragment
                and not any(c.isspace() for c in origin)
                and (parsed.port is None or parsed.port > 0), "MCP requires an HTTPS origin without a path")
    if host:
        addr = ipaddress.IPv4Address(host)
        require(any(addr in ipaddress.ip_network(n) for n in
                    ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")), "LAN must use a private IPv4 address")
    if client:
        require(host and ipaddress.IPv4Address(client) in ipaddress.ip_network(host + "/24", strict=False),
                "Client must be on the LAN /24")
    if action in ("doctor", "preinstall"):
        if action == "preinstall":
            require(os.getuid() in (0, 1000), "Run as UID 1000 or root")
            require(root.parent.is_dir() and os.access(root.parent if not root.exists() else root, os.W_OK),
                    "State directory or its parent must be writable")
            if root.exists():
                directory(root)
                require(not any(root.iterdir()), "Existing state detected. Use check and up, not install.")
            require(not subprocess.check_output(DC + ["ps", "-a", "-q", "ui"]).strip(),
                    "This Compose project already has a container. Choose a different project.")
        endpoints = [("127.0.0.1", p) for p in ports[:2]]
        if host:
            endpoints.append((host, ports[2]))
        for address, port in endpoints:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                try:
                    probe.bind((address, port))
                except OSError as exc:
                    raise SystemExit(f"Cannot bind {address}:{port}: {exc}") from exc
        print("Configuration and host port preflight OK:", cfg["name"], root)
        return
    if action == "prepare":
        require(os.getuid() in (0, 1000), "Run as UID 1000 or root")
        require(not root.exists() or (root.is_dir() and not any(root.iterdir())), "prepare requires a fresh empty directory")
        directory(root, True)
        for name in ("data", "sample-data", "backups"):
            directory(root / name, True)
    for path in (root, data, root / "sample-data", root / "backups"):
        directory(path)
    if action in ("prepare", "check"):
        print("Configuration and directory permissions OK:", cfg["name"], root)
        return
    require(action in ("backup", "restore"), "Unknown action")
    run = ["docker", "run", "--rm", "--network", "none", "--user", "1000:1000"]
    if action == "backup":
        require(not subprocess.check_output(DC + ["ps", "-q", "ui"]).strip(), "Stop the service before backup")
        require((data / "app.sqlite").is_file(), "No initialized database")
        name = datetime.datetime.now(datetime.timezone.utc).strftime("wren-%Y%m%dT%H%M%SZ.zip")
        run += ["-v", f"{data}:{data}", "-v", f"{root}/backups:/snapshots",
                "-e", f"WREN_UI_DATA={data}", svc["image"], "./scripts/python",
                "scripts/backup.py", "backup", "/snapshots/" + name, "--include-secrets", "--include-results"]
        subprocess.run(run, check=True)
        print("Sensitive offline archive:", root / "backups" / name)
    else:
        require(len(sys.argv) == 4, "restore requires ARCHIVE NEW_ROOT")
        archive = Path(sys.argv[2]).resolve()
        new = dedicated(Path(sys.argv[3]))
        require(archive.is_file() and not new.exists() and root not in new.parents,
                "Require a trusted archive and an unused new root outside the current state")
        directory(new, True)
        for name in ("sample-data", "backups"):
            directory(new / name, True)
        run += ["-v", f"{new}:{new}", "-v", f"{archive}:/snapshot.zip:ro",
                "-e", f"WREN_UI_DATA={new}/data", svc["image"], "./scripts/python",
                "scripts/backup.py", "restore", "/snapshot.zip"]
        subprocess.run(run, check=True)
        print("Restored separately. Review paths, samples and permissions before switching:", new)


if __name__ == "__main__":
    main()
