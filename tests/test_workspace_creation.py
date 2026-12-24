import os
from fastapi.testclient import TestClient
from server import projects, storage
from server.app import app

def test_workspace_creation():
    with TestClient(app) as c:
        session=c.post("/api/auth/login",json={"name":"admin","password":os.environ["WREN_UI_ADMIN_PASSWORD"]}).json()
        c.headers["X-CSRF-Token"]=session["csrf"]
        get_projects=lambda: c.get("/api/projects").json()
        first=projects.ensure_default_project(projects.DEFAULT_ORGANIZATION)
        assert first["is_default"] and first["project_type"]=="agent"
        assert sum(p["id"]==first["id"] for p in get_projects())==1
        assert c.post("/api/organizations",json={"name":"Bad","timezone":"bad/invalid"}).status_code==400
        org=c.post("/api/organizations",json={"name":"Workspace flow","timezone":"Europe/London"}).json()
        default=org["default_project"]
        assert default["name"]=="Default Project" and default["timezone"]=="Europe/London"
        assert default["id"]!=first["id"] and default["organization_id"]==org["id"]
        for kind in ("agent","classic"):
            vals=dict(name="Example "+kind,project_type=kind,organization_id=org["id"],timezone="Asia/Shanghai",response_language="zh-CN")
            item=c.post("/api/projects",json=vals).json()
            result=c.get("/api/projects/"+item["id"]).json()
            assert all(result[key]==value for key,value in vals.items())
            assert not result["is_default"]
        n=len(get_projects())
        for bad in ({"project_type":"unknown"},{"response_language":"xx"},{"timezone":"bad/zone"},{"name":"   "}):
            assert c.post("/api/projects",json={**vals,**bad}).status_code==400
        assert len(get_projects())==n
    with TestClient(app):
        assert len(storage.objects("project"))==n
        assert projects.ensure_default_project(org)["id"]==default["id"]


def test_default_csv():
    import uuid
    with TestClient(app) as c:
        auth=c.post("/api/auth/login",json={"name":"admin","password":os.environ["WREN_UI_ADMIN_PASSWORD"]}).json()
        c.headers["X-CSRF-Token"]=auth["csrf"]
        org=c.post("/api/organizations",json={"name":"Default CSV"}).json()
        item=org["default_project"]
        base="/api/projects/"+item["id"]
        files=[]
        for name,content in [("customers",b"id,name\n1,A\n"),("orders",b"id,customer_id\n2,1\n"),("reviews",b"id,order_id\n3,2\n")]:
            token=uuid.uuid4().hex
            resp=c.put(base+"/setup/csv/"+token,params={"revision":item["draft_revision"]},
                       content=content,headers={"X-CSV-Name":name+".csv","Content-Type":"text/csv"})
            assert resp.status_code==200,resp.text
            files.append(token)
        result=c.post(base+"/setup/csv",json={"files":files,"base_revision":item["draft_revision"]})
        assert result.status_code==200,result.text
        detail=c.get(base).json()
        assert detail["setup_source"]=="csv" and len(detail["models"])==3
        assert detail["name"]=="Default Project" and detail["is_default"] and detail["project_type"]=="agent"
        assert projects.ensure_default_project(org)["id"]==item["id"]
