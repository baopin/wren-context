import time
import pytest
from server import first_checks, first_value, review, follow, storage as s

RULE=dict(direction="down",absolute=100,percent=15,minimum=5,ttl=300,cooldown=100,zero=False)
P=dict(id="lab-A",active_release_id="one",timezone="UTC",data_source="duckdb",connection_revision="c",members=["writer"])
U=dict(id="owner",role="admin")
C=dict(id="writer",role="analyst")


@pytest.fixture
def lab(monkeypatch):
    monkeypatch.setenv("WREN_REVIEW_LAB","1")
    monkeypatch.setenv("WREN_FIRST_VALUE","*")
    monkeypatch.setattr(review.projects,"access",lambda pid,u:P)
    monkeypatch.setattr(review,"compile_plan",lambda p,o:dict(scope="test",question="test",sql="select 1",kind=o["kind"]))
    s.delete(review.KIND,P["id"])
    yield lambda action,u=U,**b:review.dispatch(P,u,action,b)
    s.delete(review.KIND,P["id"])


def propose(lab,base=None,name="销售额"):
    return lab("propose",name=name,unit="元",reason="核对退款",options={"kind":"sum"},
               aliases=["实收"],base=base,release="one")["id"]


def test_definitions(lab):
    a=propose(lab)
    with pytest.raises(s.Problem):lab("preview",term="销售额")
    with pytest.raises(s.Problem):lab("approve",C,id=a)
    lab("approve",id=a)
    token=lab("preview",term="实收")["ticket"]
    b=propose(lab,a)
    assert lab("preview",term="实收")["plan"]["definition"]==a
    lab("approve",id=b,base=a)
    with pytest.raises(s.Problem):lab("run",ticket=token,term="实收")
    lab("rollback",id=a,base=b)
    assert lab("preview",term="销售额")["plan"]["definition"]==a
    with pytest.raises(s.Problem):lab("approve",id=propose(lab,name="另一项"))


def test_switch(lab,monkeypatch):
    a=propose(lab)
    lab("approve",id=a)
    monkeypatch.setitem(P,"connection_revision","other")
    with pytest.raises(s.Problem):lab("preview",term="实收")
    assert lab("state")["definitions"]==[]
    monkeypatch.delenv("WREN_REVIEW_LAB")
    with pytest.raises(s.Problem):lab("state")


def test_preview_only(lab):
    a=propose(lab)
    lab("approve",id=a)
    key=dict(role="project_api",project_id=P["id"],id="only")
    q=lab("preview",key,term="实收")
    assert q["status"]=="pending_approval"
    with pytest.raises(s.Problem):lab("run",key,ticket=q["ticket"],term="实收")


def test_metric_aggregation():
    data=dict(rows=[["A",3,3,2,"1.75"],["B",3,2,1,"2.50"]],columns=[{} for _ in range(5)])
    first_value.report(dict(kind="sum",axes=1,expected=[],scope="net"),data)
    assert "4.25" in data["analysis"]["facts"][0]
    assert "3 条" in data["analysis"]["notes"][0]


@pytest.mark.parametrize("previous,current,expected",[(1000,800,"hit"),(1000,865,"normal"),(400,310,"normal"),(0,1,"unconfirmed"),(3,2,"insufficient")])
def test_threshold(previous,current,expected):
    assert follow.evaluate(previous,current,RULE)==expected


def sample(t,n):
    return dict(id=str(t),created_at=t,result=dict(rows=[["X",1000,n,n-1000]],expires_at=t+600))


def test_correction():
    book={}
    plan=dict(kind="period",axes=1,watermark="2024-03-31",month="2024-03")
    def check(t,n,now,through="2024-03-31"):
        return follow.observe(book,"k","g",RULE,sample(t,n),plan,now,through)
    assert check(1,800,2)["status"]=="hit"
    assert len(check(1,800,3)["history"])==1
    assert check(2,980,4)["status"]=="resolved"
    assert len(book)==1 and len(book["k"]["history"])==2
    with pytest.raises(s.Problem):check(1,800,5)
    assert check(3,800,6,"2024-02-01")["status"]=="delayed"
    assert check(3,800,400)["status"]=="expired"


