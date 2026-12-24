"""Home contracts for selectable providers, plans and bounded analysis skills."""
from datetime import date
import re

from . import storage as S

EFFORTS = ("low", "medium", "high", "xhigh")
SKILLS = ("analyze-data", "data-export", "genbi-app", "generate-report", "uploaded-files")
DATE_START = "1900-01-01"
DATE_END = "2999-12-31"


def requests_analysis_skill(question):
    """Infer the built-in skill only from an affirmative request, not a mention."""
    target = r'(?:数据分析技能|分析数据技能|(?<![a-z0-9_-])analyze-data(?![a-z0-9_-]))'
    action = r'(?:使用|采用|调用|启用|运行|用|\b(?:use|invoke|run|enable)\b)'
    negative = r"(?:不要|不需要|不用|不必|无需|禁止|禁用|停用|取消|别|勿|不再|不(?=使用|采用|调用|启用|运行)|\b(?:not|never|without|disable|avoid|don['’]t)\b)"
    requested = False
    for clause in re.split(r'[,，。；;！？!?\n]', question):
        for match in re.finditer(target, clause, re.I):
            before, after = clause[:match.start()].rstrip(), clause[match.end():].lstrip()
            if re.search(negative + r'.{0,20}$', before, re.I) or re.match(r'^(?:请)?(?:不要用|禁用|停用|不用)', after):
                return False
            if re.search(action + r'\s*(?:一下|the|内置的?)?\s*[“「"]?$', before, re.I):
                requested = True
            if not before.strip() and (not after or after.startswith(('：', ':'))):
                requested = True
    return requested


def native_deepseek_flash(config):
    return (config.get("model") == "deepseek-flash"
            and (config.get("base_url") or "").rstrip("/") in {"https://api.deepseek.com", "https://api.deepseek.com/v1"})


def supports_effort(config):
    return bool(config.get("effort_enabled")) or native_deepseek_flash(config)


def usage(payload):
    raw = payload.get("usage")
    if not isinstance(raw, dict):
        return {}
    details = raw.get("prompt_tokens_details") or {}
    cached = details.get("cached_tokens") if isinstance(details, dict) else None
    fields = {
        "input": raw.get("prompt_tokens"),
        "cached_input": cached if cached is not None else raw.get("prompt_cache_hit_tokens"),
        "output": raw.get("completion_tokens"),
    }
    return {key: val for key, val in fields.items() if type(val) is int and val >= 0}


def validated_attachments(entries):
    if not isinstance(entries,list) or not 1<=len(entries)<=4:
        raise S.Problem("每次可提交 1 至 4 个文本参考文件")
    files=[]
    size=0
    for item in entries:
        name=item.get("name") if isinstance(item,dict) else None
        text=item.get("text") if isinstance(item,dict) else None
        if (not isinstance(name,str) or not 1<=len(name)<=150 or
                not isinstance(text,str) or "\x00" in text or not re.search(r"\.(txt|md|csv|json)$",name,re.I)):
            raise S.Problem("附件需为受支持的 UTF-8 文本文件")
        size+=len(text.encode("utf-8"))
        files.append({"name":name,"text":text})
    if size>32768:raise S.Problem("文本附件合计不得超过 32 KiB")
    return files


def clarification_options(raw):
    if not isinstance(raw, list):
        return []
    options = []
    for item in raw[:5]:
        if isinstance(item, str):
            item = {"label": item, "description": ""}
        if not isinstance(item, dict):
            continue
        label, description = item.get("label"), item.get("description", "")
        if isinstance(label, str) and label.strip() and isinstance(description, str):
            options.append({"label": label.strip()[:160], "description": description.strip()[:360]})
    return options


def panels(raw):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 4:
        raise S.Problem("分析应用需要 1 至 4 个查询组件", 502, "model_contract")
    items = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise S.Problem("分析应用组件格式错误", 502, "model_contract")
        title, sql, kind = item.get("title"), item.get("sql"), item.get("kind")
        if not isinstance(title, str) or not title.strip() or not isinstance(sql, str) or not 0 < len(sql) <= 12000:
            raise S.Problem("分析组件需要名称和只读 SQL", 502, "model_contract")
        if kind not in ("kpi", "line", "bar", "table"):
            raise S.Problem("未知的分析组件类型", 502, "model_contract")
        items.append({"id": str(i), "title": title.strip()[:120], "sql": sql, "kind": kind})
    return items


