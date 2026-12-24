"""Integration against the pinned Wren source and a real local DuckDB file."""
import os,tempfile,json,time,zipfile,io
from pathlib import Path
import pytest,duckdb
from fastapi.testclient import TestClient
from server.app import app
from server import storage as S,projects as P,runtime as R

@pytest.fixture(scope='module')
def setup():
 with TestClient(app) as c:
  u=c.post('/api/auth/login',json={'name':'admin','password':os.environ['WREN_UI_ADMIN_PASSWORD']}).json();c.headers['X-CSRF-Token']=u['csrf']
  p=c.post('/api/projects',json={'name':'Integration','data_source':'duckdb'}).json();pid=p['id']
  c.put(f'/api/projects/{pid}/connection',json={})
  d=S.DATA/'projects'/pid/'database';d.mkdir()
  with duckdb.connect(str(d/'fixture.duckdb')) as db:
   db.execute('CREATE TABLE orders(id BIGINT, amount DECIMAL(20,2), status VARCHAR)')
   db.execute("INSERT INTO orders VALUES (9007199254740993,123456789012345678.91,'paid'),(2,10.25,'cancelled')")
  definition={'name':'Orders','table_reference':{'catalog':'fixture','schema':'main','table':'orders'},'primary_key':'id','columns':[{'name':'id','type':'bigint'},{'name':'amount','type':'decimal(20,2)'},{'name':'status','type':'varchar'}]}
  p=c.put(f'/api/projects/{pid}/entities/models/Orders',json={'definition':definition,'base_revision':p['draft_revision']}).json()
  assert c.post(f'/api/projects/{pid}/lifecycle/validate').json()['valid']
  rel=c.post(f'/api/projects/{pid}/lifecycle/publish',json={'base_revision':p['draft_revision']});assert rel.status_code==200,rel.text
  yield c,pid,rel.json(),definition

def wait(c,rid):
 for _ in range(950):
  r=c.get('/api/runs/'+rid).json()
  if r['status'] in ('completed','failed','cancelled','expired'):return r
  time.sleep(.2)
 raise AssertionError('worker did not finish')

def test_real_engine_precision_and_csv(setup):
 c,pid,p,_=setup
 response=c.post('/api/runs',json={'project_id':pid,'mode':'query','sql':'SELECT id,amount FROM Orders ORDER BY id DESC'});assert response.status_code==200,response.text
 r=wait(c,response.json()['id']);assert r['status']=='completed',r
 assert r['result']['rows'][0]==['9007199254740993','123456789012345678.91']
 assert '123456789012345678.91' in c.get('/api/runs/'+r['id']+'/export').text
 assert all('result' not in e['payload'] for e in r['events'])

def test_no_model_is_explicit(setup):
 c,pid,*_=setup;r=c.post('/api/runs',json={'project_id':pid,'mode':'ask','question':'收入多少？'})
 assert r.status_code==409 and r.json()['error']['code']=='model_not_configured'

@pytest.mark.parametrize('sql',["DELETE FROM Orders","SELECT * FROM Orders; DROP TABLE Orders","SELECT * FROM Orders; -- comment\n DELETE FROM Orders","SELECT 1; SELECT 2","SELECT * FROM fixture.main.orders","SELECT * FROM read_csv('/etc/passwd')","COPY Orders TO '/tmp/x'","SELECT * FROM pg_catalog.pg_tables","WITH RECURSIVE t AS (SELECT 1 UNION ALL SELECT 1 FROM t) SELECT * FROM t"])
def test_reject_unsafe_sql(setup,sql):
 c,pid,p,_=setup
 with pytest.raises(Exception):R.query(P.path_for(pid,p['active_release_id']),'duckdb',S.secret('conn:'+pid),sql,'validate')

