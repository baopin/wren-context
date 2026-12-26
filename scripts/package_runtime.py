"""Prepare the Linux runtime in a new directory, leaving build dependencies intact."""
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig


def skip(directory, entries):
    # Limit exclusions to the build venv; keep license files and package metadata.
    parts = Path(directory).parts
    ignored = set()
    for name in entries:
        if name == "__pycache__":
            ignored.add(name)
        elif name == "tests" and "site-packages" in parts:
            if set(parts) & {"numpy", "pandas", "pyarrow"}:
                ignored.add(name)
        elif name.endswith(".so") and ".cpython-" in name and not name.endswith(sysconfig.get_config_var("EXT_SUFFIX")):
            ignored.add(name)
    return ignored


def main():
    dest = Path("/runtime")
    dest.mkdir()
    venv = dest / ".venv"
    shutil.copytree(".venv", venv, symlinks=True, ignore=skip)
    # pip is only used at build time; the installed distributions and pytest stay.
    packages = venv / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
    shutil.rmtree(packages / "pip", ignore_errors=False)
    for path in packages.glob("pip-*.dist-info"):
        shutil.rmtree(path)
    for path in (venv / "bin").glob("pip*"):
        path.unlink()
    node = dest / "node"
    shutil.copy2("/usr/local/bin/node", node)
    for binary in [node, *packages.rglob("*.so*")]:
        if binary.is_symlink() or not binary.is_file():
            continue
        with binary.open("rb") as f:
            if f.read(4) != b"\x7fELF":
                continue
        subprocess.run(["strip", "--strip-unneeded", str(binary)], check=True)


if __name__ == "__main__":
    main()
