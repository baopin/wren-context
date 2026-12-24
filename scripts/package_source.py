"""Create an exact, portable source archive from the reviewed file list."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LIST = "config/source-files.txt"
BLOCKED = {".git", ".env", "artifacts", "work", "node_modules", ".next",
           ".runtime", ".extras", ".venv", "__pycache__", "backups", "sample-data",
           "profiles.yml", "secrets.json", "bootstrap-admin.json", ".connection-key"}


def files():
    names = (ROOT / LIST).read_text("utf-8").splitlines()
    if names != sorted(set(names)) or LIST not in names:
        raise ValueError("Source list must be sorted, unique and include itself")
    for name in names:
        rel = PurePosixPath(name)
        path = ROOT / name
        if (not name or name != rel.as_posix() or rel.is_absolute() or "\\" in name
                or ":" in name or ".." in rel.parts or BLOCKED.intersection(rel.parts)
                or ("data" in rel.parts and not name.startswith("web/src/utils/data/"))
                or any(p.startswith(".env") and p != ".env.example" for p in rel.parts)
                or rel.suffix.lower() in {".pyc", ".log", ".key", ".pem", ".pfx", ".duckdb", ".sqlite", ".parquet", ".zip"}
                or not path.is_file() or path.resolve() != path):
            raise ValueError("Missing or unsafe source path: " + name)
    return names


def main():
    dest = ROOT / "artifacts/wren-context-ui-source.zip"
    dest.parent.mkdir(exist_ok=True)
    hashes = {}
    with tempfile.TemporaryDirectory(dir=dest.parent) as stage:
        temp = Path(stage) / dest.name
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as z:
            for name in files():
                data = (ROOT / name).read_bytes()
                hashes[name] = hashlib.sha256(data).hexdigest()
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = (0o100755 if name.endswith(".sh") or name == "scripts/python" else 0o100644) << 16
                z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
            z.writestr(zipfile.ZipInfo("SOURCE-MANIFEST.json"), json.dumps(hashes, indent=2))
        temp.replace(dest)
    print("Source archive:", dest.name, "files:", len(hashes))


if __name__ == "__main__":
    main()
