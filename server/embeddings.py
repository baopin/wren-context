"""OpenAI-compatible document embeddings. Cache only vectors within the project."""
import hashlib
import json
import math
from urllib.parse import urlsplit

import httpx

from . import storage as S

BATCH = 16
CHUNK = 480
MAX_CHUNKS = 512


def profiles():
    return S.secret("embedding_models")


def config(profile):
    item = profiles().get(profile) if isinstance(profile, str) else None
    if not item:
        raise S.Problem("Embedding 模型不可用，请重新选择")
    return item


def normalize(body, old):
    fields = {}
    for key, size in (("label", 80), ("model", 200), ("base_url", 2048)):
        value = body.get(key)
        if not isinstance(value, str) or not 0 < len(value.strip()) <= size:
            raise S.Problem("请填写有效的显示名称、模型名和 API 基础地址")
        fields[key] = value.strip()
    base = fields["base_url"] = fields["base_url"].rstrip("/")
    try:
        url = urlsplit(base)
        valid = (url.scheme in ("http", "https") and url.hostname and url.port != 0
                 and url.username is None and not url.query and not url.fragment
                 and not base.endswith(("/embeddings", "/chat/completions")))
    except ValueError:
        valid = False
    if not valid:
        raise S.Problem("请填写 HTTP(S) 基础地址，不包含密钥或 /embeddings")
    key = body.get("api_key") or ""
    if not isinstance(key, str) or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise S.Problem("API Key 格式无效")
    if not key and old.get("api_key") and base != old.get("base_url"):
        raise S.Problem("更换服务地址时请重新填写密钥，或新增独立配置")
    return dict(fields, api_key=key or old.get("api_key", ""))


def unit(vector):
    if not isinstance(vector, list) or not 1 <= len(vector) <= 16384:
        raise ValueError()
    if not all(type(v) in (int, float) and math.isfinite(v) for v in vector):
        raise ValueError()
    norm = math.hypot(*vector)
    if not norm or not math.isfinite(norm):
        raise ValueError()
    return [v / norm for v in vector]


def encode(settings, texts):
    headers = {}
    if settings.get("api_key"):
        headers["Authorization"] = "Bearer " + settings["api_key"]
    vectors = []
    try:
        with httpx.Client(timeout=20, trust_env=False, follow_redirects=False) as client:
            for i in range(0, len(texts), BATCH):
                batch = texts[i:i+BATCH]
                response = client.post(settings["base_url"] + "/embeddings", headers=headers,
                                       json={"model": settings["model"], "input": batch})
                if response.status_code != 200:
                    raise S.Problem(f"Embedding 请求失败（HTTP {response.status_code}）", 502, "embedding_http")
                rows = response.json()["data"]
                if not isinstance(rows, list) or len(rows) != len(batch):
                    raise ValueError()
                ordered = [None] * len(batch)
                for row in rows:
                    pos = row["index"]
                    if type(pos) is not int or not 0 <= pos < len(batch) or ordered[pos] is not None:
                        raise ValueError()
                    ordered[pos] = unit(row["embedding"])
                vectors.extend(ordered)
        if len({len(v) for v in vectors}) != 1:
            raise ValueError()
    except httpx.TimeoutException as exc:
        raise S.Problem("Embedding 服务超时", 504, "embedding_timeout") from exc
    except httpx.HTTPError as exc:
        raise S.Problem("Embedding 服务连接失败，请检查配置", 502, "embedding_connection") from exc
    except (TypeError, KeyError, ValueError, OverflowError, IndexError) as exc:
        raise S.Problem("Embedding 返回的向量格式或维度无效", 502, "embedding_protocol") from exc
    return vectors


def rank(root, settings, question, documents):
    # Rules are mandatory and never need ranking.
    chunks = []
    for key, text in documents.items():
        if key.startswith("knowledge/rules/"):
            continue
        for start in range(0, len(text), CHUNK):
            part = text[start:start + CHUNK].strip()
            if part:
                chunks.append((key, part))
            if len(chunks) > MAX_CHUNKS:
                raise S.Problem("候选知识超过向量检索上限，请缩小知识范围", 413, "embedding_budget")
    if not chunks:
        return []
    fingerprint = hashlib.sha256(json.dumps([root.name, settings["revision"], settings.get("access_digest"), chunks], ensure_ascii=False).encode()).hexdigest()
    cache = root.parents[1] / "embedding-cache" / (fingerprint + ".json")
    # Only published project roots have a private, persistent cache.
    published = root.parent.name == "releases"
    vectors = None
    if published and cache.is_file():
        try:
            vectors = [unit(v) for v in json.loads(cache.read_text())]
            if len(vectors) != len(chunks) or len({len(v) for v in vectors}) != 1:
                vectors = None
        except (OSError, TypeError, ValueError, OverflowError):
            vectors = None
    if vectors is None:
        vectors = encode(settings, [text for _, text in chunks])
        if published:
            try:
                S.atomic(cache, json.dumps(vectors, separators=(",", ":")))
            except OSError:
                pass
    # Query vectors are never persisted.
    parts = [question[i:i+CHUNK] for i in range(0, len(question), CHUNK)]
    queries = encode(settings, parts)
    if len(queries[0]) != len(vectors[0]):
        raise S.Problem("问题与知识向量维度不一致，请重新保存模型配置", 502, "embedding_dimension")
    scores = {}
    for (key, _), vector in zip(chunks, vectors):
        score = max(math.fsum(a*b for a, b in zip(query, vector)) for query in queries)
        scores[key] = max(scores.get(key, -1), score)
    return sorted(scores, key=lambda key: (-scores[key], key))[:5]
