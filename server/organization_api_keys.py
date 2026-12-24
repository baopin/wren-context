"""Organization-scoped bearer credentials for the supported project API."""
import hashlib
import hmac
import json
import re
import secrets
import time

from . import projects, settings_data, storage

KIND="organization_api_key"
PROJECT_KIND="project_api_key"
TOKEN=re.compile(r"wctx_([0-9a-f]{24})_([A-Za-z0-9_-]{43})")


def _organization(oid):
    if not any(org["id"]==oid for org in projects.organization_records()):
        raise storage.Problem("组织不存在",404)


def _public(key):
    return {field:key.get(field) for field in ("id","name","masked_key","created_at","last_used_at","creator")}


def list_keys(oid):
    _organization(oid)
    return scoped_keys(oid,KIND)


def scoped_keys(scope_id, kind=PROJECT_KIND):
    return [_public(key) for key in sorted(storage.objects(kind,project=scope_id),
                                          key=lambda item:(item["created_at"],item["id"]),reverse=True)]


def create(oid, name, actor):
    _organization(oid)
    return create_scoped_key(oid,name,actor,KIND)


def create_scoped_key(scope_id, name, actor, kind=PROJECT_KIND):
    name=settings_data.bounded_text(name,80,"API 密钥名称",required=True)
    identifier=secrets.token_hex(12)
    token="wctx_"+identifier+"_"+secrets.token_urlsafe(32)
    scope="organization_id" if kind==KIND else "project_id"
    key={"id":identifier,scope:scope_id,"name":name,"digest":hashlib.sha256(token.encode()).hexdigest(),
         "masked_key":token[:9]+"…"+token[-4:],"created_at":time.time(),"last_used_at":None,"creator":actor["name"]}
    with storage.LOCK:
        storage.put(kind,key,owner=actor["id"],project=scope_id)
        storage.audit(actor["id"],"create_"+kind,scope_id+":"+identifier)
    return {**_public(key),"key":token}


def revoke(oid, identifier, actor):
    return revoke_scoped_key(oid,identifier,actor,KIND)


def revoke_scoped_key(scope_id, identifier, actor, kind=PROJECT_KIND):
    with storage.LOCK:
        key=storage.get(kind,identifier)
        scope="organization_id" if kind==KIND else "project_id"
        if key[scope]!=scope_id:
            raise storage.Problem("API 密钥不存在",404)
        storage.delete(kind,identifier)
        storage.audit(actor["id"],"revoke_"+kind,scope_id+":"+identifier)
    return {"ok":True}


def resolve_id(actor, kind, value):
    """Accept public numbers only for bearer calls. Access checks use canonical IDs."""
    if actor["role"] in ("project_api", "organization_api") and re.fullmatch(r"[1-9][0-9]{4}", str(value)):
        with storage.db() as conn:
            row=conn.execute("SELECT internal FROM workspace_ids WHERE kind=? AND number=?", (kind,str(value))).fetchone()
        if row:
            return row[0]
    return value


def authenticate(authorization):
    scheme, _, token=authorization.partition(" ")
    match=TOKEN.fullmatch(token) if scheme.lower()=="bearer" else None
    if match:
        for kind,scope,role in ((KIND,"organization_id","organization_api"),(PROJECT_KIND,"project_id","project_api")):
            try:
                key=storage.get(kind,match[1])
            except storage.Problem as error:
                if error.code!="not_found":raise
                continue
            if hmac.compare_digest(key["digest"],hashlib.sha256(token.encode()).hexdigest()):
                return {"id":"api-key:"+key["id"],"name":key["name"],"role":role,
                        scope:key[scope],"key_id":key["id"],"key_kind":kind}
    raise storage.Problem("API 密钥无效或已撤销",401,"invalid_api_key")


def record_use(identifier, kind=KIND):
    with storage.LOCK:
        try:
            key=storage.get(kind,identifier)
        except storage.Problem as error:
            if error.code!="not_found":raise
            return
        key["last_used_at"]=time.time()
        # Preserve the original creator stored in the object's owner column.
        with storage.db() as conn:
            conn.execute("UPDATE objects SET data=? WHERE kind=? AND id=?",
                         (json.dumps(key,ensure_ascii=False),kind,identifier))
