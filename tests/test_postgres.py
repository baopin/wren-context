import json,tempfile,os
from pathlib import Path
import psycopg,pytest
from server import runtime as R
@pytest.fixture(scope='module')
def pg():
 if os.getenv('WREN_TEST_DISPOSABLE_POSTGRES') != '1':
  pytest.skip('Requires an isolated disposable PostgreSQL. Run scripts/test-isolated.sh')
 conn={'host':'127.0.0.1','port':55438,'database':'postgres','user':'wren_test'}
 with psycopg.connect(host=conn["host"],port=55438,dbname="postgres",user="wren_test",autocommit=True) as db:
  db.execute('CREATE TABLE public.ui_orders(id BIGINT, amount NUMERIC(20,2), placed_at DATE, note TEXT)')
  db.execute("INSERT INTO public.ui_orders VALUES (9007199254740993,123456789012345678.91,'2026-01-01',NULL),(2,10.25,'2026-02-01','=FORMULA')")
 root=Path(tempfile.mkdtemp(prefix='wren-pg-'));(root/'target').mkdir()
 (root/'target/mdl.json').write_text(json.dumps({'catalog':'wren','schema':'public','models':[{'name':'Orders','tableReference':{'schema':'public','table':'ui_orders'},'columns':[{'name':'id','type':'bigint'},{'name':'amount','type':'decimal(20,2)'},{'name':'placed_at','type':'date'},{'name':'note','type':'varchar'}]}],'relationships':[],'views':[]}))
 return root,conn

def test_real_postgres_query_and_protection(pg):
 root,conn=pg;r=R.query(root,'postgres',conn,'SELECT id, amount, placed_at, note FROM Orders ORDER BY id DESC')
 assert r['rows'][0]==['9007199254740993','123456789012345678.91','2026-01-01',None]
 eng,_=R.engine(root,'postgres',conn)
 # Introspect the configured connector to verify database-enforced read-only and timeout.
 connector=eng._get_connector() if hasattr(eng,'_get_connector') else None
 assert connector.connection.execute("SHOW default_transaction_read_only").fetchone()[0]=="on"
 assert connector.connection.execute("SHOW statement_timeout").fetchone()[0]=="30s"
 eng.close()
 assert R.connection_test('postgres',conn)['ok']
 assert any(t['table']=='ui_orders' for t in R.discover('postgres',conn))
 for sql in ['DELETE FROM Orders','SELECT * FROM public.ui_orders','SELECT pg_sleep(60)']:
  with pytest.raises(Exception):R.query(root,'postgres',conn,sql)


def test_explicit_postgres_host_policy(monkeypatch):
 from server.runtime import check_postgres_target
 from server.storage import Problem
 monkeypatch.setenv("WREN_POSTGRES_HOSTS","db.example.test,127.0.0.1")
 assert check_postgres_target("DB.example.test.")=="DB.example.test."
 with pytest.raises(Problem) as denied:
  check_postgres_target("another.example.test")
 assert denied.value.status==403


def test_stop_reaches_active_postgres_statement(pg, monkeypatch):
 import time
 from server import jobs as J, projects as P, storage as S

 _, conn = pg
 if conn["host"].startswith("/"):
  monkeypatch.setenv("WREN_POSTGRES_SOCKET_DIRS", conn["host"])
 S.init()
 actor = {"id":"postgres-cancel-audit","role":"admin"}
 project = P.create("PostgreSQL cancellation fixture","postgres",actor["id"])
 pid = project["id"]
 P.configure(pid,conn)
 model = {"name":"Orders","table_reference":{"schema":"public","table":"ui_orders"},"columns":[{"name":"id","type":"bigint"}]}
 P.edit_entity(pid,"models","Orders",model,P.revision(pid))
 project = P.publish(pid,P.revision(pid),actor["id"])
 params = dict(host=conn["host"],port=conn["port"],dbname=conn["database"],user=conn["user"])
 with psycopg.connect(**params) as blocker, psycopg.connect(**params,autocommit=True) as observer:
  blocker.execute("LOCK TABLE public.ui_orders IN ACCESS EXCLUSIVE MODE")
  run = J.create_run(project,actor,{"mode":"query","sql":"SELECT id FROM Orders"})
  rid = run["id"]
  try:
   deadline = time.monotonic()+10
   while time.monotonic()<deadline:
    backend = observer.execute(
     "SELECT pid FROM pg_stat_activity WHERE wait_event_type = 'Lock' AND query LIKE %s",
     ("%ui_orders%",),
    ).fetchone()
    if backend:
     break
    time.sleep(.05)
   else:
    pytest.fail("the Wren backend did not begin waiting on the fixture lock")
   assert J.cancel(rid)["status"]=="cancelled"
   log = S.DATA/"runs"/rid/"worker.log"
   deadline = time.monotonic()+5
   while time.monotonic()<deadline:
    if "postgres_cancel_acknowledged" in log.read_text():
     break
    time.sleep(.05)
   else:
    pytest.fail("PostgreSQL did not acknowledge cancellation before the fixture lock was released")
   assert not observer.execute("SELECT 1 FROM pg_stat_activity WHERE pid=%s AND wait_event_type='Lock'",backend).fetchone()
  finally:
   blocker.rollback()
   J.cancel(rid)
