import base64
import hashlib
import os
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from server.app import app


def sign_in(client, name, password):
    auth=client.post("/api/auth/login",json={"name":name,"password":password})
    assert auth.status_code==200
    actor=auth.json()
    client.headers["X-CSRF-Token"]=actor["csrf"]
    return actor


def oauth_token(actor, oid, resource="http://127.0.0.1/api/mcp"):
    redirect="http://127.0.0.1:18951/callback"
    registered=actor.post("/api/mcp-oauth/register",json={"client_name":"MCP protocol fixture","redirect_uris":[redirect]})
    assert registered.status_code==201
    client_id=registered.json()["client_id"]
    verifier="K"*48
    challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    request={"client_id":client_id,"redirect_uri":redirect,"code_challenge":challenge,"code_challenge_method":"S256",
             "response_type":"code","state":"fixture-state","organization_id":oid,"resource":resource}
    assert actor.post("/api/mcp-oauth/authorize",json={**request,"redirect_uri":"https://example.invalid/other"}).status_code==400
    authorized=actor.post("/api/mcp-oauth/authorize",json=request)
    assert authorized.status_code==200,authorized.text
    parsed=parse_qs(urlsplit(authorized.json()["redirect"]).query)
    assert parsed["state"]==["fixture-state"]
    token_request={"grant_type":"authorization_code","client_id":client_id,"code":parsed["code"][0],
                   "redirect_uri":redirect,"code_verifier":verifier,"resource":resource}
    assert actor.post("/api/mcp-oauth/token",data={**token_request,"code_verifier":"Q"*48}).status_code==400
    token=actor.post("/api/mcp-oauth/token",data=token_request)
    assert token.status_code==200,token.text
    assert actor.post("/api/mcp-oauth/token",data=token_request).status_code==400
    return token.json(), client_id


def rpc(client, method, params=None):
    return client.post("/api/mcp",json={"jsonrpc":"2.0","id":1,"method":method,"params":params or {}})


def tool(client, name, arguments=None):
    return rpc(client,"tools/call",{"name":name,"arguments":arguments or {}}).json()["result"]


def test_mcp_oauth_visibility_and_defaults():
    base="http://127.0.0.1"
    with TestClient(app,base_url=base) as admin:
        sign_in(admin,"admin",os.environ["WREN_UI_ADMIN_PASSWORD"])
        created=admin.post("/api/organizations",json={"name":"MCP test organization"}).json()
        oid=created["id"]
        default_id=created["default_project"]["id"]
        other_oid=admin.post("/api/organizations",json={"name":"MCP different organization"}).json()["id"]
        uri="/api/organizations/"+oid+"/mcp"
        create=lambda name,org:admin.post("/api/projects",json={"name":name,"organization_id":org,"data_source":"duckdb"}).json()["id"]
        older=create("Original private project",oid)
        foreign=create("Foreign MCP project",other_oid)
        initial={p["id"]:p for p in admin.get(uri).json()["projects"]}
        assert set(initial)=={older,default_id}
        assert initial[older]=={"id":older,"name":"Original private project","data_source":"duckdb","exposed":False}
        assert initial[default_id]["name"]=="Default Project" and initial[default_id]["exposed"] is False
        assert admin.patch(uri,json={"enabled":True,"default_exposed":True}).status_code==200
        visible=create("New exposed project",oid)
        assert admin.patch(uri+"/projects/"+foreign,json={"exposed":True}).status_code==404
        assert {p["id"]:p["exposed"] for p in admin.get(uri).json()["projects"]}=={visible:True,older:False,default_id:False}
        meta=admin.get("/.well-known/oauth-protected-resource/api/mcp").json()
        assert meta["resource"]==base+"/api/mcp"
        assert "resource_metadata=" in rpc(admin,"initialize").headers["www-authenticate"]
        credentials,client_id=oauth_token(admin,oid)
        client=TestClient(app,base_url=base,headers={"Authorization":"Bearer "+credentials["access_token"]})
        assert rpc(client,"initialize",{"protocolVersion":"2025-11-25"}).json()["result"]["capabilities"]=={"tools":{}}
        assert {"list_projects","get_project_metadata","run_sql"} <= {tool["name"] for tool in rpc(client,"tools/list").json()["result"]["tools"]}
        assert client.post("/api/mcp",headers={"Origin":"https://example.invalid"},json={}).status_code==403
        assert [p["projectId"] for p in tool(client,"list_projects")["structuredContent"]["projects"]]==[visible]
        assert tool(client,"get_project_metadata",{"projectId":older})["isError"]
        assert tool(client,"get_project_metadata",{"projectId":foreign})["isError"]
        member_password="isolated-mcp-user-password"
        member_name="mcp-member@example.invalid"
        created_member=admin.post("/api/auth/users",json={"name":member_name,"password":member_password,"organization_id":oid})
        assert created_member.status_code==200
        assert admin.patch("/api/projects/"+older,json={"members":[created_member.json()["id"]]}).status_code==200
        assert admin.patch(uri+"/projects/"+older,json={"exposed":True}).status_code==200
        member=TestClient(app,base_url=base)
        sign_in(member,member_name,member_password)
        member_tokens,_=oauth_token(member,oid)
        member.headers["Authorization"]="Bearer "+member_tokens["access_token"]
        assert [p["projectId"] for p in tool(member,"list_projects")["structuredContent"]["projects"]]==[older]
        assert tool(member,"get_project_metadata",{"projectId":visible})["isError"]
        assert admin.patch(uri+"/projects/"+older,json={"exposed":False}).status_code==200
        member.close()
        assert admin.patch(uri+"/projects/"+visible,json={"exposed":False}).status_code==200
        assert not tool(client,"list_projects")["structuredContent"]["projects"]
        assert admin.patch(uri,json={"enabled":False}).status_code==200
        assert rpc(client,"tools/list").status_code==403
        refresh={"grant_type":"refresh_token","client_id":client_id,"refresh_token":credentials["refresh_token"]}
        assert admin.post("/api/mcp-oauth/token",data=refresh).status_code==200
        assert admin.post("/api/mcp-oauth/token",data=refresh).status_code==400
        client.close()
