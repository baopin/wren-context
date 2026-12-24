"""HTTP transport, OAuth discovery and organization settings for MCP."""
import json
import os
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse, Response

from . import mcp_oauth as oauth, organization_mcp as mcp, storage

router=APIRouter()


def _same_origin(req):
    canonical=oauth.origin(req)
    supplied=req.headers.get("origin")
    if supplied and supplied!=canonical:
        raise storage.Problem("MCP 来源地址无效",403)
    return canonical


@router.get("/api/organizations/{oid}/mcp")
def get_mcp_settings(req:Request,oid:str):
    storage.current(req,admin=True)
    return {**mcp.get_settings(oid),"public_origin":os.environ.get("WREN_MCP_PUBLIC_ORIGIN","").rstrip("/")}


@router.patch("/api/organizations/{oid}/mcp")
def save_mcp_settings(req:Request,oid:str,body:dict=Body(...)):
    return mcp.update_settings(oid,body,storage.current(req,admin=True,write=True))


@router.patch("/api/organizations/{oid}/mcp/projects/{pid}")
def save_mcp_project(req:Request,oid:str,pid:str,body:dict=Body(...)):
    return mcp.set_exposed(oid,pid,body.get("exposed"),storage.current(req,admin=True,write=True))


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/api/mcp")
def protected_metadata(req:Request):
    base=oauth.origin(req)
    return {"resource":base+"/api/mcp","authorization_servers":[base],"scopes_supported":[oauth.SCOPE],
            "bearer_methods_supported":["header"]}


@router.get("/.well-known/oauth-authorization-server")
def authorization_metadata(req:Request):
    base=oauth.origin(req)
    return {"issuer":base,"authorization_endpoint":base+"/mcp-authorize","token_endpoint":base+"/api/mcp-oauth/token",
            "registration_endpoint":base+"/api/mcp-oauth/register","code_challenge_methods_supported":["S256"],
            "response_types_supported":["code"],"grant_types_supported":["authorization_code","refresh_token"],
            "token_endpoint_auth_methods_supported":["none"],"scopes_supported":[oauth.SCOPE]}


@router.post("/api/mcp-oauth/register",status_code=201)
def register(req:Request,body:dict=Body(...)):
    _same_origin(req)
    return oauth.register(body)


@router.get("/api/mcp-oauth/request")
def authorization_request(req:Request):
    actor=storage.current(req)
    client=oauth.request_details(dict(req.query_params),oauth.resource(req))
    return {"client_name":client["client_name"],"redirect_host":urlsplit(req.query_params["redirect_uri"]).netloc,
            "organizations":mcp.available_organizations(actor)}


@router.post("/api/mcp-oauth/authorize")
def authorize(req:Request,body:dict=Body(...)):
    _same_origin(req)
    actor=storage.current(req,write=True)
    oid=body.get("organization_id")
    if not any(org["id"]==oid for org in mcp.available_organizations(actor)):
        raise storage.Problem("组织不存在、未启用 MCP 或不可访问",403)
    return JSONResponse({"redirect":oauth.authorize(body,oauth.resource(req),actor,oid)},
                        headers={"Cache-Control":"no-store"})


@router.post("/api/mcp-oauth/token")
async def token(req:Request):
    _same_origin(req)
    try:
        if req.headers.get("content-type","").split(";")[0]!="application/x-www-form-urlencoded":
            raise storage.Problem("需要表单编码",400,"invalid_request")
        raw=await req.body()
        if len(raw)>16000:
            raise storage.Problem("OAuth 请求过长",400,"invalid_request")
        form=parse_qs(raw.decode("utf-8"),max_num_fields=16,keep_blank_values=True)
        if any(len(items)!=1 for items in form.values()):
            raise storage.Problem("OAuth 参数重复",400,"invalid_request")
        payload=oauth.exchange({key:items[0] for key,items in form.items()},oauth.resource(req))
        return JSONResponse(payload,headers={"Cache-Control":"no-store","Pragma":"no-cache"})
    except (UnicodeError,ValueError):
        return JSONResponse({"error":"invalid_request"},status_code=400,headers={"Cache-Control":"no-store"})
    except storage.Problem as error:
        return JSONResponse({"error":error.code,"error_description":error.message},status_code=error.status,
                            headers={"Cache-Control":"no-store"})


def _challenge(req):
    base=oauth.origin(req)
    return JSONResponse({"error":"invalid_token"},status_code=401,
                        headers={"WWW-Authenticate":f'Bearer resource_metadata="{base}/.well-known/oauth-protected-resource/api/mcp", scope="{oauth.SCOPE}"',
                                 "Cache-Control":"no-store"})


def _rpc(identifier,result=None,*,error=None,status=200):
    payload={"jsonrpc":"2.0","id":identifier,**({"result":result} if error is None else {"error":error})}
    return JSONResponse(payload,status_code=status,headers={"Cache-Control":"no-store"})


@router.api_route("/api/mcp",methods=["GET","POST","DELETE"])
async def transport(req:Request):
    _same_origin(req)
    try:actor,oid=oauth.authenticate(req.headers.get("authorization",""),oauth.resource(req))
    except storage.Problem:return _challenge(req)
    if not mcp.preferences(oid)["enabled"]:
        raise storage.Problem("此组织尚未启用 MCP",403)
    if req.method!="POST":
        return Response(status_code=405,headers={"Allow":"POST"})
    edition=req.headers.get("mcp-protocol-version")
    if edition and edition not in mcp.VERSIONS:
        return _rpc(None,error={"code":-32600,"message":"Unsupported protocol version"},status=400)
    try:body=await req.json()
    except (UnicodeError,ValueError):
        return _rpc(None,error={"code":-32700,"message":"Parse error"},status=400)
    if (not isinstance(body,dict) or body.get("jsonrpc")!="2.0" or not isinstance(body.get("method"),str)
        or ("id" in body and type(body["id"]) not in (int,str))):
        return _rpc(None,error={"code":-32600,"message":"Invalid request"},status=400)
    method=body["method"]
    if "id" not in body:
        return Response(status_code=202)
    identifier=body["id"]
    params=body.get("params",{})
    if not isinstance(params,dict):
        return _rpc(identifier,error={"code":-32602,"message":"Invalid params"})
    if method=="initialize":
        requested=params.get("protocolVersion")
        return _rpc(identifier,{"protocolVersion":requested if requested in mcp.VERSIONS else mcp.VERSIONS[0],
                               "serverInfo":{"name":"Wren Context","version":"1.0.0"},"capabilities":{"tools":{}}})
    if method=="ping":
        return _rpc(identifier,{})
    if method=="tools/list":
        return _rpc(identifier,{"tools":mcp.tools()})
    if method=="tools/call":
        from starlette.concurrency import run_in_threadpool
        try:result=await run_in_threadpool(mcp.call_tool,params.get("name"),params.get("arguments",{}),actor,oid)
        except storage.Problem as error:
            return _rpc(identifier,{"isError":True,"content":[{"type":"text","text":error.message}]})
        return _rpc(identifier,{"content":[{"type":"text","text":json.dumps(result,ensure_ascii=False)}],
                               "structuredContent":result})
    return _rpc(identifier,error={"code":-32601,"message":"Method not found"})
