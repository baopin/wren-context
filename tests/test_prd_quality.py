"""PRD cross-source invariants. The fixtures here are development tests, not EV01."""
import pytest
from server import first_value as fv, first_checks, embeddings, knowledge_retrieval as k, storage
def run(kind,rows,truncated=False):
    data=dict(rows=rows,columns=[{} for _ in rows[0]],truncated=truncated)
    fv.report(dict(kind=kind,axes=1,scope="dev",expected=[]),data)
    return data


def test_an04():
    data=run("rate",[["A",2,2,1],["B",98,98,9],["C",8,0,0]])
    facts=" ".join(data["analysis"]["facts"])
    assert "10.00%" in facts and "29.59%" in facts and "10/100" in facts
    assert "10/108" in facts and "未知 8" in facts
    assert data["rows"][2][-2] is None
    missing=run("rate",[["A",2,0,0]])
    assert "不可计算" in "".join(missing["analysis"]["notes"])
    assert "合并命中率" not in "".join(missing["analysis"]["facts"])


@pytest.mark.parametrize("kind,row",[("rate",["X",3,4,1]),("rate",["A",10,2,3]),
    ("mean",["B",3,2,3,1]),("mean",["C",3,2,0,2]),("mean",["D",3,2,2,None])])
def test_bad_denominator(kind,row):
    with pytest.raises(storage.Problem):
        run(kind,[row])


def test_sample_rollout(monkeypatch,tmp_path):
    monkeypatch.setenv("WREN_FIRST_VALUE","sample:abc")
    monkeypatch.setattr(fv,"DATA",tmp_path)
    assert fv.enabled(dict(id="abc",sample_dataset="test"))
    assert not fv.enabled(dict(id="abc"))
    assert not fv.enabled(dict(id="other",sample_dataset="test"))


def test_scope_and_exclusions():
    d=run("mean",[["A",5,5,4,25],["B",7,7,7,40],["C",3,2,0,None]])
    assert not d["analysis"]["facts"]
    d=run("rate",[["A",2,2,1],["B",98,98,9]],truncated=True)
    assert not d["analysis"]["facts"] and "presentation" not in d
    d.update(answer="global",matrix={},followups=["bad"])
    first_checks.limit_scope(d,"duckdb")
    assert d["incomplete"] and not any(x in d for x in ("answer","matrix","followups"))
    d=dict(sql="SELECT region, sum(sales) FROM sales GROUP BY region LIMIT 10",
           analysis=dict(notes=[],facts=["A"]))
    first_checks.limit_scope(d,"duckdb")
    assert d["limited_scope"] and "在返回范围内" in d["analysis"]["facts"][0]
    full=dict(sql="SELECT 'LIMIT 10'")
    first_checks.limit_scope(full,"duckdb")
    assert not full.get("limited_scope")


def test_preserve_specific_guidance():
    data=dict(sql="select * from t limit 10", columns=[dict(name=s) for s in ["维度","记录数","均值"]],
              rows=[["A",130,2],["Unknown",2,0]],
              analysis=dict(notes=[],facts=["Unknown 最低。"]))
    first_checks.qualify(data)
    first_checks.limit_scope(data,"duckdb")
    assert data["limited_scope"] and not data["analysis"]["facts"]
    assert "扩大样本" in data["analysis"]["direction"]


def test_timeout_policy(tmp_path,monkeypatch):
    calls=[]
    def fail(*args):
        calls.append(True)
        raise storage.Problem("timeout",504,"embedding_timeout")
    monkeypatch.setattr(embeddings,"rank",fail)
    docs={"knowledge/rules/required.md":"mandatory","knowledge/glossary/orders.md":"sales revenue","knowledge/sql/no.md":"unrelated"}
    with pytest.raises(storage.Problem):
        k.select(tmp_path,"revenue",{},[],docs,{"revision":"t"})
    raw,keys,method=k.select(tmp_path,"revenue",{},[],docs,{"revision":"t","keyword_on_timeout":True})
    assert "mandatory" in raw and "sales revenue" in raw and "unrelated" not in raw
    assert method=="keyword_after_timeout" and len(calls)==2
    monkeypatch.setattr(k,"CONTEXT_LIMIT",5)
    with pytest.raises(storage.Problem):
        k.select(tmp_path,"revenue",{},[],docs,{"revision":"t","keyword_on_timeout":True})