def test_revision_conflict_and_invalid_publish_keeps_release(setup):
 c,pid,p,d=setup
 response=c.put(f'/api/projects/{pid}/entities/models/Orders',json={'definition':d,'base_revision':'stale'});assert response.status_code==409
 current=c.get('/api/projects/'+pid).json()
 bad={**d,'columns':[{'name':'bad'}]}
 r=c.put(f'/api/projects/{pid}/entities/models/Orders',json={'definition':bad,'base_revision':current['draft_revision']});assert r.status_code==400
 assert P.revision(pid)==current['draft_revision']
 P.save_yaml(P.path_for(pid)/'models/Orders/metadata.yml',bad)
 pub=c.post(f'/api/projects/{pid}/lifecycle/publish',json={'base_revision':P.revision(pid)});assert pub.status_code==400,pub.text
 assert c.get('/api/projects/'+pid).json()['active_release_id']==p['active_release_id']
 assert c.put(f'/api/projects/{pid}/entities/models/Orders',json={'definition':d,'base_revision':P.revision(pid)}).status_code==200

def test_csrf_and_scope(setup):
 c,pid,p,d=setup
 token=c.headers.pop('X-CSRF-Token');assert c.post('/api/projects',json={'name':'blocked'}).status_code==403;c.headers['X-CSRF-Token']=token
 u=c.post('/api/auth/users',json={'name':'reader','password':'reader-password-123','role':'analyst'}).json()
 other=TestClient(app);auth=other.post('/api/auth/login',json={'name':'reader','password':'reader-password-123'}).json();other.headers['X-CSRF-Token']=auth['csrf']
 assert other.get('/api/projects/'+pid).status_code==404
 c.patch('/api/projects/'+pid,json={'members':[u['id']]})
 assert other.get('/api/projects/'+pid).status_code==200
 assert other.put(f'/api/projects/{pid}/entities/models/Orders',json={'definition':d,'base_revision':P.revision(pid)}).status_code==403
 assert other.get('/api/settings/model').status_code==403
 assert other.get('/api/settings/budgets').status_code==403
 assert other.put('/api/settings/budgets',json={'active_tasks':8}).status_code==403
 assert other.get('/api/settings/diagnostics').status_code==403
 assert c.put('/api/settings/budgets',json={'sql_candidates':0}).status_code==400
 assert c.get('/api/settings/budgets').json()['sql_candidates']==3

def test_version_pin_and_idempotency(setup):
 c,pid,p,d=setup
 assert c.post('/api/runs',json={'project_id':pid,'mode':'query','sql':'SELECT * FROM Orders','expected_release_id':'old'}).status_code==409
 body={'project_id':pid,'mode':'query','sql':'SELECT * FROM Orders','idempotency_key':'stable'}
 a=c.post('/api/runs',json=body).json();b=c.post('/api/runs',json=body).json();assert a['id']==b['id'];wait(c,a['id'])

def test_publish_replay_after_rollback(setup):
 c,pid,_,_=setup
 current=c.get('/api/projects/'+pid).json()
 initial=current['active_release_id']
 edited=c.put(f'/api/projects/{pid}/knowledge',json={'path':'rules/replay.md','content':'# replay','base_revision':current['draft_revision']})
 assert edited.status_code==200
 payload={'base_revision':edited.json()['draft_revision'],'idempotency_key':'publish-once'}
 url=f'/api/projects/{pid}/lifecycle/publish'
 first=c.post(url,json=payload)
 assert first.status_code==200
 assert first.json()['active_release_id']!=initial
 assert c.post(f'/api/projects/{pid}/lifecycle/rollback',json={'release_id':initial}).status_code==200
 replay=c.post(url,json=payload)
 assert replay.status_code==200 and replay.json()==first.json()
 assert c.get('/api/projects/'+pid).json()['active_release_id']==initial
 assert c.post(url,json={**payload,'base_revision':current['draft_revision']}).status_code==409
 cleaned=c.put(f'/api/projects/{pid}/knowledge',json={'path':'rules/replay.md','delete':True,'base_revision':payload['base_revision']})
 assert cleaned.status_code==200

