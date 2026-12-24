import json
import pytest
from server import exploration as ex
from server.storage import Problem


def model(name="signals"):
    return {"name":name,"primaryKey":"uid","columns":[
        {"name":"uid","type":"bigint"},{"name":"account_id","type":"integer"},
        {"name":"severity","type":"varchar"},{"name":"duration","type":"double"},
        {"name":"private_amount","type":"decimal","isHidden":True},
        {"name":"email","type":"varchar"},{"name":"password","type":"varchar"}]}


def make(tmp_path,manifest):
    (tmp_path/"target").mkdir(exist_ok=True)
    (tmp_path/"target/mdl.json").write_text(json.dumps(manifest))


def test_explore_unknown(tmp_path):
    make(tmp_path,{"models":[model()]})
    args=(str(tmp_path),"rev","release","duckdb")
    catalog=ex.explore(*args)
    assert catalog["metrics"]==1 and catalog["dims"]==1
    assert all(word not in str(catalog) for word in ["private_amount","email","password","利润","account_id"])
    assert set(c["kind"] for c in catalog["questions"])=={"对比","分布","质量","概览","待检查"}
    assert catalog is ex.explore(*args)
    make(tmp_path,{"models":[model("new_table")]})
    for key in [("changed","release"),("rev","changed")]:
        assert ex.explore(str(tmp_path),*key,"duckdb")["topics"][0]["name"]=="new_table"
    with pytest.raises(Problem):
        ex.explore(*args,"other")


def test_relationship_and_time(tmp_path):
    m=model()
    m["columns"].append({"name":"created_at","type":"timestamp"})
    manifest={"models":[m,model("accounts")]}
    make(tmp_path,manifest)
    def kinds(rev):
        return {q["kind"] for q in ex.explore(str(tmp_path),rev,"r","duckdb")["questions"]}
    assert "趋势" in kinds("a") and "关联" not in kinds("a")
    manifest["relationships"]=[dict(models=["signals","accounts"],joinType="MANY_TO_ONE",
                                    condition="signals.account_id = accounts.uid")]
    make(tmp_path,manifest)
    assert "关联" in kinds("b")
    manifest["relationships"][0]["condition"]="signals.account_id = accounts.private_amount"
    make(tmp_path,manifest)
    assert "关联" not in kinds("c")


def test_followup(tmp_path):
    make(tmp_path,{"models":[model()]})
    spec=dict(source="duckdb",root=str(tmp_path),release_id="test")
    d={"sql":"select avg(duration) from signals","rows":[[7]]}
    ex.next_steps(spec,d)
    assert "severity" in d["followups"][0]
    for flag in ["truncated","incomplete"]:
        sample=dict(d,**{flag:True})
        ex.next_steps(spec,sample)
        assert sample["followups"]!=d["followups"]


def test_no_identifier_means():
    m=model()
    m["columns"].extend(dict(name=k,type="BIGINT") for k in
        ("emp_no","geolocation_lng","score_base","customerId","工号","序号","latitude","account_number","object_reference"))
    models,_=ex.schema(dict(models=[m,model("account")],relationships=[dict(
        models=["signals","account"],condition="signals.object_reference = account.uid",joinType="MANY_TO_ONE")]))
    assert [c["name"] for c in models["signals"]["metrics"]]==["duration"]
