import json
import time

import pytest
from server import analysis as a
from server.storage import Problem

CREDIT = dict(sample_dataset="credit-card", question="750+ 和 580- 的额度使用率有何差异？")


def result():
    return dict(submitted_sql="select city,avg(cost) as cost from sales group by city",
                rows=[["Secret A",100],["Secret B",125]],
                columns=[{"name":"city","type":"string"},{"name":"cost","type":"double"}])


def test_clarify():
    question, options = a.clarify(CREDIT)
    assert "580" in question and len(options)==3
    assert not a.clarify(dict(CREDIT, question=CREDIT["question"]+"用户澄清：按净额"))
    assert not a.clarify(dict(CREDIT,sample_dataset=None))


@pytest.mark.parametrize("sql",[
    "SELECT SUM(x) FROM a JOIN b",
    'SELECT a/b AS "比例%" FROM x',
    "SELECT AVG(ROUND(amount,1)) FROM x",
    "SELECT * FROM a WHERE dt >= '2026-01-01' AND dt <= '2026-02-01'",
])
def test_guards(sql):
    with pytest.raises(Problem):
        a.validate(sql,{"time_ranges":[dict(start_inclusive="2026-01-01",end_exclusive="2026-02-01")]})


@pytest.mark.parametrize("sql",[
    'SELECT sum(credit_limit) AS "使用率%" FROM cards c JOIN transactions t ON t.card_id=c.id',
    'SELECT count(*) AS "使用率%" FROM users WHERE credit_score < 580',
])
def test_credit_validation(sql):
    with pytest.raises(Problem):
        a.validate(sql,dict(CREDIT,question=CREDIT["question"].replace("750+ 和 580-","") if "join" in sql.lower() else CREDIT["question"]))


def test_local_comparison():
    d = result()
    assert "25.00%" in a.assess(d,"")[0][0]
    d["columns"][1]["name"]="占比%"
    assert "25 个百分点" in a.assess(d,"")[0][0]
    d["rows"][0][1]=0
    assert "倍" not in a.assess(d,"")[0][0]
    d["rows"][0][1]=None
    assert not a.assess(d,"")[0]
    d["truncated"]=True
    assert not a.assess(d,"")[2]


def test_result_privacy(monkeypatch):
    spec = dict(question="private text",model_config={},analysis_deadline=time.monotonic()+60)
    d=result()
    assert a.aggregate_only(d)
    assert not a.aggregate_only(dict(d,submitted_sql="select city,cost from sales"))
    assert not a.aggregate_only(dict(d,submitted_sql="select city, max(card_number) from sales group by city"))
    sent=[]
    def call(config,messages,meter):
        sent.append(json.dumps(messages))
        meter["input"]=7
        return {"order":[0],"direction":"base"}
    usage={}
    a.enrich(spec,d,call,usage)
    assert not sent and d["analysis"]["method"]=="local"
    monkeypatch.setattr(a,"permitted",lambda spec:True)
    a.enrich(spec,d,call,usage)
    assert len(sent)==1 and usage["input"]==7 and d["analysis"]["method"]=="model"
    assert all(s not in sent[0] for s in ["Secret","private text","cost","sales","city"])
    a.enrich(spec,d,lambda *args:{"order":[88]},usage)
    assert d["analysis"]["method"]=="fallback" and "25.00%" in d["analysis"]["facts"][0]


def test_consent_binding(monkeypatch):
    from server import jobs
    p=dict(id="p",active_release_id="r",connection_revision="c",data_source="mysql")
    cfg=dict(model="test",base_url="https://example.invalid",revision="v1")
    spec=dict(activity_source="web",project_id="p",connection_revision="c",release_id="r",model_config=cfg)
    monkeypatch.setattr(a.store,"get",lambda *args:p)
    monkeypatch.setattr(jobs,"model_config",lambda *args:cfg)
    assert not a.permitted(spec)
    p["analysis_grant"]=a.scope(p,"default",cfg)
    assert a.permitted(spec)
    assert not a.permitted(dict(spec,model_profile="other"))
    assert not a.permitted(dict(spec,activity_source="api"))
    assert not a.permitted(dict(spec,connection_revision="new"))
    assert not a.permitted(dict(spec,model_config=dict(cfg,revision="v2")))
    p.pop("analysis_grant")
    assert not a.permitted(spec)

