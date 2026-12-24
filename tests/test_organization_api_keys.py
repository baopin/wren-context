import os

from fastapi.testclient import TestClient

from server.app import app
from server import storage


def test_org_api_key_is_scoped_masked_and_revocable():
    with TestClient(app) as admin:
        login=admin.post("/api/auth/login",json={
            "name":"admin","password":os.environ["WREN_UI_ADMIN_PASSWORD"],
        }).json()
        admin.headers["X-CSRF-Token"]=login["csrf"]
        create_org=lambda name:admin.post("/api/organizations",json={"name":name}).json()["id"]
        first=create_org("API key organization fixture")
        second=create_org("Other API key organization fixture")
        other=admin.post("/api/projects",json={"name":"Unrelated test project","organization_id":second}).json()
        endpoint=f"/api/organizations/{first}/api-keys"
        assert admin.get(endpoint).json()==[]
        created=admin.post(endpoint,json={"name":"Test API key"})
        assert created.status_code==200 and created.headers["cache-control"]=="no-store"
        key=created.json()
        raw=key["key"]
        stored=storage.get("organization_api_key",key["id"])
        assert raw not in str(stored)
        assert len(stored["digest"])==64
        assert "key" not in admin.get(endpoint).json()[0]
        assert admin.delete(f"/api/organizations/{second}/api-keys/{key['id']}").status_code==404

        api=TestClient(app,headers={"Authorization":"Bearer "+raw})
        initial=api.get("/api/projects").json()
        assert len(initial)==1 and initial[0]["organization_id"]==first
        assert initial[0]["is_default"] and initial[0]["name"]=="Default Project"
        assert api.get(f"/api/projects/{other['id']}/health").status_code==404
        assert api.post("/api/projects",json={"name":"Wrong organization","organization_id":second}).status_code==403
        created_project=api.post("/api/projects",json={"name":"API-created project"})
        assert created_project.status_code==200
        project=created_project.json()
        assert project["organization_id"]==first
        public="/api/projects/"+project["public_id"]
        assert api.get(public).json()["id"]==project["id"]
        assert api.get(public+"/health").status_code==200
        assert api.patch(public,json={"name":"Public ID test"}).status_code==200
        assert api.get("/api/projects/"+other["public_id"]+"/health").status_code==404
        org_number=storage.get("organization",first)["public_id"]
        assert api.post("/api/projects",json={"organization_id":org_number,"name":"Public org"}).status_code==200
        url="/api/projects/"+project["id"]
        assert api.patch(url,json={"name":"API-updated project"}).json()["name"]=="API-updated project"
        assert api.get(url+"/health").status_code==200
        assert api.get(url+"/lifecycle/releases").status_code==200
        assert api.patch(url,json={"archived":True}).status_code==403
        assert api.post(url+"/reset",json={}).status_code==401
        assert api.get(endpoint).status_code==401
        assert admin.get(endpoint).json()[0]["last_used_at"] is not None
        assert admin.delete(endpoint+"/"+key["id"]).status_code==200
        assert api.get(url).status_code==401
        assert admin.get(endpoint).json()==[]
        api.close()
