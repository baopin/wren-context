"""Host-side checks and offline snapshots for local Linux Docker Engine."""
import datetime
import ipaddress
import json
import os
import re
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


PRIVATE_NETWORKS = tuple(ipaddress.ip_network(cidr) for cidr in
                         ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def private_address(host):
    addr = ipaddress.IPv4Address(host)
    return any(addr in network for network in PRIVATE_NETWORKS)


def detect_lan():
    """Only select an unambiguous private address on the default IPv4 route."""
    def ip(*args):
        return json.loads(subprocess.check_output(["ip", "-j", "-4", *args],
                                                  stderr=subprocess.DEVNULL, timeout=3))

    try:
        devices = {route["dev"] for route in ip("route", "show", "default")}
        if len(devices) != 1:
            return ""
        device = devices.pop()
        if device.startswith(("docker", "br-", "veth", "cni", "flannel", "tun", "tap", "wg")):
            return ""
        addresses = {a["local"] for link in ip("address", "show", "dev", device)
                     for a in link["addr_info"] if a["scope"] == "global"
                     and a["family"] == "inet" and not a.get("secondary")}
        if len(addresses) == 1:
            host = addresses.pop()
            if private_address(host):
                return host
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        pass
    return ""


def initialize():
    path = ROOT / ".env"
    require(not path.is_symlink(), "Refusing a symlinked .env")
    if path.exists():
        require(path.is_file(), "Expected a regular .env file")
        print("Existing .env preserved.")
        return
    # Save only deployment parameters, never the caller's full environment.
    settings = ("COMPOSE_PROJECT_NAME", "WREN_IMAGE", "WREN_STATE_ROOT",
                "WREN_WEB_PORT", "WREN_API_PORT", "WREN_LAN_PORT", "WREN_LAN_HOST", "WREN_LAN_CLIENT")
    values = {k: os.environ[k] for k in settings if k in os.environ}
    if "WREN_LAN_HOST" not in values:
        values["WREN_LAN_HOST"] = detect_lan()
        if not values["WREN_LAN_HOST"]:
            print("No unique private IPv4 detected. Local access only. Set WREN_LAN_HOST in .env for LAN access.")
    if values["WREN_LAN_HOST"]:
        require(private_address(values["WREN_LAN_HOST"]), "LAN must use a private IPv4 address")
        print("Private LAN listener (HTTP):", values["WREN_LAN_HOST"])
    values.setdefault("WREN_LAN_PORT", values.get("WREN_WEB_PORT", "3018"))
    if os.getuid() == 1000:
        values.setdefault("WREN_STATE_ROOT", str(Path.home() / ".wren-context"))
    template = (ROOT / ".env.example").read_text(encoding="utf8")
    for key, value in values.items():
        require(re.fullmatch(r"[A-Za-z0-9_./:@+-]*", value), f"Unsupported characters in {key}")
        template = re.sub(rf"^{key}=.*$", f"{key}={value}", template, flags=re.M)
    with path.open("x", encoding="utf8") as f:
        f.write(template)
    print("Created local .env (0600).")


def show_login(data):
    require(sys.stdout.isatty(), "Run credentials in a private interactive terminal, without redirection.")
    path = data / "bootstrap-admin.json"
    require(path.is_file() and not path.is_symlink(), "Use your existing account. Initial credentials unavailable.")
    st = path.stat()
    require(st.st_uid == 1000 and not st.st_mode & 0o077, "Unsafe credential file permissions")
    info = json.loads(path.read_text(encoding="utf8"))
    print("First login only. Change the password after signing in.")
    print("Username:", info["username"])
    print("Password:", info["password"])


def main():
    os.chdir(ROOT)
    os.umask(0o077)
    action = sys.argv[1]
    if action == "init":
        initialize()
        return
    cfg = json.loads(subprocess.check_output(DC + ["config", "--format", "json"]))
    svc = cfg["services"]["ui"]
    env = svc["environment"]
    data = Path(env["WREN_UI_DATA"])
    root = dedicated(data.parent)
    require(data == root / "data", "Unexpected data path")
    ports = [int(env[key]) for key in ("WREN_WEB_PORT", "WREN_API_PORT", "WREN_LAN_PORT")]
    require(ports[1] not in (ports[0], ports[2]) and all(1024 <= p <= 65535 for p in ports), "Invalid or duplicate port")
    host, client = env.get("WREN_LAN_HOST"), env.get("WREN_LAN_CLIENT")
    origin = env.get("WREN_MCP_PUBLIC_ORIGIN")
    if origin:
        parsed = urlsplit(origin)
        require(parsed.scheme == "https" and parsed.hostname and parsed.path in ("", "/")
                and parsed.username is None and not parsed.query and not parsed.fragment
                and not any(c.isspace() for c in origin)
                and (parsed.port is None or parsed.port > 0), "MCP requires an HTTPS origin without a path")
    if host:
        require(private_address(host), "LAN must use a private IPv4 address")
    if client:
        require(host and ipaddress.IPv4Address(client) in ipaddress.ip_network(host + "/24", strict=False),
                "Client must be on the LAN /24")
    if action == "plan":
        ids = subprocess.check_output(DC + ["ps", "-a", "-q", "ui"], text=True).split()
        if not ids and (not root.exists() or (root.is_dir() and not any(root.iterdir()))):
            print("fresh")
            return
        require(len(ids) == 1, "Existing state or ambiguous project. Verify the instance before check and up.")
        # A new checkout must never replace a different instance with the same Compose name.
        current = json.loads(subprocess.check_output(["docker", "inspect", ids[0]]))[0]
        labels = current["Config"]["Labels"]
        require(labels.get("com.docker.compose.project.working_dir") == str(ROOT)
                and any(m["Source"] == m["Destination"] == str(data) for m in current["Mounts"]),
                "Compose project belongs to a different checkout or data directory")
        local = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}", svc["image"]], text=True)
        require(current["Image"] == local.strip(), "Image changed. Review the upgrade procedure before switching.")
        print("existing")
        return
    if action == "prestart":
        if subprocess.check_output(DC + ["ps", "-q", "ui"]).strip():
            return
        action = "preflight"
    if action in ("preflight", "preinstall"):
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
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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
    if action == "welcome":
        if host:
            print(f"Open http://{host}:{ports[2]}/")
        else:
            print(f"Local only: http://localhost:{ports[0]}/ on this server.")
            print("For LAN access, set WREN_LAN_HOST in .env to a private IPv4 and run bash scripts/ops.sh docker.")
        if (data / "bootstrap-admin.json").is_file():
            print("First login: bash scripts/ops.sh credentials")
        else:
            print("Sign in with your existing account.")
        return
    if action == "credentials":
        show_login(data)
        return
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
