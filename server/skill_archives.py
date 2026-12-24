"""Import Markdown descriptions into the existing analysis-skill registry."""
import io
from pathlib import PurePosixPath
import re
import stat
import zipfile
import zlib

import yaml

from .storage import Problem

MAX_ARCHIVE = 2 * 1024 * 1024
MAX_PACKAGE = 5 * 1024 * 1024
MAX_CONTENT = 32 * 1024
PACKAGE_NAME = re.compile(r"[a-z0-9-]+")


def read_skill_archive(raw, *, package_format=False):
    archive_limit = MAX_PACKAGE if package_format else MAX_ARCHIVE
    if not raw or len(raw) > archive_limit:
        if package_format:
            raise Problem("请选择一个不超过 5 MB 的 .zip 文件。")
        raise Problem("技能 ZIP 大小须在 1 字节到 2 MiB 之间")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if not entries or len(entries) > 128 or sum(e.file_size for e in entries) > 8 * MAX_ARCHIVE:
                raise Problem("技能 ZIP 的文件数或解压大小超出上限")
            roots, manifest, seen, ignored = set(), None, set(), 0
            for entry in entries:
                path = PurePosixPath(entry.filename)
                mode = stat.S_IFMT(entry.external_attr >> 16)
                if (not path.parts or path.is_absolute() or ".." in path.parts or "\\" in entry.filename
                        or ":" in entry.filename or path in seen or mode not in (0, stat.S_IFDIR, stat.S_IFREG)
                        or entry.flag_bits & 1):
                    raise Problem("技能 ZIP 含有无效、重复或加密的条目")
                seen.add(path)
                roots.add(path.parts[0])
                if entry.is_dir():
                    continue
                if len(path.parts) < 2:
                    raise Problem("技能 ZIP 需要一个顶层文件夹")
                if len(path.parts) == 2 and path.name == "SKILL.md":
                    manifest = entry
                else:
                    ignored += 1
            if len(roots) != 1 or not manifest or not 0 < manifest.file_size <= MAX_CONTENT:
                raise Problem("技能 ZIP 需要一个顶层文件夹，其中包含不超过 32 KiB 的 SKILL.md")
            with archive.open(manifest) as stream:
                raw_text = stream.read(MAX_CONTENT + 1)
                if len(raw_text) > MAX_CONTENT:
                    raise Problem("SKILL.md 超过 32 KiB")
            text = raw_text.decode("utf-8-sig").strip()
    except (zipfile.BadZipFile, UnicodeDecodeError, OSError, RuntimeError, NotImplementedError, zlib.error):
        raise Problem("无法读取技能 ZIP 或 UTF-8 格式的 SKILL.md") from None

    folder = roots.pop()
    lines = text.splitlines()
    metadata = {}
    if lines and lines[0] == "---":
        try:
            end = lines.index("---", 1)
            header = yaml.load("\n".join(lines[1:end]), Loader=yaml.BaseLoader)
            if isinstance(header, dict):
                metadata = header
            text = "\n".join(lines[end+1:]).strip()
        except (ValueError, yaml.YAMLError):
            raise Problem("SKILL.md 的 YAML 首部格式无效") from None
    if package_format:
        return package_record(folder, metadata, text), ignored

    label = metadata.get("name", folder)
    description = metadata.get("description", "")
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 80:
        raise Problem("技能名称须在 1 到 80 字之间")
    if not isinstance(description, str) or len(description) > 500:
        raise Problem("技能描述最多 500 字")
    if not 1 <= len(text) <= 4000:
        raise Problem("SKILL.md 的分析说明须在 1 到 4000 字之间")
    slug = re.sub(r"[^A-Za-z0-9_]+", "_", folder).strip("_").lower()
    if not slug or len(slug) > 73:
        raise Problem("顶层文件夹需有可用于生成标识的英文字母或数字")
    return {"id": "custom_"+slug, "label": label.strip(), "description": description,
            "content": text, "enabled": False}, ignored


def package_record(folder, metadata, text):
    if not PACKAGE_NAME.fullmatch(folder) or not any(char.isalnum() for char in folder):
        raise Problem("技能文件夹名称须由小写英文字母、数字和连字符组成")
    if metadata.get("name") != folder:
        raise Problem("SKILL.md 的 YAML 首部须包含与文件夹同名的 name")
    description = metadata.get("description")
    if not isinstance(description, str) or not description.strip():
        raise Problem("SKILL.md 的 YAML 首部须包含 description")
    return {"id": "custom_" + folder.replace("-", "_"), "label": folder,
            "description": description.strip(), "content": text, "enabled": True}
