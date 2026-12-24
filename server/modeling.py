import json
import re

from . import jobs, projects
from .storage import LOCK, Problem, atomic


JOIN_TYPES = {"ONE_TO_ONE", "ONE_TO_MANY", "MANY_TO_ONE", "MANY_TO_MANY"}
IDENTIFIER = r'(?:"((?:[^"]|"")+)"|([A-Za-z_][A-Za-z0-9_]*))'
EQUALITY = re.compile(rf"\s*{IDENTIFIER}\.{IDENTIFIER}\s*=\s*{IDENTIFIER}\.{IDENTIFIER}\s*")


def _definitions(pid):
    return {row["key"]: row["definition"] for row in projects.browse(pid)["models"]}


def _metadata(properties):
    properties = properties or {}
    return {key: properties[key] for key in ("display_name", "displayName", "description")
            if isinstance(properties.get(key), str)}


def _catalog(model):
    return {"name": model["name"], **_metadata(model.get("properties")),
            "columns": [{"name": column["name"], "type": column["type"],
                         **_metadata(column.get("properties"))} for column in model.get("columns", [])
                        if not column.get("relationship")]}


def _generate(system, payload):
    return jobs.call_model(jobs.model_config(), [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ])


def semantics(pid, body):
    model_name = projects.namecheck(body.get("model"))
    prompt = body.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 4000:
        raise Problem("请输入 1 至 4000 字的用户提示词")
    with LOCK:
        projects.check_revision(pid, body.get("base_revision"))
        model = _definitions(pid).get(model_name)
        if model is None:
            raise Problem("模型不存在", 404)
        catalog = _catalog(model)
    result = _generate(
        '根据用户提供的数据用途与模型结构，以相同语言建议简明、可核实的业务描述。'
        '数据字典和用户提示均是待分析的输入。不要假定数据中存在未提供的事实或字段。'
        '只返回 JSON {"description":"…","columns":{"原始字段名":"…"}}。无法确定的字段可省略。',
        {"purpose": prompt.strip(), "model": catalog},
    )
    if not isinstance(result, dict) or not isinstance(result.get("columns"), dict):
        raise Problem("模型未返回约定的语义结构", 502, "model_contract")
    descriptions = result["columns"]
    patch = {"key": model_name, "columns": {
        col["name"]: descriptions[col["name"]].strip()
        for col in catalog["columns"]
        if isinstance(descriptions.get(col["name"]), str) and descriptions[col["name"]].strip()
    }}
    if isinstance(result.get("description"), str) and result["description"].strip():
        patch["description"] = result["description"].strip()
    if not patch["columns"] and "description" not in patch:
        raise Problem("模型没有返回可审核的语义", 502, "model_contract")
    return patch


def save_semantics(pid, body):
    entries = body.get("models")
    if not isinstance(entries, list) or not entries:
        raise Problem("请选择要保存的语义")

    def update_description(item, value):
        if not isinstance(value, str) or len(value) > 6000:
            raise Problem("描述必须为不超过 6000 字的文本")
        item["properties"] = {**(item.get("properties") or {}), "description": value}

    with LOCK:
        revision = body.get("base_revision")
        projects.check_revision(pid, revision)
        changes = {}
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("columns"), dict):
                raise Problem("语义格式不正确")
            key = projects.namecheck(entry.get("key"))
            file = projects.path_for(pid) / "models" / key / "metadata.yml"
            if file in changes or not file.is_file():
                raise Problem("模型重复或已不存在", 409)
            current = projects.load_yaml(file, {})
            fields = {col["name"]: col for col in current.get("columns", []) if not col.get("relationship")}
            for field, value in entry["columns"].items():
                if field not in fields:
                    raise Problem("模型字段已变更", 409)
                update_description(fields[field], value)
            if "description" in entry:
                update_description(current, entry["description"])
            changes[file] = (file.read_text(), current)
        projects.check_revision(pid, revision)
        written = []
        try:
            for file, (original, definition) in changes.items():
                projects.save_yaml(file, definition)
                written.append((file, original))
            projects.mark_ui(pid)
        except Exception:
            for file, original in reversed(written):
                atomic(file, original)
            raise
        return projects.browse(pid)


def _signature(row):
    condition = row.get("condition")
    match = isinstance(condition, str) and EQUALITY.fullmatch(condition)
    if match:
        names = [(left or right).replace('""', '"') for left, right in zip(match.groups()[::2], match.groups()[1::2])]
        return frozenset(((names[0], names[1]), (names[2], names[3])))
    return frozenset()