def test_replay():
    assert not follow.score(["a","a"],{"a":True})["passed"]
    out=follow.score(list(range(19))+[1,20],{i:i<20 for i in range(40)})
    assert out==dict(hits=19,missed=1,false=1,sufficient=True,passed=True)


def test_revoked(lab,monkeypatch):
    b=review.load(P)
    b["queue"]["j"]=dict(id="j",owner="nobody",grant={"role":"owner"},due=0,status="queued")
    monkeypatch.setattr(review,"checked_run",lambda *a:pytest.fail("no data may be read"))
    assert review.drain(P,b,time.time())=={"queries":0,"sent":0}
    assert b["queue"]["j"]["reason"]=="权限已变化"


def test_clean(lab):
    b=review.load(P)
    for k in ["shares","checks","actions","queue"]:
        b[k]["old"]=dict(run="gone")
    assert review.purge(P,b,time.time())["removed"]==4


def test_gap():
    assert follow.evidence_gap({"scope":"订单"},"访问量",["订单号"])["status"]=="insufficient"


def test_ambiguity():
    assert len(first_checks.ambiguity({"question":"分组的平均命中率是多少？"})[1])==3


def test_sweep_derived(lab):
    book=review.load(P)
    book["checks"]["expired"]=dict(run="deleted-id",current=92231)
    s.put(review.KIND,book,project=P["id"])
    s.sweep(force=True)
    assert not review.load(P)["checks"]


def test_reminder_maintenance(lab,monkeypatch):
    book=review.load(P)
    book["queue"]["revoked"]=dict(id="revoked",owner="gone",grant={"role":"owner"},due=0,status="queued")
    s.put(review.KIND,book,project=P["id"])
    original=s.get
    monkeypatch.setattr(s,"get",lambda kind,key:P if (kind,key)==("project",P["id"]) else original(kind,key))
    monkeypatch.setattr(review,"checked_run",lambda *a:pytest.fail("no result read after revoke"))
    for _ in range(2):
        review.tick(time.time())
    assert review.load(P)["queue"]["revoked"]["status"]=="cancelled"
    with s.db() as c:
        assert c.execute("SELECT COUNT(*) FROM audit WHERE target='revoked' AND action='review.reminder.cancelled.access'").fetchone()[0]==1


def test_org_retention(lab,monkeypatch):
    monkeypatch.setattr(s,"retention",lambda:dict(result_days=7))
    monkeypatch.setitem(P,"organization_id","qa-org")
    try:
        for bad in (0,True,1.5,8):
            with pytest.raises(s.Problem):
                lab("retention",days=bad)
        with pytest.raises(s.Problem):
            lab("retention",C,days=1)
        lab("retention",days=2)
        assert s.result_days(P)==2 and s.result_days(dict(organization_id="other"))==7
        monkeypatch.delenv("WREN_REVIEW_LAB")
        assert s.result_days(P)==7
    finally:
        s.delete("review_retention","qa-org")


def test_empty_feedback_and_expired_snapshot(lab):
    s.put("feedback",dict(id="empty-qa",created_at=time.time(),result=None),project=P["id"])
    s.put("feedback",dict(id="old-qa",created_at=time.time(),result=dict(rows=[[99]],expires_at=1)),project=P["id"])
    try:
        s.sweep(force=True)
        assert "result" not in s.get("feedback","old-qa")
    finally:
        for key in ("empty-qa","old-qa"):
            s.delete("feedback",key)