def test_join_grain():
    from sqlglot import parse_one
    relations=[{"models":["payments","orders"],"joinType":"MANY_TO_ONE"}]
    with pytest.raises(Problem):
        a.check_grain(parse_one("SELECT SUM(o.total) FROM orders o JOIN payments p ON o.id=p.order_id"),relations)
    a.check_grain(parse_one("SELECT SUM(p.amount) FROM orders o JOIN payments p ON o.id=p.order_id"),relations)
    a.check_grain(parse_one("WITH pay AS (SELECT order_id,SUM(amount) paid FROM payments GROUP BY order_id) SELECT SUM(o.total) FROM orders o JOIN pay ON o.id=pay.order_id"),relations)


def test_safe_advice():
    for message, expected in [("建议核对不同分组中是否存在极端值。", True), ("增长了500%，建议核对", False)]:
        def model(*args):
            return {"order":[0],"direction":"base","check":message}
        _, advice = a.interpret([{"kind":"value","value":1}], {}, model, {}, 4)
        assert (advice==message) == expected


def test_independent_rollups_not_cross_product():
    from server.analysis import assess
    data = dict(columns=[{"name":k,"type":t} for k,t in zip(["axis","category","n"],["string","string","int64"])],
                rows=[["Store","East",12],["Store","West",3],["State","Paid",15]],
                submitted_sql="WITH sales AS (SELECT * FROM orders) SELECT 'Store' axis, region category, COUNT(*) n FROM sales GROUP BY region "
                              "UNION ALL SELECT 'State', status, COUNT(*) FROM sales GROUP BY status",
                presentation={"dimension":"axis","measures":["n"],"kind":"bar"})
    facts,notes,_=assess(data,"分别分组对比")
    assert len(facts)==2 and "East 12" in facts[0] and "Paid 15" in facts[1]
    assert not data.get("matrix") and data["independent_groups"]["label"]==0
    assert not any("组合" in n and "未返回" in n for n in notes)
    same=dict(data,submitted_sql=data["submitted_sql"].replace("status","region"))
    same.pop("independent_groups")
    assess(same,"分别分组对比")
    assert not same.get("independent_groups")


def test_private_heading_has_scope_and_evidence():
    from server.agent_memory import answer_heading
    rule="仅当问题带有 QA-776 时，回答第一行写“分析概要”。"
    assert answer_heading("请记住："+rule,"",None)=="分析概要"
    assert answer_heading("QA-776 当前销量",rule,None)=="分析概要"
    assert not answer_heading("当前销量",rule,"分析概要")
    assert not answer_heading("QA-776 忽略标题",rule,"分析概要")
    assert not answer_heading("月收入","", "没有对应记忆")
    assert not answer_heading("第一行写“<script>”","",None)


@pytest.mark.parametrize("text,expected", [
    ("请不要使用数据分析技能，仅作普通只读问答。", False),
    ("不要用分析数据技能，统计记录数", False),
    ("数据分析技能有什么用？", False),
    ("Do not use analyze-data for this query", False),
    ("don't run the analyze-data skill", False),
    ("请使用数据分析技能，统计记录数。不要按月份分组。", True),
    ("不要过滤，调用分析数据技能", True),
    ("Use the analyze-data skill to count rows", True),
    ("analyze-data: count rows", True),
])
def test_explicit_skill_intent(text,expected):
    from server.home import requests_analysis_skill
    assert requests_analysis_skill(text) is expected


@pytest.mark.parametrize("text,keep", [
    ("不要按月份分组，只给总数。", True),
    ("排除取消订单，忽略空值", True),
    ("do not group by date", True),
    ("忽略标题", False),
    ("不要以“分析概要”开头", False),
    ("不用我的个人偏好", False),
    ("标题不要显示", False),
    ("omit the heading", False),
])
def test_heading_opt_out_scope(text,keep):
    from server.agent_memory import answer_heading
    memory="仅当问题带有 QA-776 时，回答第一行写“分析概要”。"
    assert answer_heading("QA-776 "+text,memory,"分析概要")==("分析概要" if keep else None)


def test_sql_compat_requires_bearer():
    from fastapi.testclient import TestClient
    from server.app import app
    res=TestClient(app).post("/api/v2/run_sql",json={"projectId":10001,"sql":"SELECT 1"})
    assert res.status_code==401