def bindings(raw):
    if not isinstance(raw, dict):
        raise S.Problem("日期范围格式无效")
    values = {}
    for key in ("start", "end"):
        value = raw.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise S.Problem("请输入有效的起止日期")
        try:
            values[key] = date.fromisoformat(value).isoformat()
        except ValueError as exc:
            raise S.Problem("请输入有效的起止日期") from exc
    if not DATE_START <= values["start"] < values["end"] <= DATE_END:
        raise S.Problem("结束日期必须晚于起始日期")
    return values


def can_filter(items):
    return all("'"+DATE_START+"'" in item["sql"] and "'"+DATE_END+"'" in item["sql"] for item in items)


def bind_panel(sql, values):
    # Replace only the two literals specified by the approved plan. Dates are
    # ISO-normalized above and the bound SQL is rechecked by the query engine.
    return sql.replace("'"+DATE_START+"'", "'"+values["start"]+"'").replace("'"+DATE_END+"'", "'"+values["end"]+"'")


SKILL_LABELS = dict(zip(SKILLS, ("分析数据","查询并导出 CSV","创建 GenBI 应用","生成报告","结合附件分析")))

def custom_skills(project_id=None):
    stored=S.secret("home_skills:" + project_id if project_id else "home_skills")
    return stored if isinstance(stored,dict) else {}


def builtin_skills(project_id=None):
    disabled=S.secret("home_skills_disabled:" + project_id) if project_id else {}
    return {name: name not in disabled for name in SKILLS}


def presentation(raw,items):
    if not isinstance(raw,dict):raise S.Problem("应用样式无效")
    title,subtitle,theme=(raw.get(key) for key in ("title","subtitle","theme"))
    if (not isinstance(title,str) or not 1<=len(title.strip())<=120 or
            not isinstance(subtitle,str) or len(subtitle)>200 or theme not in ("light","dark")):
        raise S.Problem("应用标题、说明或主题无效")
    labels=raw.get("labels",{})
    valid={item["id"] for item in items}
    if not isinstance(labels,dict) or any(key not in valid or not isinstance(value,str) or
            not 1<=len(value.strip())<=120 for key,value in labels.items()):
        raise S.Problem("组件标题无效")
    charts=raw.get("charts",{})
    available={item["id"] for item in items if item["kind"] in ("bar","line")}
    if not isinstance(charts,dict) or not set(charts)<=available:
        raise S.Problem("图表样式只能用于柱状图与折线图")
    checked={}
    for key,item in charts.items():
        if not isinstance(item,dict):raise S.Problem("图表样式无效")
        color,show,limit=(item.get(field) for field in ("color","labels","limit"))
        if color not in ("#1677ff","#16876a","#7c3aed","#c45b2d") or type(show) is not bool or type(limit) is not int or not 1<=limit<=250:
            raise S.Problem("图表颜色、标签或显示行数无效")
        checked[key]={"color":color,"labels":show,"limit":limit}
    return {"title":title.strip(),"subtitle":subtitle.strip(),"theme":theme,"charts":checked,
            "labels":{key:value.strip() for key,value in labels.items()}}


def profiles():
    stored = S.secret("home_models")
    return stored if isinstance(stored, dict) else {}


def normalize_profile(body, previous):
    label, name, base = (body.get(key) for key in ("label", "model", "base_url"))
    token = body.get("api_key") or previous.get("api_key")
    if not all(isinstance(value, str) and value.strip() for value in (label, name, base, token)):
        raise S.Problem("需要填写标签、模型名、服务地址和密钥")
    if not base.startswith(("https://", "http://")):
        raise S.Problem("模型服务地址必须为 HTTP(S)")
    effort = body.get("effort_enabled", False)
    if type(effort) is not bool:
        raise S.Problem("推理档位开关无效")
    return {"label": label.strip()[:80], "model": name.strip()[:200],
            "base_url": base.strip(), "api_key": token, "effort_enabled": effort,
            "timeout_seconds": previous.get("timeout_seconds", 60)}
