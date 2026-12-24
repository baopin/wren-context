"""Check the Wren theme source and the compiled Ant controls before release."""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1] / "web"
src = root / "src"
errors = []
legacy = re.compile(r"#(?:005[124](?:cc|cf)|1644a2|0649ad|2f54eb|1890ff|1677ff|4096ff|40a9ff|1b6ea9|7865e9)\b|geekblue-6|antd/dist/antd(?:\.min)?\.css|<Tag color=.cyan.", re.I)
files = sorted(p for p in src.rglob("*") if p.suffix in {".tsx", ".ts", ".less", ".css", ".js"})
for path in files:
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        # The two data visualisation components have their own chart palettes.
        if path.name == "ThreadAnswer.tsx" and "const blue=" in line:
            continue
        if path.name == "AnalysisApp.tsx" and ("const standard=" in line or "蓝色" in line):
            continue
        if legacy.search(line):
            errors.append(f"{path.relative_to(root)}:{i} legacy UI accent")
css = (root / "public/classic.css").read_text(encoding="utf-8")
for selector, prop in [(".ant-btn-primary", "background"), (".ant-tabs-ink-bar", "background"),
                       (".ant-tabs-tab.ant-tabs-tab-active .ant-tabs-tab-btn", "color"),
                       (".ant-btn-link", "color")]:
    blocks = re.findall(r"^"+re.escape(selector)+r"\s*\{([^}]*)\}", css, re.M)
    if not any(re.search(r"\b"+prop+r"(?:-color)?:\s*#24676a\b", b, re.I) for b in blocks):
        errors.append("Unexpected theme for "+selector)
if errors:
    raise SystemExit("\n".join(errors))
print("Wren UI theme OK", len(files), "files and 4 compiled component rules")
