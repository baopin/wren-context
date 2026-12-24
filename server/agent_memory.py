"""A private agent notebook for each authenticated project member."""
import json
import secrets

from .storage import db


def _read(connection, owner_id, project_id):
    row = connection.execute(
        "SELECT data FROM objects WHERE kind='agent_memory' AND id=? AND owner=? AND project=?",
        (owner_id + ":" + project_id, owner_id, project_id),
    ).fetchone()
    return json.loads(row["data"]) if row else {"content": "", "revision": ""}


def read(owner_id, project_id):
    with db() as connection:
        return _read(connection, owner_id, project_id)


def _write(connection, owner_id, project_id, content):
    record = {"id": owner_id + ":" + project_id, "content": content, "revision": secrets.token_hex(12)}
    connection.execute(
        "INSERT OR REPLACE INTO objects VALUES ('agent_memory',?,?,?,?)",
        (record["id"], owner_id, project_id, json.dumps(record, ensure_ascii=False)),
    )


def reset(owner_id, project_id):
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        _write(connection, owner_id, project_id, "")


def update(connection, owner_id, project_id, revision, content):
    current = _read(connection, owner_id, project_id)
    if current["revision"] != revision:
        return False
    if current["content"] != content:
        _write(connection, owner_id, project_id, content)
    return True


def answer_heading(question, memory, suggested):
    """Only display a short literal requested as a heading, never the raw notebook."""
    import re
    def safe(value):
        return isinstance(value, str) and bool(re.fullmatch(r"[^\W\d_][\w ·-]{0,29}", value)) and not re.search(r"\d|[_-].{12,}", value)
    pattern = r'(?:第一行|标题|开头|first line|heading)(?:请|写|为|用|是|使用|设为|[:：]|is|write|\s){0,12}[“"「‘]([^”"」’\n]{1,30})[”"」’]'
    # Scope opt-outs to presentation or memory. A query filter can also be negative.
    opt_out = r"(?:不要|不使用|不用|无需|不需要|不必|勿|别再|忽略|忘记|取消|去掉|禁用|跳过|\b(?:do not|don['’]t|ignore|forget|skip|without|omit|no)\b)"
    subject = r"(?:标题|第一行|首行|开头|偏好|记忆|惯例|个性化|格式|\b(?:heading|title|first line|preferences?|memory|format)\b)"
    clauses = re.split(r'[,，。；;！？!?\n]', question)
    if any(re.search(opt_out + r'.{0,28}?' + subject, part, re.I)
           or re.search(subject + r'\s*(?:请)?' + opt_out, part, re.I) for part in clauses):
        return None
    for current, source in ((True,question),(False,memory)):
        for line in source.splitlines():
            match = re.search(pattern,line,re.I)
            if not match or not safe(match[1]):
                continue
            if any(re.search(opt_out + r'.{0,18}?' + re.escape(match[1]), part, re.I) for part in clauses):
                continue
            trigger = re.search(r"(?:包含|带有|含有|含|出现|contains?)\s*[“「\"']?([^，,。；;”」\"'\n]{1,64}?)(?:[”」\"']?时[，,]|[”」\"'][，,])",line[:match.start()],re.I)
            if trigger and trigger[1].strip().casefold() not in question.casefold():
                continue
            if current or trigger or suggested == match[1]:
                return match[1]
    return None


def proposed_content(value, question):
    if not isinstance(value, dict):
        return None
    evidence, content = value.get("evidence"), value.get("markdown")
    if (not isinstance(evidence, str) or not evidence.strip() or evidence.strip() not in question
            or not isinstance(content, str) or len(content) > 5000 or "\x00" in content):
        return None
    return content.strip()
