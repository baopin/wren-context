"""Check file inventory, PRD IDs, Markdown links and source archive contents."""
import csv
import hashlib
import json
import re
import zipfile
from pathlib import Path
from package_source import ROOT, files


def check(ok, why):
    if not ok:
        raise SystemExit(why)


def matrix(name):
    with (ROOT / "docs" / "testing" / name).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    result = {r["需求编号"]: (r["需求名称"], r["阶段"]) for r in rows}
    check(len(result) == len(rows) == 49 and all(result), "Review the 49 acceptance IDs: " + name)
    return result


def check_sources(names):
    def read(name):
        return (ROOT / name).read_text("utf-8")

    def norm(name):
        return re.sub(r"[-_.]+", "-", name.lower())

    def compare(label, expected, actual):
        check(len(actual) == len(set(actual)), f"Duplicate {label} records")
        diff = expected.symmetric_difference(actual)
        check(not diff, f"{label} mismatch: {sorted(diff)[:8]}")

    records = json.loads(read("docs/DEPENDENCY-LICENSES.json"))
    check(all(r["ecosystem"] in ("python", "npm") for r in records), "Unknown dependency ecosystem")
    locked = {k: v["version"] for k, v in json.loads(read("web/package-lock.json"))["packages"].items() if k}
    compare("npm", set(locked.items()), [(r["name"], r["version"]) for r in records if r["ecosystem"] == "npm"])
    pins = set()
    for line in read("requirements.lock").splitlines():
        if line.strip() and not line.startswith("#"):
            name, version = line.split("==", 1)
            pins.add((norm(name), version.strip()))
    py = [r for r in records if r["ecosystem"] == "python"]
    compare("Python", pins, [(norm(r["name"]), r["version"]) for r in py])
    check(all((r.get("license") or r.get("classifiers")) and r.get("source") for r in py),
          "Missing Python license metadata or source")
    reused = json.loads(read("docs/reuse-manifest.json"))
    paths = set()
    for entry in reused:
        name = entry["path"]
        check(name in names and name not in paths, f"Missing or duplicate reused path: {name}")
        paths.add(name)
        current = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        check(current == entry["current_sha256"] and
              (current != entry["original_sha256"]) == entry["modified"], f"Review reused file: {name}")
    criteria = {}
    for line in read("docs/product/PRD.md").splitlines():
        if line.startswith("## "):
            chapter = line[3:5]
        match = re.match(r"^\|([A-Z]{2}\d{2})\s+(S\d)<br>([^|]+)", line)
        if match:
            key, stage, title = match.groups()
            check(key not in criteria, f"Duplicate PRD key: {key}")
            criteria[key] = (int(chapter), stage, title)
    with (ROOT / "docs/testing/acceptance.csv").open(encoding="utf-8-sig", newline="") as f:
        check(criteria == {r["需求编号"]: (int(r["章节"]), r["阶段"], r["需求名称"])
                           for r in csv.DictReader(f)}, "PRD and acceptance template diverged")
    for line in read(".env.example").splitlines():
        if line and not line.startswith("#") and "=" in line:
            key = line.partition("=")[0]
            check(key in read("docs/deployment/DEPLOYMENT.md"), f"Undocumented deployment variable: {key}")
    for script in (n for n in names if n.startswith("scripts/")):
        check(Path(script).name in read("docs/deployment/OPERATIONS.md"), f"Undocumented script: {script}")


names = set(files())
check_sources(names)
required = {"server/app.py", "web/package-lock.json", "LICENSE", "vendor/LICENSE-WREN",
            "README.md", "Dockerfile", "compose.yaml", ".env.example", "CHANGELOG.md",
            "scripts/python", "docs/product/PRD.md", "docs/testing/acceptance.csv", "docs/testing/evidence.csv"}
check(required <= names, f"Missing files: {required - names}")
check(matrix("acceptance.csv") == matrix("evidence.csv"), "Acceptance IDs or names diverged")
for name in names:
    if name.endswith(".md") and not name.startswith("vendor/"):
        doc = ROOT / name
        for url in re.findall(r"\]\(([^ )]+)", doc.read_text("utf-8")):
            target = url.split("#")[0]
            if target and "://" not in target and not target.startswith("mailto:"):
                dest = (doc.parent / target).resolve()
                check(dest.is_relative_to(ROOT) and dest.relative_to(ROOT).as_posix() in names,
                      f"Unpackaged link: {name} -> {url}")
with zipfile.ZipFile(ROOT / "artifacts/wren-context-ui-source.zip") as z:
    index = "SOURCE-MANIFEST.json"
    manifest = json.loads(z.read(index))
    check(set(manifest) == names and set(z.namelist()) == names | {index}
          and len(z.namelist()) == len(names) + 1, "Unexpected or duplicate source entries")
    for name, sha in manifest.items():
        expected_mode = 0o755 if name.endswith(".sh") or name == "scripts/python" else 0o644
        check((z.getinfo(name).external_attr >> 16) & 0o777 == expected_mode, "Unexpected ZIP permissions: " + name)
        raw = z.read(name)
        check(hashlib.sha256(raw).hexdigest() == sha and raw == (ROOT / name).read_bytes(),
              "Stale or damaged source: " + name)
print(json.dumps({"status": "passed", "source_files": len(names), "requirements": 49}))
