"""Versioned keyword index for published native knowledge files."""
import json
import re
from pathlib import Path
import yaml
from .storage import Problem, atomic

CONFIG="retrieval.yml"
INDEX="target/knowledge-index.json"
CONTEXT_LIMIT=100000
MODES={"auto","full","keyword"}
CATEGORIES={"rules","sql","glossary","metrics","caveats"}

def parse_config(data):
    if not isinstance(data,dict) or type(data.get("mode")) is not str or data["mode"] not in MODES:
        raise Problem("知识检索方式必须为 auto、full 或 keyword")
    fallback=data.get("allow_full_fallback",False)
    if type(fallback) is not bool:raise Problem("全文回退开关无效")
    return {"mode":data["mode"],"allow_full_fallback":fallback}

def settings(root):
    path=root/CONFIG
    if not path.is_file():return {"mode":"auto","allow_full_fallback":True}
    try:return parse_config(yaml.safe_load(path.read_text()))
    except yaml.YAMLError as exc:raise Problem("检索配置 YAML 无效") from exc

def keywords(text):
    chunks=re.findall(r"[a-z0-9_]+|[㐀-鿿]+",text.lower())
    tokens=set()
    for chunk in chunks:
        if chunk[0].isascii():tokens.add(chunk)
        elif len(chunk)==1:tokens.add(chunk)
        else:tokens.update(chunk[i:i+2] for i in range(len(chunk)-1))
    return tokens

def files(root):
    return {file.relative_to(root).as_posix():file.read_text() for file in sorted((root/"knowledge").rglob("*.md"))
            if file.is_file() and not file.is_symlink()
            and not any(part.startswith(".") for part in file.relative_to(root/"knowledge").parts)}

def index_for(documents):
    return {key:sorted(keywords(key+" "+text)) for key,text in documents.items()}

def build(root):
    config=settings(root)
    documents=files(root)
    try:atomic(root/INDEX,json.dumps(index_for(documents),ensure_ascii=False))
    except OSError:
        if not config["allow_full_fallback"] or sum(map(len,documents.values()))>CONTEXT_LIMIT:
            raise Problem("知识索引构建失败",409,"knowledge_index_failed")
        return {"state":"degraded","mode":config["mode"],"documents":len(documents)}
    return {"state":"ready","mode":config["mode"],"documents":len(documents)}

def rank(root,documents,question,allow_fallback):
    path=root/INDEX
    if not path.is_file():
        return index_for(documents),"keyword_legacy"
    try:
        index=json.loads(path.read_text())
        if not isinstance(index,dict) or index.keys()!=documents.keys() or any(
            not isinstance(values,list) or any(not isinstance(term,str) for term in values)
            for values in index.values()
        ):raise ValueError("index contents")
    except (ValueError,OSError):
        if allow_fallback:return None,"full_fallback"
        raise Problem("当前发布知识索引不可用",409,"knowledge_index_failed")
    return index,"keyword"

def search_terms(question,documents):
    """Expand a single hop of explicit aliases in authorized glossary documents."""
    terms=keywords(question)
    normalized=question.casefold()
    for path,body in documents.items():
        if not path.startswith("knowledge/glossary/"):
            continue
        for line in body.splitlines():
            match=re.fullmatch(r"\s*(?:别名|aliases)\s*[:：]\s*(.{1,400})",line,re.I)
            if not match:
                continue
            names=[s.strip().casefold() for s in match[1].split("|") if 2<=len(s.strip())<=60]
            if any(n in normalized for n in names):
                for name in names:
                    terms.update(keywords(name))
                if len(terms)>512:
                    return terms
    return terms


def select(root,question,manifest,rules,documents,embedding=None):
    config=settings(root)
    def payload(keys):
        return json.dumps({"manifest":manifest,"rules":rules,
            "knowledge":[{"source_ref":key,"text":documents[key]} for key in keys]},ensure_ascii=False)
    keys=list(documents)
    if embedding:
        from . import embeddings
        required=[key for key in keys if key.startswith("knowledge/rules/")]
        try:
            ranked=embeddings.rank(root,embedding,question,documents)
            return fit(payload,required,ranked,"embedding" if ranked else "no_candidates")
        except Problem as exc:
            # Opt in only at the trusted call site. Do not retry encoding, send
            # the full corpus or mask authorization/budget/protocol errors.
            if exc.code!="embedding_timeout" or not embedding.get("keyword_on_timeout"):
                raise
            index,_=rank(root,documents,question,False)
            terms=search_terms(question,documents)
            scores={k:len(terms.intersection(index[k])) for k in keys if k not in required}
            ranked=sorted((k for k in scores if scores[k]),key=lambda k:(-scores[k],k))
            return fit(payload,required,ranked,"keyword_after_timeout")
    raw=payload(keys)
    if config["mode"]=="full" or (config["mode"]=="auto" and len(raw)<=CONTEXT_LIMIT):
        if len(raw)<=CONTEXT_LIMIT:return raw,keys,"full"
        raise Problem("全文知识超过上下文预算，请调整检索方式或缩小项目",413,"context_budget")
    index,method=rank(root,documents,question,config["allow_full_fallback"])
    if index is None:
        if len(raw)<=CONTEXT_LIMIT:return raw,keys,method
        raise Problem("知识索引不可用且全文超过上下文预算",413,"context_budget")
    required=[key for key in keys if key.startswith("knowledge/rules/")]
    matching=search_terms(question,documents)
    scores={key:len(matching.intersection(index[key])) for key in keys if key not in required}
    ranked=sorted((key for key in scores if scores[key]),key=lambda key:(-scores[key],key))
    return fit(payload,required,ranked,method)

def fit(payload,required,ranked,method):
    selected=required[:]
    raw=payload(selected)
    if len(raw)>CONTEXT_LIMIT:
        raise Problem("语义模型和必选业务规则超过上下文预算",413,"context_budget")
    for key in ranked[:20]:
        candidate=payload([*selected,key])
        if len(candidate)<=CONTEXT_LIMIT:
            selected.append(key)
            raw=candidate
    return raw,selected,method