def test_real_timeout_and_glossary(tmp_path):
    import threading
    from http.server import BaseHTTPRequestHandler,HTTPServer
    from server import knowledge_retrieval as kr
    seen=[]
    class Slow(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(self.path)
            time.sleep(21)
    server=HTTPServer(("127.0.0.1",0),Slow)
    thread=threading.Thread(target=server.handle_request,daemon=True)
    thread.start()
    docs={"knowledge/rules/required.md":"保护原有规则","knowledge/glossary/terms.md":"别名：到访量 | visits",
          "knowledge/metrics/a.md":"visits per channel","knowledge/sql/other.md":"stock"}
    try:
        raw,selected,method=kr.select(tmp_path,"查看到访量",{},[],docs,
            dict(keyword_on_timeout=True,revision="test",model="slow",base_url="http://127.0.0.1:"+str(server.server_port)))
        assert method=="keyword_after_timeout" and seen==["/embeddings"]
        assert set(selected)==set(docs)-{"knowledge/sql/other.md"}
    finally:
        server.server_close()


def test_preview_mcp_and_http(monkeypatch):
    import os
    from test_organization_mcp import app,TestClient,sign_in,oauth_token,tool
    monkeypatch.setenv("WREN_REVIEW_LAB","1")
    monkeypatch.setenv("WREN_FIRST_VALUE","*")
    base="http://127.0.0.1"
    with TestClient(app,base_url=base) as admin:
        sign_in(admin,"admin",os.environ["WREN_UI_ADMIN_PASSWORD"])
        oid=admin.post("/api/organizations",json={"name":"Isolated review"}).json()["id"]
        uri="/api/organizations/"+oid+"/mcp"
        assert admin.patch(uri,json={"enabled":True,"default_exposed":True}).status_code==200
        p=admin.post("/api/projects",json={"name":"Isolated metric","organization_id":oid,"data_source":"postgres"}).json()
        path="/api/projects/"+p["id"]
        assert admin.post(path+"/setup/sample",json=dict(base_revision=p["draft_revision"],dataset="hotel-reviews")).status_code==200
        release=admin.get(path).json()["active_release_id"]
        meta=admin.get(path+"/explore",params={"release":release}).json()
        model=next(m for m in meta["detail"] if m["dims"])
        args=dict(name="数量",unit="条",reason="统计原始条数",release=release,
                  options=dict(model=model["name"],dimension=model["dims"][0]["name"],kind="count"))
        d=admin.post(path+"/review/propose",json=args).json()
        assert admin.post(path+"/review/approve",json={"id":d["id"]}).status_code==200
        expected=admin.post(path+"/review/preview",json={"term":"数量"}).json()
        credentials,_=oauth_token(admin,oid)
        client=TestClient(app,base_url=base,headers={"Authorization":"Bearer "+credentials["access_token"]})
        args={"projectId":p["id"],"term":"数量"}
        value=tool(client,"preview_metric",args)["structuredContent"]
        assert value=={"status":"pending_approval","plan":expected["plan"]}
        task=admin.post(path+"/review/run",json={"term":"数量","ticket":expected["ticket"]}).json()
        for _ in range(100):
            run=admin.get("/api/runs/"+task["id"]).json()
            if run["status"] in ("completed","failed"):
                break
            time.sleep(.2)
        assert run["status"]=="completed"
        via_mcp=tool(client,"get_run",{"projectId":p["id"],"runId":task["id"]})["structuredContent"]
        assert via_mcp["rows"]==run["result"]["rows"]
        assert via_mcp["columns"]==run["result"]["columns"]
        assert admin.patch(uri+"/projects/"+p["id"],json={"exposed":False}).status_code==200
        assert tool(client,"preview_metric",args)["isError"]
        client.close()


def test_paired():
    d={"rows":[["A",100,60,3,95,15],["B",40,0,0,0,None]],"columns":[{} for _ in range(6)]}
    plan=dict(kind="rate",axes=1,scope="A",expected=[],selection={"paired":"cost"},unit="元")
    first_value.report(plan,d)
    assert d["rows"][0][-3:]==[40,5,3] and d["rows"][1][-2] is None
    assert d["presentation"]["measures"]==["cost 均值（元）","已标注命中率 (%)"]
    d={"rows":[["A",1,1,1,2,0]],"columns":[{} for _ in range(6)]}
    with pytest.raises(s.Problem):
        first_value.report(plan,d)