def test_metadata_catalog_and_export(setup):
 c,pid,p,d=setup
 t=c.get(f'/api/projects/{pid}/connection/tables').json();assert t[0]['catalog']=='fixture'
 z=c.get(f'/api/projects/{pid}/archive');assert z.status_code==200
 with zipfile.ZipFile(io.BytesIO(z.content)) as f:
  assert 'wren_project.yml' in f.namelist();assert not any('secret' in n or n.startswith('target') for n in f.namelist())

def test_expired_results_not_in_history(setup):
 c,pid,p,d=setup
 r=c.post('/api/runs',json={'project_id':pid,'mode':'query','sql':'SELECT * FROM Orders'}).json();r=wait(c,r['id']);r['result']['expires_at']=0;S.put('run',r,r['owner_id'],pid)
 assert 'result' not in c.get('/api/runs/'+r['id']).json()
 history=c.get('/api/runs',params={'project_id':pid}).json();assert 'result' not in next(x for x in history if x['id']==r['id'])
 assert c.get('/api/runs/'+r['id']+'/export').status_code==404

def test_confirm_native_knowledge(setup):
 c,pid,p,d=setup
 r=wait(c,c.post('/api/runs',json={'project_id':pid,'mode':'query','sql':'SELECT COUNT(*) FROM Orders'}).json()['id'])
 response=c.post('/api/runs/'+r['id']+'/confirm',json={'confirmed':True,'base_revision':P.revision(pid)});assert response.status_code==200,response.text
 from wren.memory.markdown import parse_query_markdown
 f=next((P.path_for(pid)/'knowledge/sql').glob('*.md'));parsed=parse_query_markdown(f);assert 'COUNT' in parsed['sql']

def test_relations_views_cubes_roundtrip_and_rollback(setup):
 c,pid,p,d=setup
 current=c.get('/api/projects/'+pid).json();rev=current['draft_revision']
 customer={'name':'Customers','table_reference':{'catalog':'fixture','schema':'main','table':'orders'},'columns':[{'name':'id','type':'bigint'}],'properties':{'custom_annotation':'must survive'}}
 r=c.put(f'/api/projects/{pid}/entities/models/Customers',json={'definition':customer,'base_revision':rev});assert r.status_code==200
 relation={'name':'OrderCustomer','models':['Orders','Customers'],'join_type':'ONE_TO_ONE','condition':'Orders.id = Customers.id'}
 r=c.put(f'/api/projects/{pid}/relationships',json={'relationships':[relation],'base_revision':r.json()['draft_revision']});assert r.status_code==200
 from wren.context import build_json
 assert build_json(P.path_for(pid))['relationships'][0]['name']=='OrderCustomer'
 view={'name':'Paid','statement':"SELECT * FROM Orders WHERE status = 'paid'",'properties':{'custom':'preserved'}}
 r=c.put(f'/api/projects/{pid}/entities/views/Paid',json={'definition':view,'base_revision':r.json()['draft_revision']});assert r.status_code==200
 pub=c.post(f'/api/projects/{pid}/lifecycle/publish',json={'base_revision':r.json()['draft_revision']});assert pub.status_code==200,pub.text
 result=R.query(P.path_for(pid,pub.json()['active_release_id']),'duckdb',S.secret('conn:'+pid),'SELECT COUNT(*) FROM Paid');assert result['rows']==[[1]]
 r=c.request('DELETE',f'/api/projects/{pid}/entities/models/Customers',json={'base_revision':P.revision(pid)});assert r.status_code==409
 back=c.post(f'/api/projects/{pid}/lifecycle/rollback',json={'release_id':p['active_release_id']});assert back.status_code==200
 assert c.get('/api/projects/'+pid).json()['models'][0]['definition']['properties']['custom_annotation']=='must survive'

