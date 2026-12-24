import json
import time

import pytest

from server import first_value as f
from server.storage import Problem


def run(kind, rows, n=1, expected=(), truncated=False):
    plan=dict(axes=n,kind=kind,expected=expected,scope="test")
    data=dict(rows=rows,columns=[{} for _ in rows[0]],truncated=truncated)
    f.report(plan,data)
    return data


def test_an01():
    assert f.periods("2024-02","2024-02-29","UTC")==["2024-01-01","2024-02-01","2024-03-01"]
    for watermark in ("2024-02-05","",None,"2099-12-31"):
        with pytest.raises(Problem):
            f.periods("2024-02",watermark,"UTC")


def test_an02():
    data=run("period",[["A",500,340],["B",300,240],["C",200,220]])
    assert [r[-1] for r in data["rows"]]==[80,30,-10]
    assert "减少200" in data["analysis"]["facts"][0]
    assert run("period",[["A",1,1]])["rows"][0][-1] is None


def test_an03_ex03():
    data=run("mean",[["A",3,3,3,25],["B",2,2,2,50]])
    assert "不足" in data["analysis"]["notes"][0]
    assert "50" in data["analysis"]["facts"][0]
    assert "相同" in run("mean",[[str(i),1,1,1,5] for i in range(10)])["analysis"]["facts"][0]


def test_qa03_05():
    data=run("rate",[["A",100,60,3],["B",5,0,0]])
    assert data["rows"][0][-3:]==[40,5,3]
    assert data["rows"][1][-2] is None
    empty=run("mean",[["A",36,36,0,None]])
    assert "排除 36" in empty["analysis"]["notes"][0]
    assert not empty["analysis"]["facts"]


def test_aggregate_count_types():
    assert run("rate",[["A",100,"60","3.00"]])["rows"] == [["A",100,60,3,40,5,3]]
    assert run("period",[["A","500","340"]])["rows"][0][-2] == -160
    for bad in [None, -1, "1.5", "NaN"]:
        with pytest.raises(Problem):
            run("count",[["A",bad]])


def test_qa04():
    data=run("count",[[a,b,1] for a in "AB" for b in "123" if (a,b)!=("B","3")],2)
    assert data["incomplete"] and "('B', '3')" in data["analysis"]["notes"][0]
    assert not data["analysis"]["facts"]
    assert run("count",[["A",4]],expected=["C"])["incomplete"]
    assert run("count",[["A",4]],truncated=True)["incomplete"]


def test_qa01_ac01(monkeypatch,tmp_path):
    p=dict(id="p",data_source="duckdb",connection_revision="c",active_release_id="r")
    actor=dict(id="owner",role="admin")
    caps=dict(role="owner")
    plan=dict(sql="a")
    token=f.approval(actor,p,caps,plan)
    a=f.approval(actor,p,caps,plan,token)
    assert a==f.approval(actor,p,caps,plan,token)
    for other,project,rights,options,t in [
        (dict(actor,id="b"),p,caps,plan,token),(actor,dict(p,id="x"),caps,plan,token),
        (actor,dict(p,connection_revision="d"),caps,plan,token),
        (actor,p,dict(role="viewer"),plan,token),(actor,p,caps,dict(sql="changed"),token),
        (actor,p,caps,plan,dict(token,expires=1))]:
        with pytest.raises(Problem):
            f.approval(other,project,rights,options,t)
    monkeypatch.setattr(f,"DATA",tmp_path)
    monkeypatch.setenv("WREN_FIRST_VALUE","p")
    assert f.enabled(p) and not f.enabled(dict(p,id="x"))
    (tmp_path/"first-value.off").touch()
    assert not f.enabled(p)


def test_single_table_plans(tmp_path):
    p=dict(id="p",data_source="duckdb",connection_revision="c",active_release_id="r")
    (tmp_path/"target").mkdir()
    cols=[dict(name=k,type=t) for k,t in [('segment','varchar'),('cost','double'),('event_date','date'),('secret_token','varchar'),('res','varchar')]]
    (tmp_path/"target"/"mdl.json").write_text(json.dumps(dict(models=[dict(name='events',columns=cols)])))
    opts=dict(model="events",dimension="segment",metric="cost",kind="mean")
    with pytest.raises(Problem,match="时区"):
        f.make_plan(p,tmp_path,dict(opts,kind='period',time='event_date',month='2024-03',watermark='2024-03-31'))
    p['timezone']='UTC'
    for updates in [{},dict(kind='period',time='event_date',month='2024-03',watermark='2024-03-31'),
                    dict(kind='rate',flag='res',positive='yes',negative='no'),dict(kind="count")]:
        sql=f.make_plan(p,tmp_path,dict(opts,**updates))['sql']
        assert "SELECT" in sql and "JOIN" not in sql
    for changes in [dict(join='other'),dict(metric='secret_token'),dict(metric='unknown'),dict(dimension='bad'),dict(sql='X')]:
        with pytest.raises(Problem):
            f.make_plan(p,tmp_path,dict(opts,**changes))


