"""Persistent project/knowledge/dashboard lifecycle through authenticated APIs."""
import os
from fastapi.testclient import TestClient
from server.app import app

def test_project_knowledge_dashboard_lifecycle():
 with TestClient(app) as c:
  u=c.post('/api/auth/login',json={'name':'admin','password':os.environ['WREN_UI_ADMIN_PASSWORD']}).json();c.headers['X-CSRF-Token']=u['csrf']
  p=c.post('/api/projects',json={'name':'Management acceptance','data_source':'duckdb'}).json();pid=p['id']
  for category in ['rules','glossary','metrics','caveats','sql']:
   path=category+'/acceptance.md';content='# 测试\n<script>window.unwanted=true</script>'
   r=c.put(f'/api/projects/{pid}/knowledge',json={'path':path,'content':content,'base_revision':p['draft_revision']});assert r.status_code==200,r.text
   p=c.get('/api/projects/'+pid).json();assert any(k['path']==path and k['content']==content for k in p['knowledge'])
   r=c.put(f'/api/projects/{pid}/knowledge',json={'path':path,'content':'更新内容','base_revision':p['draft_revision']});assert r.status_code==200
   p=c.get('/api/projects/'+pid).json()
   r=c.put(f'/api/projects/{pid}/knowledge',json={'path':path,'delete':True,'base_revision':p['draft_revision']});assert r.status_code==200
   p=c.get('/api/projects/'+pid).json();assert not any(k['path']==path for k in p['knowledge'])
  b=c.post('/api/dashboards',json={'project_id':pid,'name':'验收看板'}).json()
  layout=[{'i':'card1','x':2,'y':3,'w':6,'h':9}];cards=[{'id':'card1','title':'总数','sql':'SELECT 1','release_id':'old'}]
  assert c.put('/api/dashboards/'+b['id'],json={'name':'新名称','cards':cards,'layout':layout}).status_code==200
  saved=c.get('/api/dashboards',params={'project_id':pid}).json()[0];assert saved['layout']==layout and saved['cards']==cards and saved['name']=='新名称'
  assert c.put('/api/dashboards/'+b['id'],json={'cards':[],'layout':[]}).status_code==200
  assert c.delete('/api/dashboards/'+b['id']).status_code==200
  assert c.get('/api/dashboards',params={'project_id':pid}).json()==[]
  assert c.patch('/api/projects/'+pid,json={'archived':True}).status_code==200
  assert not any(x['id']==pid for x in c.get('/api/projects').json())


def test_skill_zip_import_is_scoped_to_admin_and_requires_activation():
    from io import BytesIO
    from zipfile import ZipFile

    def archive(entries):
        output = BytesIO()
        with ZipFile(output, "w") as bundle:
            for path, text in entries.items():
                bundle.writestr(path, text)
        return output.getvalue()

    manifest = "---\nname: Skills fixture\ndescription: Search text\n---\n# Fixture instructions\n"
    valid = archive({"sample_review/SKILL.md": manifest, "sample_review/helper.txt": "unused"})
    import_route = "/api/settings/home-skills/import"
    with TestClient(app) as client:
        route = import_route + "?project_id=unknown-project"
        assert client.post(route, content=valid).status_code == 401
        auth = client.post("/api/auth/login", json={
            "name": "admin", "password": os.environ["WREN_UI_ADMIN_PASSWORD"],
        }).json()
        assert client.post(route, content=valid).status_code == 403
        client.headers["X-CSRF-Token"] = auth["csrf"]
        first = client.post("/api/projects", json={"name":"Skill project A","data_source":"duckdb"}).json()["id"]
        other = client.post("/api/projects", json={"name":"Skill project B","data_source":"duckdb"}).json()["id"]
        route = import_route + "?project_id=" + first
        skills = "/api/home/skills?project_id=" + first
        unrelated = "/api/home/skills?project_id=" + other
        for entries in ({"SKILL.md": manifest}, {"sample/../../SKILL.md": manifest},
                        {"sample/SKILL.md": manifest, "other/notes.txt": "other"}):
            assert client.post(route, content=archive(entries)).status_code == 400
        response = client.post(route, content=valid)
        assert response.status_code == 200
        imported = response.json()
        sid = "custom_sample_review"
        assert imported == {"id": sid, "label": "Skills fixture", "description": "Search text",
                            "content": "# Fixture instructions", "enabled": False, "ignored_files": 1}
        assert not any(item["id"] == sid for item in client.get(skills).json())
        assert client.post(route, content=valid).status_code == 409
        assert client.put("/api/settings/home-skills/" + sid + "?project_id=" + first, json={**imported, "enabled": True}).status_code == 200
        assert any(item["id"] == sid for item in client.get(skills).json())
        assert not any(item["id"] == sid for item in client.get(unrelated).json())
        assert not any(item["id"] == sid for item in client.get("/api/home/skills").json())
        switch = "/api/settings/home-skills/analyze-data?project_id=" + first
        assert client.patch(switch, json={"enabled":False}).json() == {"enabled":False}
        assert not any(item["id"] == "analyze-data" for item in client.get(skills).json())
        assert any(item["id"] == "analyze-data" for item in client.get(unrelated).json())
        assert client.patch(switch, json={"enabled":True}).json() == {"enabled":True}


