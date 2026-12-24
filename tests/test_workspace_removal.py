import os
import pytest
from fastapi.testclient import TestClient
from server.app import app
from server import storage as s, projects, project_reset, workspace_removal


def login(c,name,password):
    result=c.post("/api/auth/login",json=dict(name=name,password=password))
    assert result.status_code==200
    c.headers["X-CSRF-Token"]=result.json()["csrf"]
    return result.json()


def confirm(item):
    return dict(confirmation=item["name"],public_id=item["public_id"])


def test_workspace_removal(monkeypatch):
    with TestClient(app) as c:
        admin=login(c,"admin",os.environ["WREN_UI_ADMIN_PASSWORD"])
        org=c.post("/api/organizations",json={"name":"Temporary org for removal"}).json()
        oid=org["id"]
        first=org["default_project"]
        pid=first["id"]
        second=c.post("/api/projects",json=dict(name="Temp project",organization_id=oid)).json()
        other=c.post("/api/projects",json=dict(name="Unrelated project")).json()
        name="removal-fixture@example.invalid"
        password="Test-Membership-527"
        uid=c.post("/api/auth/users",json=dict(name=name,password=password,organization_id=oid)).json()["id"]
        root="/api/projects/"+pid
        base="/api/organizations/"+oid
        assert c.put(root+"/access-control/members/"+uid,json={"permission":"viewer"}).status_code==200
        with TestClient(app) as member:
            login(member,name,password)
            assert member.get(root).status_code==200
            assert member.request("DELETE",root,json=confirm(first)).status_code==403
            assert member.request("DELETE",base,json=confirm(org)).status_code==403
            assert member.post(base+"/leave",json=confirm(org)).status_code==200
            assert member.get(root).status_code==404
            assert oid not in [r["id"] for r in member.get("/api/organizations").json()]
        assert c.post(base+"/leave",json=confirm(org)).status_code==403
        assert c.request("DELETE",root,json={}).status_code==409
        assert c.request("DELETE",base,json=confirm(first)).status_code==409
        assert c.request("DELETE","/api/organizations/default",json=confirm(s.get("organization","default"))).status_code==409
        api_key=c.post(root+"/api-keys",json={"name":"obsolete"}).json()
        org_key=c.post(base+"/api-keys",json={"name":"old org key"}).json()
        s.put("run",dict(id="test-removal-run",status="queued"),project=second["id"])
        assert c.request("DELETE",base,json=confirm(org)).status_code==409
        assert c.get(root).status_code==200
        s.delete("run","test-removal-run")
        s.secret("conn:"+pid,{"marker":"temporary"})
        with monkeypatch.context() as patch:
            patch.setattr(project_reset,"_replace_project_secrets",lambda *args: (_ for _ in ()).throw(OSError("disk")))
            with pytest.raises(OSError):
                workspace_removal.remove(admin,confirm(first),pid=pid)
        project_reset.recover()
        assert c.get(root).status_code==200 and s.secret("conn:"+pid)["marker"]=="temporary"
        assert c.request("DELETE",root,json=confirm(first)).status_code==200
        assert c.get(root).status_code==404 and not s.secret("conn:"+pid)
        assert not projects.path_for(pid).parent.exists()
        assert not s.objects("project_api_key",project=pid)
        assert c.get("/api/projects/"+second["id"]).status_code==200
        assert c.request("DELETE",base,json=confirm(org)).status_code==200
        assert c.get("/api/projects/"+second["id"]).status_code==404
        assert not s.objects("organization_api_key",project=oid)
        assert c.get("/api/projects/"+other["id"]).status_code==200
        for key in (api_key,org_key):
            assert c.get("/api/projects",headers={"Authorization":"Bearer "+key["key"]}).status_code==401