def test_guard_rules_and_conflicts(tmp_path):
    from server import first_checks as checks
    import duckdb
    manifest=dict(models=[dict(name="purchases",columns=[
        dict(name="status",type="varchar"),dict(name="value",type="double",properties={"displayName":"销售额"}),
        dict(name="settled",type="double",properties={"displayName":"销售额"}),
        dict(name="secret_token",type="varchar"),dict(name="unavailable",type="varchar",isHidden=True)]),
        dict(name="extra",columns=[dict(name="status",type="varchar")])])
    (tmp_path/"target").mkdir()
    (tmp_path/"target"/"mdl.json").write_text(json.dumps(manifest))
    rules=tmp_path/"knowledge"/"rules"
    rules.mkdir(parents=True)
    (rules/"exclude.md").write_text("Exclude purchases.status = 'void'. SUM(CASE WHEN status <> 'void' THEN value END)")
    spec=dict(root=str(tmp_path),source="duckdb",release_id="r",question="销售额多少？")
    assert len(checks.ambiguity(spec)[1])==2
    assert checks.ambiguity(dict(spec,question="销售额多少？\n用户选择跳过澄清"))
    assert not checks.ambiguity(dict(spec,question="销售额多少？\n用户澄清：purchases.settled"))
    assert checks.ambiguity(dict(spec,question="销售额多少？\n用户澄清：都可以"))
    with pytest.raises(Problem,match=r"purchases\.status、extra\.status"):
        checks.guard_sql(spec,"SELECT a.status FROM purchases a JOIN extra b ON a.status=b.status")
    payload=checks.metadata(spec)
    assert "secret_token" not in payload and "unavailable" not in payload
    for sql in ["SELECT * FROM purchases","SELECT secret_token FROM purchases",
                "SELECT a.status FROM purchases a JOIN extra b ON a.status=b.status"]:
        with pytest.raises(Problem):
            checks.guard_sql(spec,sql)
    sql,rule=checks.guard_sql(spec,"SELECT status,AVG(value) FROM purchases GROUP BY status ORDER BY status")
    with duckdb.connect() as db:
        db.execute("CREATE TABLE purchases AS SELECT 'void' AS status, 8 AS value FROM range(36)")
        db.execute("INSERT INTO purchases VALUES ('ok',0),('ok',10)")
        assert db.execute(sql).fetchall()==[("ok",5,2,2),("void",None,36,0)]
        generated,_=checks.guard_sql(spec,'SELECT status,COUNT(*) AS n,COUNT(value) AS "有效收入样本数",AVG(value) FROM purchases GROUP BY status ORDER BY status')
        assert "有效收入样本数" not in generated
        assert db.execute(generated).fetchall()==[("ok",2,5,2,2),("void",36,None,36,0)]
    assert "void" in rule


def test_group_evidence():
    from server.first_checks import qualify
    data=dict(columns=[{"name":"城市"},{"name":"均值"},{"name":"记录数"}],rows=[["A",5,1],["ONLINE",5,1]],
              analysis=dict(notes=[],facts=["错误排名"]))
    qualify(data)
    assert data["incomplete"] and not data["analysis"]["facts"]
    assert "样本不足" in str(data["analysis"]["notes"])


def test_qa02_grain():
    from server.analysis import check_grain,parse_query
    from server.first_checks import guard_sql
    import duckdb
    with duckdb.connect() as db:
        db.execute("create table orders as select * from (values(1,100),(2,50)) t(id,amount)")
        db.execute("create table items as select * from (values(1),(1),(2)) t(order_id)")
        bad="SELECT SUM(o.amount) FROM orders o JOIN items i ON o.id=i.order_id"
        assert db.execute(bad).fetchone()[0]==250
        with pytest.raises(Problem):
            check_grain(parse_query(bad,"duckdb"),[dict(models=["orders","items"],joinType="ONE_TO_MANY")])
        assert db.execute("SELECT SUM(amount) FROM orders").fetchone()[0]==150


def test_followup_uses_only_authorized_identifiers(tmp_path):
    from server.first_checks import scoped_next
    (tmp_path/"target").mkdir()
    cols=[dict(name=k,type=t) for k,t in [('segment','varchar'),('cost','double')]]
    (tmp_path/"target"/"mdl.json").write_text(json.dumps(dict(models=[dict(name='events',columns=cols)])))
    spec=dict(root=str(tmp_path),release_id="r",source="duckdb")
    data=dict(sql="SELECT segment, ROUND(AVG(cost),2) FROM events GROUP BY segment",
              rows=[["private",25]],analysis=dict(notes=[]),followups=["沿用原分组"])
    scoped_next(spec,data)
    assert all(k in data["followups"][0] for k in ("events","segment","cost","非空"))
    assert "private" not in str(data["followups"])
    data["sql"]="SELECT segment,AVG(cost) FROM events WHERE segment='private' GROUP BY segment"
    scoped_next(spec,data)
    assert not data["followups"]
    data["sql"]="SELECT SUM(cost) FROM events"
    scoped_next(spec,data)
    assert "events 单表记录" in str(data["analysis"]["notes"])

def test_group_mean_denominators(tmp_path):
    import duckdb
    from server.first_checks import guard_sql
    (tmp_path/"target").mkdir()
    cols=[dict(name=k,type=t) for k,t in [('segment','varchar'),('cost','double')]]
    (tmp_path/"target"/"mdl.json").write_text(json.dumps(dict(models=[dict(name='events',columns=cols)])))
    spec=dict(root=str(tmp_path),release_id="r",source="duckdb")
    with duckdb.connect() as db:
        db.execute("CREATE TABLE events AS SELECT * FROM (VALUES ('A',1),('A',NULL),('A',5)) t(segment,cost)")
        for suffix in ["",",COUNT(*)",",COUNT(*),COUNT(cost)"]:
            sql,_=guard_sql(spec,"SELECT segment,ROUND(AVG(cost),2)"+suffix+" FROM events GROUP BY segment")
            assert db.execute(sql).fetchall()==[("A",3,3,2)]
