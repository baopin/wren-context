from server import analysis, comparison
from server.storage import Problem
import pytest


def table(rows):
    names = ["地区","渠道","金额($)","退货率(%)","样本数"]
    return dict(columns=[dict(name=n,type="string" if i<2 else "double") for i,n in enumerate(names)],
                rows=rows, presentation=dict(dimension="地区",series="渠道",measures=names[2:4]))


ROWS = [["甲","线上",20,0.003,20],["甲","线下",10,0.05,50],
        ["乙","线上",10,0.003,10],["乙","线下",10,0.1,100]]


def test_grouping():
    d = table(ROWS)
    facts,notes,signals = analysis.assess(d,"比较各地区")
    assert len(facts)==len(signals)==2 and not notes
    assert "各组相同" in facts[0] and "甲 相比 乙" in facts[0] and "$10.00" in facts[0]
    assert "0.047 个百分点" in facts[1] and "持平" in facts[1]
    assert d["matrix"] == {"dimensions":[0,1],"metrics":[2,3]}
    assert "甲" not in str(signals) and "线上" not in str(signals)


def test_expected_and_unknown():
    d = table(ROWS[:2])
    d["presentation"]["expected"]={"地区":["甲","乙"]}
    assert not analysis.assess(d,"比较甲与乙")[0] and d["incomplete"]
    d = table(ROWS[:2])
    d["submitted_sql"]="select city,channel,avg(price),avg(rate),count(*) from sales where city in ('甲','乙') group by city,channel"
    assert "乙" in analysis.assess(d,"比较")[1][0]


def test_sparse_and_duplicate():
    d=table(ROWS[:-1])
    facts,notes,_=analysis.assess(d,"比较")
    assert "乙 / 线下" in notes[0] and "线下 高" not in facts[0]
    d=table(ROWS+ROWS[:1])
    assert not analysis.assess(d,"比较")[0] and "matrix" not in d
    d=table(ROWS)
    d["truncated"]=True
    assert not analysis.assess(d,"比较")[0] and "matrix" not in d


def test_group_numeric():
    d=table([[2024,"甲",23,1,9],[2025,"甲",33,2,9]])
    d["columns"][0]["type"]="int32"
    d["presentation"].pop("dimension")
    d["submitted_sql"]="select yr,city,avg(price),avg(rate),count(*) from sales group by 1,2"
    assert analysis.assess(d,"比较")[0]
    assert d["matrix"]["dimensions"]==[0,1]


def test_card_contract():
    spec=dict(sample_dataset="credit-card",question="比较杂货店和百货商店各卡别的欺诈率")
    with pytest.raises(Problem):
        analysis.validate("select description from mcc_codes where description in ('Grocery Stores','Department Stores')",spec)
    data=dict(columns=[dict(name=n) for n in ["已标注笔数","交易笔数","欺诈笔数","欺诈率(%)","全量占比(%)"]],
              rows=[[0,15,0,None,0],[50,100,2,4,2]])
    comparison.check_counts(data,spec)
    data["rows"][0][3]=0
    with pytest.raises(Problem):
        comparison.check_counts(data,spec)
    data["rows"]=[[50,100,2,2,4]]
    with pytest.raises(Problem):
        comparison.check_counts(data,spec)


def test_late_group_and_year():
    d = table([[str(y),s,10 if y<4 or s=="A" else 12,0,1] for y in range(1,6) for s in ("A","B")])
    assert "4 中 B" in analysis.assess(d,"比较")[0][0]
    d = dict(submitted_sql="SELECT EXTRACT(YEAR FROM dt),city,count(*) FROM sales GROUP BY 1,2",
             matrix=dict(dimensions=[0,1]),columns=[dict(name="yr",type="int64"),
             dict(name="city",type="string"),dict(name="n",type="int64")])
    assert analysis.aggregate_only(d)
    d["submitted_sql"]="SELECT account_number,city,count(*) FROM sales GROUP BY 1,2"
    assert not analysis.aggregate_only(d)