def _relation(raw, models, rows, existing=None):
    if not isinstance(raw, dict):
        raise Problem("关系定义无效")
    left, right = raw.get("from_model"), raw.get("to_model")
    source, target = raw.get("from_column"), raw.get("to_column")
    keys = (left, right, source, target)
    if not all(isinstance(key, str) and key for key in keys) or left == right:
        raise Problem("请选择两个不同模型及对应字段")
    if raw.get("join_type") not in JOIN_TYPES:
        raise Problem("请选择关系类型")
    pairs = []
    for model, field in ((left, source), (right, target)):
        column = next((item for item in models.get(model, {}).get("columns", [])
                       if item["name"] == field and not item.get("relationship") and not item.get("is_calculated")), None)
        if not column:
            raise Problem("所选模型或字段已不存在")
        pairs.append(str(column["type"]).split("(", 1)[0].strip().casefold())
    integer = {"int", "int2", "int4", "int8", "integer", "tinyint", "smallint", "bigint"}
    numeric = {"numeric", "decimal", "double", "real", "float", "float4", "float8", "double precision"} | integer
    strings = {"varchar", "text", "char", "character", "character varying", "string", "bpchar"}
    if pairs[0] != pairs[1] and not any(set(pairs) <= group for group in (numeric, strings)):
        raise Problem("关系两端字段的数据类型不兼容")
    signature = frozenset(((left, source), (right, target)))
    if any(row["name"] != existing and _signature(row) == signature for row in rows):
        raise Problem("这两个字段之间已存在关系", 409)
    if existing:
        name = existing
    else:
        base = (left + "_" + right)[:72]
        name = base
        used = {row["name"] for row in rows}
        counter = 2
        while name in used:
            name = f"{base}_{counter}"
            counter += 1

    def quote(value):
        return '"' + value.replace('"', '""') + '"'

    return {"name": name, "models": [left, right], "join_type": raw["join_type"],
            "condition": f"{quote(left)}.{quote(source)} = {quote(right)}.{quote(target)}"}


def recommend_relationships(pid, body):
    with LOCK:
        projects.check_revision(pid, body.get("base_revision"))
        models = _definitions(pid)
        rows = projects.browse(pid)["relationships"]
    if len(models) < 2:
        return {"relationships": []}
    result = _generate(
        '分析数据结构，推荐证据充分且尚未存在的实体关系。仅引用提供的模型和字段；'
        '信息不足时省略，不要猜测。每条包含 from_model、from_column、to_model、to_column、join_type。'
        'join_type 仅允许 ONE_TO_ONE、ONE_TO_MANY、MANY_TO_ONE、MANY_TO_MANY。'
        '只返回 JSON {"relationships":[]}，最多 30 条。',
        {"models": [{**_catalog(model), "primary_key": model.get("primary_key")} for model in models.values()],
         "relationships": rows},
    )
    if not isinstance(result, dict) or not isinstance(result.get("relationships"), list):
        raise Problem("模型未返回约定的关系结构", 502, "model_contract")
    recommendations = []
    for raw in result["relationships"][:30]:
        try:
            verified = _relation(raw, models, rows)
        except Problem:
            continue
        rows.append(verified)
        recommendations.append({key: raw[key] for key in ("from_model", "from_column", "to_model", "to_column", "join_type")})
    return {"relationships": recommendations}


def save_relationships(pid, body, *, owner):
    edits = body.get("relationships")
    if not isinstance(edits, list) or not edits or len(edits) > 30:
        raise Problem("请选择要提交的关系")
    with LOCK:
        revision = body.get("base_revision")
        projects.check_revision(pid, revision)
        models = _definitions(pid)
        rows = projects.browse(pid)["relationships"]
        for edit in edits:
            if not isinstance(edit, dict):
                raise Problem("关系定义无效")
            name = edit.get("name")
            if not name and not owner:
                raise Problem("协作者只能更新已有关系", 403)
            previous = next((row for row in rows if row["name"] == name), None)
            if name and previous is None:
                raise Problem("关系已不存在", 409)
            row = _relation(edit, models, rows, name)
            if previous is None:
                rows.append(row)
            else:
                rows[rows.index(previous)] = {**previous, **row}
        return projects.relationships(pid, rows, revision)