def test_import_atomic_and_zip_traversal(setup):
 c,pid,*_=setup;before=P.revision(pid)
 out=io.BytesIO()
 with zipfile.ZipFile(out,'w') as z:z.writestr('../outside.txt','bad')
 resp=c.put(f'/api/projects/{pid}/archive',content=out.getvalue(),headers={'X-Project-Revision':before});assert resp.status_code==400
 assert P.revision(pid)==before
 duplicate=io.BytesIO()
 with pytest.warns(UserWarning,match="Duplicate name"):
  with zipfile.ZipFile(duplicate,'w') as z:
   z.writestr('wren_project.yml','schema_version: 5')
   z.writestr('wren_project.yml','schema_version: 5')
 assert c.put(f'/api/projects/{pid}/archive',content=duplicate.getvalue(),headers={'X-Project-Revision':before}).status_code==400
 assert P.revision(pid)==before
 exported=c.get(f'/api/projects/{pid}/archive').content
 r=c.put(f'/api/projects/{pid}/archive',content=exported,headers={'X-Project-Revision':before});assert r.status_code==200,r.text
 assert P.revision(pid)==before

def test_external_change_conflict_and_restore_source(setup):
 c,pid,*_=setup;before=P.revision(pid);f=P.path_for(pid)/'knowledge/rules/external.md';f.write_text('# 外部 CLI 修改')
 r=c.put(f'/api/projects/{pid}/knowledge',json={'path':'rules/new.md','content':'text','base_revision':before});assert r.status_code==409
 f.unlink()

def test_cancel_and_sse_reconnect(setup):
 c,pid,*_=setup
 r=c.post('/api/runs',json={'project_id':pid,'mode':'query','sql':'SELECT * FROM Orders'}).json()
 cancelled=c.post('/api/runs/'+r['id']+'/cancel',json={}).json();assert cancelled['status']=='cancelled'
 time.sleep(.5);assert c.get('/api/runs/'+r['id']).json()['status']=='cancelled'
 events=c.get('/api/runs/'+r['id']+'/events').text;assert 'cancelled' in events
 assert 'data:' not in c.get('/api/runs/'+r['id']+'/events',headers={'Last-Event-ID':'999'}).text

def test_cross_user_result_isolation_and_delete(setup):
 c,pid,*_=setup;r=wait(c,c.post('/api/runs',json={'project_id':pid,'mode':'query','sql':'SELECT * FROM Orders'}).json()['id'])
 feedback=c.post('/api/runs/'+r['id']+'/feedback',json={'expected':'核对金额口径'})
 assert feedback.status_code==200
 saved=S.get('feedback',feedback.json()['id'])
 assert saved['release_id']==r['release_id'] and saved['result']==r['result']
 other=TestClient(app);u=other.post('/api/auth/login',json={'name':'reader','password':'reader-password-123'}).json();other.headers['X-CSRF-Token']=u['csrf']
 assert other.get('/api/runs/'+r['id']).status_code==404
 assert other.get('/api/runs/'+r['id']+'/events').status_code==404
 assert c.delete('/api/conversations/'+r['conversation_id']).status_code==200
 assert not S.objects('feedback',owner=saved['owner_id'],project=pid)
 assert c.get('/api/runs/'+r['id']).status_code==404
 assert not any(x['id']==r['id'] for x in c.get('/api/runs',params={'project_id':pid}).json())

def test_body_limit_and_retention_settings(setup):
 c,pid,*_=setup
 assert c.post('/api/projects',content=b'x'*(10*1024*1024+1),headers={'Content-Type':'application/json'}).status_code==413
 assert c.put('/api/settings/retention',json={'result_days':5,'metadata_days':2}).status_code==400
 assert c.put('/api/settings/retention',json={'result_days':3,'metadata_days':30}).status_code==200
 assert c.get('/api/settings/retention').json()['result_days']==3

