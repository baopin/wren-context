import os
import re

from fastapi.testclient import TestClient
from server.app import app
from server import storage, projects


def test_workspace_identity():
    with TestClient(app) as client:
        auth=client.post("/api/auth/login",json={"name":"admin","password":os.environ["WREN_UI_ADMIN_PASSWORD"]}).json()
        client.headers["X-CSRF-Token"]=auth["csrf"]
        org=client.post("/api/organizations",json={"name":"ID organization"}).json()
        p=org["default_project"]
        extra=client.post("/api/projects",json={"organization_id":org["id"],"name":"Second"}).json()
        po="/api/projects/"+p["id"]
        oo="/api/organizations/"+org["id"]
        numbers=[o["public_id"] for o in client.get("/api/organizations").json()+client.get("/api/projects").json()]
        assert all(re.fullmatch("[1-9][0-9]{4}",n) for n in numbers)
        assert len(numbers)==len(set(numbers))
        assert client.post("/api/projects",json={"name":" default project ", "organization_id":org["id"]}).status_code==409
        assert client.patch(po,json={"name":"Second"}).status_code==409
        for item,url in [(p,po),(org,oo)]:
            for key in ("public_id","id"):
                assert client.patch(url,json={key:"12345"}).status_code==400
            saved=client.patch(url,json={"name":"Renamed "+item["name"]}).json()
            assert saved["id"]==item["id"] and saved["public_id"]==item["public_id"]
            assert saved["name"]=="Renamed "+item["name"]
        # Reproduce records created before public IDs were added.
        with storage.db() as db:
            for kind,item in (("project",extra),("organization",org)):
                db.execute("DELETE FROM workspace_ids WHERE kind=? AND internal=?", (kind,item["id"]))
                db.execute("UPDATE objects SET data=json_remove(data,'$.public_id') WHERE kind=? AND id=?", (kind,item["id"]))
    with TestClient(app):
        ids={(kind,x["id"]):x["public_id"] for kind in ("organization","project") for x in storage.objects(kind)}
        assert ids["project",p["id"]]==p["public_id"]
        assert len(set(ids.values()))==len(ids)
        assert storage.get("project",extra["id"])["name"]=="Second"
        assert storage.get("organization",org["id"])["name"]=="Renamed ID organization"
        assert projects.ensure_default_project(org)["id"]==p["id"]
        projects.initialize_workspace_ids()
        assert all(storage.get(kind,key)["public_id"]==value for (kind,key),value in ids.items())