def test_agent_skill_package_import_enforces_manifest_and_enables_in_project():
    from io import BytesIO
    from zipfile import ZIP_STORED, ZipFile

    def make_package(name, manifest, *, extra_path=None, extra_bytes=0):
        output = BytesIO()
        with ZipFile(output, "w", compression=ZIP_STORED) as archive:
            archive.writestr(f"{name}/SKILL.md", manifest)
            if extra_path:
                archive.writestr(extra_path, b"x" * extra_bytes)
        return output.getvalue()

    name = "regional-sales"
    manifest = f"---\nname: {name}\ndescription: Compare regions\n---\n# Compare sales by region\n"
    with TestClient(app) as client:
        auth = client.post("/api/auth/login", json={
            "name": "admin", "password": os.environ["WREN_UI_ADMIN_PASSWORD"],
        }).json()
        client.headers["X-CSRF-Token"] = auth["csrf"]
        project_id = client.post("/api/projects", json={"name":"Agent skill package A","data_source":"duckdb"}).json()["id"]
        other_id = client.post("/api/projects", json={"name":"Agent skill package B","data_source":"duckdb"}).json()["id"]
        route = f"/api/settings/home-skills/import?project_id={project_id}&package_format=true"
        invalid = [
            make_package("regional_sales", manifest.replace(name, "regional_sales")),
            make_package(name, manifest.replace("name: " + name, "name: mismatched")),
            make_package(name, manifest.replace("description: Compare regions", "description:")),
            make_package(name, "# Markdown without metadata"),
            make_package(name, manifest, extra_path="second-root/sample.txt"),
            make_package(name, manifest, extra_path=f"{name}/large.bin", extra_bytes=5*1024*1024),
        ]
        for raw in invalid:
            response = client.post(route, content=raw)
            assert response.status_code == 400, response.text
        raw = make_package(name, manifest, extra_path=f"{name}/notes.txt", extra_bytes=4*1024*1024)
        response = client.post(route, content=raw)
        assert response.status_code == 200, response.text
        assert response.json() == {"id":"custom_regional_sales","label":name,"description":"Compare regions",
                                   "content":"# Compare sales by region","enabled":True,"ignored_files":1}
        assert client.post(route, content=raw).status_code == 409
        for pid, visible in ((project_id, True), (other_id, False)):
            skills = client.get("/api/home/skills", params={"project_id":pid}).json()
            assert any(item["id"] == "custom_regional_sales" for item in skills) == visible



def test_delete_own_account_preserves_shared_projects():
    import time
    from server import project_access, storage

    with TestClient(app) as admin:
        owner = admin.post("/api/auth/login", json={
            "name":"admin","password":os.environ["WREN_UI_ADMIN_PASSWORD"],
        }).json()
        admin.headers["X-CSRF-Token"] = owner["csrf"]
        org = admin.post("/api/organizations",json={"name":"Deletion scope"}).json()["id"]
        password = "isolated-account-delete-password"
        viewer = admin.post("/api/auth/users",json={
            "name":"delete-fixture@example.invalid","password":password,"organization_id":org,
        }).json()
        uid = viewer["id"]
        project_access.add_org_account("default",uid)
        first = admin.post("/api/projects",json={"name":"Deletion first","data_source":"duckdb"}).json()["id"]
        second = admin.post("/api/projects",json={
            "name":"Deletion second","data_source":"duckdb","organization_id":org,
        }).json()["id"]
        group = admin.post(f"/api/organizations/{org}/groups",json={"name":"Deletion group","members":[uid]}).json()
        for pid in (first,second):
            result = admin.put(f"/api/projects/{pid}/access-control/members/{uid}",json={"permission":"viewer"})
            assert result.status_code == 200, result.text

        run_id = "a"*23+"9"
        directory = storage.DATA/"runs"/run_id
        directory.mkdir(parents=True)
        (directory/"worker.log").write_text("isolated fixture")
        storage.put("run",{"id":run_id,"status":"completed","created_at":time.time()},uid,first)
        storage.put("agent_memory",{"id":uid+":"+second,"content":"private"},uid,second)
        storage.put("mcp_oauth_access",{"id":"delete-token-fixture","expires":2**31},uid,org)
        storage.audit(uid,"web_login","")

        member, other_session = TestClient(app), TestClient(app)
        payload = {"name":viewer["name"],"password":password}
        auth = member.post("/api/auth/login",json=payload)
        assert auth.status_code == 200
        assert other_session.post("/api/auth/login",json=payload).status_code == 200
        path = "/api/auth/account"
        assert member.request("DELETE",path,json={"confirm":True}).status_code == 403
        member.headers["X-CSRF-Token"] = auth.json()["csrf"]
        assert member.request("DELETE",path,json={"confirm":False}).status_code == 400
        assert member.patch("/api/auth/profile",json={"first_name":"Fixture"}).status_code == 200
        response = member.request("DELETE",path,json={"confirm":True,"user_id":owner["id"]})
        assert response.status_code == 200, response.text
        assert "Max-Age=0" in response.headers["set-cookie"]
        assert member.get("/api/auth/me").status_code == 401
        assert other_session.get("/api/auth/me").status_code == 401
        assert member.post("/api/auth/login",json=payload).status_code == 401
        assert admin.get("/api/auth/me").status_code == 200
        for kind in ("run","agent_memory","mcp_oauth_access","user_profile"):
            assert not storage.objects(kind,owner=uid)
        assert not directory.exists()
        for pid in (first,second):
            record = admin.get(f"/api/projects/{pid}").json()
            assert uid not in record["members"] and uid not in record["member_roles"]
        assert uid not in storage.get("organization_group",group["id"])["members"]
        assert all(row["user_id"]!=uid for row in storage.objects("organization_member"))
        with storage.db() as conn:
            assert conn.execute("SELECT 1 FROM audit WHERE user_id=?",(uid,)).fetchone() is None
            admins = conn.execute("SELECT count(*) FROM users WHERE role='admin'").fetchone()[0]
        if admins==1:
            blocked = admin.request("DELETE",path,json={"confirm":True})
            assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "last_admin"
        member.close()
        other_session.close()