@pytest.mark.parametrize('sql,expected',[
 ('SELECT COUNT(*) AS n FROM Orders',[[2]]),
 ("SELECT COUNT(*) FROM Orders WHERE status='paid'",[[1]]),
 ("SELECT amount FROM Orders WHERE status='cancelled'",[['10.25']]),
 ('SELECT COUNT(DISTINCT status) FROM Orders',[[2]]),
 ('SELECT status,COUNT(*) FROM Orders GROUP BY status ORDER BY status',[['cancelled',1],['paid',1]]),
 ("WITH p AS (SELECT id FROM Orders WHERE status='paid') SELECT COUNT(*) FROM p",[[1]]),
 ("SELECT id FROM Orders WHERE id=2; -- trailing comment",[[2]]),
 ('SELECT id AS "Order ID" FROM Orders WHERE id=2',[[2]]),
 ('SELECT NULLIF(id,id) FROM Orders ORDER BY id',[[None],[None]]),
 ('SELECT id FROM Orders WHERE 1=0',[]),
 ("SELECT CAST(id AS VARCHAR) FROM Orders WHERE status='paid'",[['9007199254740993']]),
 ("SELECT CASE WHEN status='paid' THEN 1 ELSE 0 END FROM Orders ORDER BY id",[[0],[1]]),
])
def test_twelve_semantic_sql_cases(setup,sql,expected):
 c,pid,p,d=setup
 result=R.query(P.path_for(pid,p['active_release_id']),'duckdb',S.secret('conn:'+pid),sql)
 assert result['rows']==expected

def test_cube_native_fields_and_deep_validation(setup):
 c,pid,p,d=setup
 cube={'name':'SalesCube','base_object':'Orders','measures':[{'name':'total','expression':'SUM(amount)','type':'DECIMAL(38,2)'}],'dimensions':[{'name':'status','expression':'status','type':'VARCHAR'}],'properties':{'future_extension':'preserved'}}
 r=c.put(f'/api/projects/{pid}/entities/cubes/SalesCube',json={'definition':cube,'base_revision':P.revision(pid)});assert r.status_code==200
 assert c.post(f'/api/projects/{pid}/lifecycle/validate').json()['valid']
 pub=c.post(f'/api/projects/{pid}/lifecycle/publish',json={'base_revision':P.revision(pid)});assert pub.status_code==200,pub.text
 from wren.context import build_json
 assert build_json(P.path_for(pid))['cubes'][0]['properties']['futureExtension']=='preserved'


def test_cube_source_preserves_extension(setup):
 c,pid,*_=setup
 assert P.browse(pid)['cubes'][0]['definition']['properties']['future_extension']=='preserved'

def test_duckdb_upload_selected_import_and_decimal_mapping(setup):
 c,*_=setup
 p=c.post('/api/projects',json={'name':'Upload acceptance','data_source':'duckdb'}).json();pid=p['id']
 f=S.DATA/'upload-fixture.duckdb'
 with duckdb.connect(str(f)) as db:
  db.execute('CREATE TABLE prices(amount DECIMAL(18,2))');db.execute('INSERT INTO prices VALUES (12.34)')
  db.execute('CREATE TABLE unselected(id INTEGER)')
 uploaded=c.put(f'/api/projects/{pid}/connection/duckdb',content=f.read_bytes(),headers={'Content-Type':'application/octet-stream'});assert uploaded.status_code==200,uploaded.text
 tables=c.get(f'/api/projects/{pid}/connection/tables').json();assert len(tables)==2
 imported=c.post(f'/api/projects/{pid}/connection/import',json={'base_revision':P.revision(pid),'tables':['warehouse.main.prices']});assert imported.status_code==200,imported.text
 assert [m['key'] for m in imported.json()['models']]==['prices']
 col=imported.json()['models'][0]['definition']['columns'][0];assert col['type']=='decimal' and col['properties']['source_type']=='DECIMAL(18,2)'
 published=c.post(f'/api/projects/{pid}/lifecycle/publish',json={'base_revision':P.revision(pid)});assert published.status_code==200,published.text
 result=R.query(P.path_for(pid,published.json()['active_release_id']),'duckdb',S.secret('conn:'+pid),'SELECT amount FROM prices');assert result['rows']==[['12.34']]
 assert c.put(f'/api/projects/{pid}/connection/duckdb',content=f.read_bytes()).status_code==409

def test_result_row_limit_duplicate_labels_and_null(setup):
 c,pid,p,d=setup
 root=P.path_for(pid,p['active_release_id']);conn=S.secret('conn:'+pid)
 duplicate=R.query(root,'duckdb',conn,'SELECT id AS same, status AS same FROM Orders WHERE id=2')
 assert len(duplicate['columns'])==2 and len({x['id'] for x in duplicate['columns']})==2
 assert duplicate['rows']==[[2,'cancelled']]
 limited=R.query(root,'duckdb',conn,'SELECT id FROM Orders ORDER BY id',limit=1);assert limited['truncated'] and limited['rows']==[[2]]

