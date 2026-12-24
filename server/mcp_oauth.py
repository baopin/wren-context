"""Authorization code with PKCE for the local MCP resource."""
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from . import storage

TOKEN_LIFETIME=3600
REFRESH_LIFETIME=30*86400
SCOPE="mcp"
CHALLENGE=re.compile(r"[A-Za-z0-9_-]{43}")
VERIFIER=re.compile(r"[A-Za-z0-9._~-]{43,128}")


def loopback(host):
    if host=="localhost":
        return True
    try:return ipaddress.ip_address(host or "").is_loopback
    except ValueError:return False


def origin(request):
    configured=os.environ.get("WREN_MCP_PUBLIC_ORIGIN","").rstrip("/")
    if configured:
        parts=urlsplit(configured)
        if parts.scheme!="https" or not parts.hostname or parts.username or parts.password or parts.path or parts.query or parts.fragment:
            raise storage.Problem("MCP 对外地址必须为 HTTPS 来源地址",503)
        return configured
    if not loopback(request.url.hostname):
        raise storage.Problem("此 MCP 端点仅允许本机访问",403)
    return str(request.base_url).rstrip("/")


def resource(request):
    return origin(request)+"/api/mcp"


def _valid_redirect(uri):
    if not isinstance(uri,str) or not 1<=len(uri)<=2000 or any(char.isspace() or ord(char)<32 for char in uri) or "\\" in uri:
        return False
    try:
        parsed=urlsplit(uri)
        if not parsed.hostname or parsed.username or parsed.password or "#" in uri:
            return False
        _=parsed.port
        if {"code","state","error"} & parse_qs(parsed.query).keys():
            return False
    except ValueError:
        return False
    return parsed.scheme=="https" or (parsed.scheme=="http" and loopback(parsed.hostname))


def register(values):
    uris=values.get("redirect_uris")
    if (not isinstance(uris,list) or not 1<=len(uris)<=10 or not all(_valid_redirect(uri) for uri in uris)
        or values.get("token_endpoint_auth_method","none")!="none"
        or values.get("response_types",["code"])!=["code"]):
        raise storage.Problem("OAuth 客户端回调地址或认证方式无效")
    name=values.get("client_name")
    result={"client_id":secrets.token_hex(20),"redirect_uris":uris,"client_name":str(name or "MCP 客户端")[:100],
            "token_endpoint_auth_method":"none","grant_types":["authorization_code","refresh_token"],"response_types":["code"]}
    storage.put("mcp_oauth_client",{"id":result["client_id"],**result})
    return result


def request_details(values, audience):
    client_id=values.get("client_id")
    if not isinstance(client_id,str) or not re.fullmatch(r"[0-9a-f]{40}",client_id):
        raise storage.Problem("OAuth 客户端未注册")
    client=storage.get("mcp_oauth_client",client_id)
    redirect=values.get("redirect_uri")
    challenge=values.get("code_challenge")
    state=values.get("state","")
    if (redirect not in client["redirect_uris"] or not _valid_redirect(redirect)
        or values.get("response_type")!="code" or values.get("code_challenge_method")!="S256"
        or not isinstance(challenge,str) or not CHALLENGE.fullmatch(challenge)
        or values.get("resource",audience)!=audience or values.get("scope",SCOPE) not in ("",SCOPE)
        or not isinstance(state,str) or len(state)>2000):
        raise storage.Problem("OAuth 授权请求无效")
    return client


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def authorize(values,audience,actor,oid):
    client=request_details(values,audience)
    code=secrets.token_urlsafe(32)
    attributes={"id":_hash(code),"user_id":actor["id"],"organization_id":oid,"audience":audience,
                "client_id":client["client_id"],"redirect_uri":values["redirect_uri"],
                "challenge":values["code_challenge"],"expires":time.time()+300}
    storage.put("mcp_oauth_code",attributes,owner=actor["id"],project=oid)
    target=urlsplit(values["redirect_uri"])
    output={"code":code}
    if "state" in values:output["state"]=values["state"]
    query=(target.query+"&" if target.query else "")+urlencode(output)
    return urlunsplit(target._replace(query=query))


def exchange(values,audience):
    grant=values.get("grant_type")
    code_grant=grant=="authorization_code"
    if not code_grant and grant!="refresh_token":
        raise storage.Problem("不支持该 OAuth 授权类型",400,"unsupported_grant_type")
    raw=values.get("code" if code_grant else "refresh_token","")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}",raw):
        raise storage.Problem("OAuth 授权已失效",400,"invalid_grant")
    kind="mcp_oauth_code" if code_grant else "mcp_oauth_refresh"
    with storage.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        stored=conn.execute("SELECT data FROM objects WHERE kind=? AND id=?",(kind,_hash(raw))).fetchone()
        old=json.loads(stored["data"]) if stored else {}
        now=time.time()
        if (not old or old["expires"]<=now or old["audience"]!=audience or values.get("resource",audience)!=audience
            or old["client_id"]!=values.get("client_id")):
            raise storage.Problem("OAuth 授权已失效",400,"invalid_grant")
        if code_grant:
            verifier=values.get("code_verifier","")
            computed=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
            if (not VERIFIER.fullmatch(verifier) or not hmac.compare_digest(computed,old["challenge"])
                or old["redirect_uri"]!=values.get("redirect_uri")):
                raise storage.Problem("OAuth 授权验证失败",400,"invalid_grant")
        conn.execute("DELETE FROM objects WHERE kind=? AND id=?",(kind,old["id"]))
        attributes={key:old[key] for key in ("client_id","user_id","organization_id","audience")}
        access,refresh=secrets.token_urlsafe(32),secrets.token_urlsafe(32)
        for kind,raw,lifetime in (("mcp_oauth_access",access,TOKEN_LIFETIME),("mcp_oauth_refresh",refresh,REFRESH_LIFETIME)):
            key=_hash(raw)
            value={**attributes,"id":key,"expires":now+lifetime}
            conn.execute("INSERT INTO objects VALUES(?,?,?,?,?)",
                         (kind,key,old["user_id"],old["organization_id"],json.dumps(value)))
    return {"access_token":access,"token_type":"Bearer","expires_in":TOKEN_LIFETIME,"refresh_token":refresh,"scope":SCOPE}


def authenticate(header,audience):
    scheme,_,token=header.partition(" ")
    if scheme.lower()=="bearer" and re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
        try:credential=storage.get("mcp_oauth_access",_hash(token))
        except storage.Problem as error:
            if error.code!="not_found":raise
        else:
            if credential["expires"]>time.time() and credential["audience"]==audience:
                with storage.db() as conn:
                    account=conn.execute("SELECT id,name,role FROM users WHERE id=?",(credential["user_id"],)).fetchone()
                if account:
                    return dict(account),credential["organization_id"]
    raise storage.Problem("需要有效的 MCP OAuth 授权",401,"invalid_token")
