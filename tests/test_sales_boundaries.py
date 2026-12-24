import json
from decimal import Decimal
import duckdb
from server import projects as P,storage as S,runtime as R

def test_calendar_refunds_duplicates_nulls_and_empty():
    S.init()
    p=P.create("Calendar boundary","duckdb","test")
    pid=p["id"];P.configure(pid,{})
    folder=S.DATA/"projects"/pid/"database";folder.mkdir()
    rows=[
        (1,"同名","2026-01-31 15:59:59",Decimal("100"),Decimal("0"),"paid"),
        (2,"同名","2026-01-31 16:00:00",Decimal("100"),Decimal("100"),"paid"),
        (3,None,"2026-02-01 00:00:00",Decimal("70"),Decimal("0"),"unpaid"),
        (4,"乙","2026-02-28 16:00:00",Decimal("80"),Decimal("20"),"paid")]
    with duckdb.connect(str(folder/"calendar.duckdb")) as db:
        db.execute("CREATE TABLE orders(id BIGINT,name VARCHAR,placed TIMESTAMP,amount DECIMAL(18,2),refund DECIMAL(18,2),status VARCHAR)")
        db.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?)",rows)
    columns=[{"name":name,"type":typ} for name,typ in [("id","bigint"),("name","varchar"),("placed","timestamp"),("amount","decimal"),("refund","decimal"),("status","varchar")]]
    definition={"name":"Orders","table_reference":{"catalog":"calendar","schema":"main","table":"orders"},"columns":columns}
    P.save_yaml(P.path_for(pid)/"models/Orders/metadata.yml",definition)
    p=P.publish(pid,P.revision(pid),"test")
    root=P.path_for(pid,p["active_release_id"])
    def query(sql):return R.query(root,"duckdb",S.secret("conn:"+pid),sql)["rows"]
    # Shanghai's February starts at January 31 16:00 UTC.
    assert query("SELECT id FROM Orders WHERE placed >= TIMESTAMP '2026-01-31 16:00:00' AND placed < TIMESTAMP '2026-02-28 16:00:00' ORDER BY id")==[[2],[3]]
    assert query("SELECT id FROM Orders WHERE placed >= TIMESTAMP '2026-02-01 00:00:00' AND placed < TIMESTAMP '2026-03-01 00:00:00' ORDER BY id")==[[3],[4]]
    result=query("SELECT SUM(CASE WHEN status = 'paid' THEN amount-refund ELSE 0 END) FROM Orders")
    expected=sum(amount-refund for _,_,_,amount,refund,status in rows if status=="paid")
    assert Decimal(result[0][0])==expected==Decimal("160")
    assert query("SELECT COUNT(*) FROM Orders WHERE name = '同名'")==[[2]]
    assert query("SELECT COUNT(*) FROM Orders WHERE name IS NULL")==[[1]]
    assert query("SELECT id FROM Orders WHERE amount=refund")==[[2]]
    assert query("SELECT id FROM Orders WHERE id>100")==[]


def test_relative_month_and_day_boundaries():
    from datetime import datetime
    from server.calendar_scope import resolve_calendar
    timestamp=datetime.fromisoformat("2026-01-31T16:00:00+00:00").timestamp()
    as_of,windows=resolve_calendar("本月和上个月",timestamp,"Asia/Shanghai")
    assert as_of=="2026-02-01T00:00:00+08:00"
    assert windows==[
        {"term":"本月","start_inclusive":"2026-02-01T00:00:00+08:00","end_exclusive":"2026-03-01T00:00:00+08:00"},
        {"term":"上个月","start_inclusive":"2026-01-01T00:00:00+08:00","end_exclusive":"2026-02-01T00:00:00+08:00"},
    ]
    timestamp=datetime.fromisoformat("2026-03-08T16:00:00+00:00").timestamp()
    _,windows=resolve_calendar("今天",timestamp,"America/New_York")
    assert windows[0]["start_inclusive"]=="2026-03-08T00:00:00-05:00"
    assert windows[0]["end_exclusive"]=="2026-03-09T00:00:00-04:00"


def test_recent_days_preserves_exact_date_range():
 from datetime import datetime
 from server.calendar_scope import resolve_calendar
 timestamp=datetime.fromisoformat("2026-12-02T12:00:00+08:00").timestamp()
 _,ranges=resolve_calendar("最近 7 天",timestamp,"Asia/Shanghai")
 assert ranges[0]["start_inclusive"]=="2026-11-26T00:00:00+08:00"
 assert ranges[0]["end_exclusive"]=="2026-12-03T00:00:00+08:00"