def test_connection_failure_does_not_echo_secret(setup):
 c,*_=setup;p=c.post('/api/projects',json={'name':'Bad postgres','data_source':'postgres'}).json();pid=p['id'];password='sensitive-test-password-do-not-echo'
 configured=c.put(f'/api/projects/{pid}/connection',json={'host':'127.0.0.1','port':1,'database':'missing','user':'missing','password':password});assert configured.status_code==200
 assert password not in configured.text
 result=c.post(f'/api/projects/{pid}/connection/test',json={});assert result.status_code==400 and password not in result.text
 assert password not in c.get(f'/api/projects/{pid}/connection').text

def test_queue_expiry_and_restart_recovery(setup):
 c,pid,p,d=setup
 from server import jobs as J
 owner=c.get('/api/auth/me').json()['id']
 old={'id':'expired_queue_fixture','owner_id':owner,'project_id':pid,'status':'queued','created_at':time.time()-31,'events':[]}
 S.put('run',old,owner,pid);J.execute(old['id'],'duckdb',{})
 assert S.get('run',old['id'])['error']['code']=='queue_timeout'
 abandoned={**old,'id':'interrupted_fixture','status':'executing','created_at':time.time()}
 S.put('run',abandoned,owner,pid);S.init()
 assert S.get('run',abandoned['id'])['error']['code']=='service_restarted'

def test_composite_key_and_nested_relationships(setup):
 c,pid,p,d=setup
 with duckdb.connect(str(S.DATA/'projects'/pid/'database/fixture.duckdb')) as db:
  db.execute('CREATE TABLE customers AS SELECT id FROM orders')
  db.execute('CREATE TABLE tiers AS SELECT id,status FROM orders')
 model=next(m['definition'] for m in P.browse(pid)['models'] if m['key']=='Orders')
 model={**model,'primary_key':['id','status'],'columns':[*model['columns'],{'name':'customer','type':'Customers','relationship':'OrderCustomer'},{'name':'nested_status','type':'varchar','is_calculated':True,'expression':'customer.tier.status'}]}
 P.edit_entity(pid,'models','Orders',model,P.revision(pid))
 customer=next(m['definition'] for m in P.browse(pid)['models'] if m['key']=='Customers')
 customer={**customer,'table_reference':{'catalog':'fixture','schema':'main','table':'customers'},'columns':[*customer['columns'],{'name':'tier','type':'Tiers','relationship':'CustomerTier'}]}
 P.edit_entity(pid,'models','Customers',customer,P.revision(pid))
 tier={'name':'Tiers','primary_key':'id','table_reference':{'catalog':'fixture','schema':'main','table':'tiers'},'columns':[{'name':'id','type':'bigint'},{'name':'status','type':'varchar'}]}
 P.edit_entity(pid,'models','Tiers',tier,P.revision(pid))
 P.relationships(pid,[*P.browse(pid)['relationships'],{'name':'CustomerTier','models':['Customers','Tiers'],'join_type':'ONE_TO_ONE','condition':'Customers.id = Tiers.id'}],P.revision(pid))
 assert P.validate(pid)['valid']
 published=P.publish(pid,P.revision(pid),'test')
 result=R.query(P.path_for(pid,published['active_release_id']),'duckdb',S.secret('conn:'+pid),'SELECT id,nested_status FROM Orders ORDER BY id')
 assert result['rows']==[[2,'cancelled'],['9007199254740993','paid']]
 assert next(m for m in P.browse(pid)['models'] if m['key']=='Orders')['definition']['primary_key']==['id','status']


def test_release_regression_checks_real_results_and_preserves_active_version(setup):
 c,pid,_,_=setup
 project=c.get('/api/projects/'+pid).json()
 old=project['active_release_id']
 root=f'/api/projects/{pid}/lifecycle'
 def save(expected,base):
  return c.put(root+'/regression',json={'yaml':f"cases: [{{name: sales, sql: 'SELECT COUNT(*) FROM Orders', expected_rows: [[{expected}]]}}]",'base_revision':base})
 wrong=save(123,project['draft_revision'])
 assert wrong.status_code==200
 rejected=c.post(root+'/publish',json={'base_revision':wrong.json()['draft_revision']})
 assert rejected.status_code==409 and rejected.json()['error']['code']=='release_regression_failed'
 assert c.get('/api/projects/'+pid).json()['active_release_id']==old
 right=save(2,wrong.json()['draft_revision'])
 assert right.status_code==200
 published=c.post(root+'/publish',json={'base_revision':right.json()['draft_revision']})
 assert published.status_code==200
 release=next(r for r in c.get(root+'/releases').json() if r['release_id']==published.json()['active_release_id'])
 assert release['regression_count']==1 and len(release['manifest_hash'])==64


def test_duckdb_discovery_includes_ordered_primary_keys_and_comments(tmp_path):
 import duckdb
 from server.runtime import discover
 with duckdb.connect(str(tmp_path/'warehouse.duckdb')) as db:
  db.execute("CREATE TABLE orders(region VARCHAR,id INTEGER,PRIMARY KEY(id,region))")
  db.execute("COMMENT ON TABLE orders IS '订单明细'")
  db.execute("COMMENT ON COLUMN orders.id IS '订单编号'")
 table=discover("duckdb",{"url":str(tmp_path)})[0]
 assert table["description"]=="订单明细" and table["primary_keys"]==["id","region"]
 assert next(c for c in table["columns"] if c["name"]=="id")["description"]=="订单编号"


def test_calculated_draft_rejected_without_changing_active_release(setup):
 c,pid,_,definition=setup
 release=S.get("project",pid)["active_release_id"]
 revision=P.revision(pid)
 metadata=P.path_for(pid)/"models/Orders/metadata.yml"
 original=metadata.read_bytes()
 bad={**definition,"columns":[*definition["columns"],{"name":"bad_formula","type":"integer","is_calculated":True,"expression":"COALESCE("}]}
 r=c.put(f"/api/projects/{pid}/entities/models/Orders",json={"definition":bad,"base_revision":revision})
 assert r.status_code==400,r.text
 assert P.revision(pid)==revision and metadata.read_bytes()==original
 assert S.get("project",pid)["active_release_id"]==release

def test_connection_retest_checks_published_sources(setup):
 c,pid,_,_=setup
 path=f"/api/projects/{pid}/connection/test"
 success=c.post(path)
 assert success.status_code==200,success.text
 assert success.json()["published_models_checked"]>=1
 with duckdb.connect(str(S.DATA/"projects"/pid/"database/fixture.duckdb")) as db:
  db.execute("ALTER TABLE orders RENAME TO fixture_renamed")
 assert R.connection_test("duckdb",S.secret("conn:"+pid))["ok"]
 failed=c.post(path)
 assert failed.status_code==400 and "已发布模型" in failed.text,failed.text
 assert P.project_health(pid)["connection"]=="failed"

def test_chart_suggestions_use_result_types_and_safe_values():
 columns=[{"id":"measure","type":"decimal128(16, 2)"},{"id":"date","type":"date32[day]"},{"id":"region","type":"string"},{"id":"count","type":"int64"}]
 assert R.suggest_chart(columns, [["1.25","2026-10-01","华北",2],["2.50","2026-10-02","华东",3]])=={"kind":"line","x":"date","y":"measure"}
 assert R.suggest_chart(columns, [["1.25",None,"华北",2],["2.50",None,"华东",3]])=={"kind":"bar","x":"region","y":"measure"}
 assert R.suggest_chart(columns, [["1.25",None,None,2],["2.50",None,None,3]])=={"kind":"point","x":"measure","y":"count"}
 assert R.suggest_chart(columns, [["NaN",None,"华东",None],["9007199254740993",None,"华北",None]]) is None
