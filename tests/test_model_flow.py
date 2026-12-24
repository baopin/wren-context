"""Scripted model protocol fixture + real Wren execution, not a real LLM evaluation."""
import json,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import pytest,duckdb
from fastapi.testclient import TestClient
from server.app import app
from server import storage as S,projects as P

@pytest.fixture(scope='module')
def flow():
 class Handler(BaseHTTPRequestHandler):
  def log_message(self,*a):pass
  def do_POST(self):
   body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
   self.server.requests.append(body)
   answer=self.server.answers.pop(0) if self.server.answers else {'error':'fixture exhausted'}
   self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers()
   self.wfile.write(json.dumps({'choices':[{'message':{'content':json.dumps(answer)}}],'usage':{'prompt_tokens':12,'prompt_tokens_details':{'cached_tokens':5},'completion_tokens':7}}).encode())
 srv=ThreadingHTTPServer(('127.0.0.1',0),Handler);srv.requests=[];srv.answers=[]
 threading.Thread(target=srv.serve_forever,daemon=True).start()
 with TestClient(app) as c:
  import os
  auth=c.post('/api/auth/login',json={'name':'admin','password':os.environ['WREN_UI_ADMIN_PASSWORD']}).json();c.headers['X-CSRF-Token']=auth['csrf']
  p=P.create('Model protocol flow','duckdb',auth['id']);pid=p['id'];P.configure(pid,{})
  d=S.DATA/'projects'/pid/'database';d.mkdir()
  with duckdb.connect(str(d/'fixture.duckdb')) as db:db.execute('CREATE TABLE orders(id INTEGER)');db.execute('INSERT INTO orders VALUES (1),(2)')
  P.save_yaml(P.path_for(pid)/'models/Orders/metadata.yml',{'name':'Orders','table_reference':{'catalog':'fixture','schema':'main','table':'orders'},'columns':[{'name':'id','type':'integer'}]})
  P.publish(pid,P.revision(pid),auth['id'])
  c.put('/api/settings/model',json={'base_url':f'http://127.0.0.1:{srv.server_port}/v1','model':'scripted-protocol-fixture','api_key':'fixture-only-no-real-provider'})
  yield c,pid,srv
  S.secret('model',{})
 srv.shutdown();srv.server_close()

def wait(c,rid):
 for _ in range(950):
  r=c.get('/api/runs/'+rid).json()
  if r['status'] in ['completed','failed','clarifying','cancelled','expired']:return r
  time.sleep(.2)
 raise AssertionError('worker timeout')

def test_scripted_model_sql_to_real_engine(flow):
 c,pid,s=flow;s.answers=[{'sql':'SELECT COUNT(*) AS n FROM Orders','summary':'统计订单数'}]
 r=wait(c,c.post('/api/runs',json={'project_id':pid,'mode':'ask','question':'有多少订单？'}).json()['id'])
 assert r['status']=='completed',r
 assert r['result']['rows']==[[2]]
 assert r['model_revision'] and r['evidence']
 deadline=time.monotonic()+5
 while (S.DATA/'runs'/r['id']/'input.json').exists() and time.monotonic()<deadline:time.sleep(.1)
 assert not (S.DATA/'runs'/r['id']/'input.json').exists()
 assert 'api_key' not in json.dumps(c.get('/api/settings/model').json())

def test_clarification_then_resume(flow):
 c,pid,s=flow;s.answers=[{'clarification':'统计所有订单吗？'},{'sql':'SELECT COUNT(*) FROM Orders','summary':'所有订单'}]
 r=wait(c,c.post('/api/runs',json={'project_id':pid,'mode':'ask','question':'订单情况'}).json()['id'])
 assert r['status']=='clarifying' and 'result' not in r
 assert 'executing' not in [e['type'] for e in r['events']]
 follow=c.post('/api/runs/'+r['id']+'/clarify',json={'answer':'是，统计所有订单'});assert follow.status_code==200
 result=wait(c,follow.json()['id']);assert result['result']['rows']==[[2]]

def test_bounded_sql_correction(flow):
 c,pid,s=flow;s.requests=[];s.answers=[{'sql':'SELECT nonexistent FROM Orders'},{'sql':'SELECT COUNT(*) FROM Orders'}]
 r=wait(c,c.post('/api/runs',json={'project_id':pid,'mode':'ask','question':'统计订单'}).json()['id'])
 assert r['status']=='completed',r
 assert len(s.requests)==2 and r['result']['rows']==[[2]]
 assert '查询校验或执行失败' in s.requests[-1]['messages'][-1]['content']


def test_clarification_survives_rejected_continuation(flow):
 c,pid,s=flow;s.answers=[{"clarification":"请选择订单范围"},{"sql":"SELECT COUNT(*) FROM Orders"}]
 original=wait(c,c.post('/api/runs',json={'project_id':pid,'mode':'ask','question':'订单情况'}).json()['id'])
 project=c.get('/api/projects/'+pid).json()
 endpoint=f'/api/projects/{pid}/lifecycle'
 P.save_yaml(P.path_for(pid)/'knowledge/knowledge.yml',{'schema_version':1,'version':2})
 release=c.post(endpoint+'/publish',json={'base_revision':P.revision(pid)})
 assert release.status_code==200
 url='/api/runs/'+original['id']+'/clarify'
 rejected=c.post(url,json={'answer':'所有订单'})
 assert rejected.status_code==409 and rejected.json()['error']['code']=='context_changed'
 assert c.get('/api/runs/'+original['id']).json()['status']=='clarifying'
 assert c.post(endpoint+'/rollback',json={'release_id':project['active_release_id']}).status_code==200
 continuation=c.post(url,json={'answer':'所有订单'})
 assert continuation.status_code==200
 assert c.get('/api/runs/'+original['id']).json()['continuation_id']==continuation.json()['id']
 assert wait(c,continuation.json()['id'])['result']['rows']==[[2]]


def test_provider_health_is_revision_specific(flow):
 c,_,s=flow
 assert c.put('/api/settings/model',json={'timeout_seconds':0}).status_code==400
 assert c.put('/api/settings/model',json={'timeout_seconds':3}).status_code==200
 assert c.get('/api/capabilities').json()['model_status']['state']=='untested'
 s.answers=[{'sql':'SELECT 1'}]
 assert c.post('/api/settings/model/test').status_code==200
 assert c.get('/api/settings/model').json()['status']['state']=='available'
 s.answers=[{'sql':'SELECT 2'}]
 assert c.post('/api/settings/model/test').status_code==502
 assert c.get('/api/capabilities').json()['model_status']['state']=='failed'
 assert c.put('/api/settings/model',json={'timeout_seconds':4}).status_code==200
 status=c.get('/api/settings/model').json()
 assert status['timeout_seconds']==4 and status['status']['state']=='untested' and 'api_key' not in status


def test_structured_scope_and_versioned_source(flow):
 c,pid,s=flow;s.answers=[{'sql':'SELECT COUNT(*) FROM Orders'}]
 scope={'kind':'model','name':'Orders'}
 done=wait(c,c.post('/api/runs',json={'project_id':pid,'mode':'ask','question':'统计订单','scope':scope}).json()['id'])
 assert done['scope']==scope and done['result']['rows']==[[2]]
 assert json.loads(s.requests[-1]['messages'][-1]['content'])['scope']==scope
 definition=c.get(f"/api/projects/{pid}/lifecycle/releases/{done['release_id']}/definition",params={'path':'models/Orders/metadata.yml'})
 assert definition.status_code==200 and 'name: Orders' in definition.json()['text']
 rejected=c.post('/api/runs',json={'project_id':pid,'mode':'ask','question':'统计','scope':{'kind':'model','name':'NotInRelease'}})
 assert rejected.status_code==409

def test_home_review_and_usage(flow):
 c,pid,s=flow
 s.answers=[{"clarification":"选口径","clarification_options":[{"label":"全部","description":"统计所有记录"}]},
            {"sql":"SELECT COUNT(*) FROM Orders","summary":"全部"}]
 first=c.post('/api/runs',json={'project_id':pid,'home_mode':'agent','review':True,'question':'订单情况'}).json()
 prompt=wait(c,first['id'])
 assert prompt['status']=='clarifying',prompt.get('error')
 assert prompt['clarification_options'][0]['label']=='全部'
 assert prompt['usage']=={'input':12,'cached_input':5,'output':7}
 assert c.post('/api/runs',json={'project_id':pid,'home_mode':'interactive','conversation_id':first['conversation_id'],'question':'切模式'}).status_code==409
 next_run=c.post('/api/runs/'+first['id']+'/clarify',json={'answer':'全部'}).json()
 planned=wait(c,next_run['id'])
 assert planned['result']['review_required'] and 'rows' not in planned['result']
 assert 'executing' not in [e['type'] for e in planned['events']]
 endpoint='/api/runs/'+planned['id']+'/approve'
 approved=c.post(endpoint).json()
 assert approved['id']==c.post(endpoint).json()['id']
 assert c.get('/api/runs/'+planned['id']).json()['plan_decision']=='approved'
 result=wait(c,approved['id'])
 assert result.get('result',{}).get('rows')==[[2]],result.get('error')


def test_home_app_filter_artifact(flow):
 c,pid,s=flow
 sql="SELECT COUNT(*) AS n FROM Orders WHERE DATE '2020-01-01' >= DATE '1900-01-01' AND DATE '2020-01-01' < DATE '2999-12-31'"
 s.answers=[{"app_title":"订单分析","panels":[{"kind":"kpi","title":"订单数","sql":sql},
           {"kind":"table","title":"订单详情","sql":sql.replace("COUNT(*) AS n","id")}]}]
 run=c.post('/api/runs',json={'project_id':pid,'home_mode':'agent','review':True,'skill':'genbi-app','question':'做看板'}).json()
 plan=wait(c,run['id'])
 assert plan['status']=='completed',plan.get('error')
 assert plan['result']['filterable'] and len(plan['result']['panels'])==2
 rid=c.post('/api/runs/'+run['id']+'/approve').json()['id']
 done=wait(c,rid)
 assert done['status']=='completed',done.get('error')
 assert done['result']['panels'][0]['result']['rows']==[[2]]
 endpoint='/api/runs/'+rid+'/app-filter'
 assert c.post(endpoint,json={'start':'invalid','end':'2022-01-01'}).status_code==400
 filtered=wait(c,c.post(endpoint,json={'start':'2021-01-01','end':'2022-01-01'}).json()['id'])
 assert filtered['result']['panels'][0]['result']['rows']==[[0]]
 artifact=c.post('/api/runs/'+rid+'/artifact',json={}).json()
 assert artifact['title']=='订单分析' and not artifact['shared']
 assert c.patch('/api/home/artifacts/'+artifact['id'],json={'pinned':True}).json()['pinned']
 assert c.get('/api/runs/'+rid+'/export?panel=0').status_code==200
 reopened=wait(c,c.post('/api/home/artifacts/'+artifact['id']+'/run').json()['id'])
 assert reopened['result']['panels'][0]['result']['rows']==[[2]]


def test_project_description_and_response_language_affect_the_expected_project(flow):
    c, pid, model = flow
    path = '/api/projects/' + pid
    original = c.get(path).json()
    fields = [
        {'kind': 'includes', 'value': 'Synthetic orders'},
        {'kind': 'excludes', 'value': 'Real customer data'},
        {'kind': 'custom', 'name': 'Owner', 'value': 'Analytics'},
    ]
    response = c.patch(path, json={'response_language': 'en', 'description': 'Synthetic project', 'description_fields': fields})
    assert response.status_code == 200
    saved = c.get(path).json()
    assert saved['description'] == 'Synthetic project'
    assert saved['description_fields'][2] == fields[2]
    assert saved['draft_revision'] == original['draft_revision']
    updated_at = saved['description_updated_at']
    assert updated_at > 0
    assert c.patch(path, json={'timezone': 'Asia/Shanghai'}).json()['description_updated_at'] == updated_at
    assert c.patch(path, json={'description': 'Synthetic project'}).json()['description_updated_at'] == updated_at
    assert c.patch(path, json={'description': 'changed', 'response_language': 'not-a-language'}).status_code == 400
    assert c.get(path).json()['description'] == 'Synthetic project'
    model.answers = [{'sql': 'SELECT COUNT(*) FROM Orders', 'summary': 'Two orders.'}]
    run = c.post('/api/runs', json={'project_id': pid, 'mode': 'ask', 'question': 'How many orders?'})
    assert run.status_code == 200
    result = wait(c, run.json()['id'])
    assert result['result']['rows'] == [[2]]
    assert result['result']['answer'] == 'Two orders.'
    assert result['result']['display_timezone'] == 'Asia/Shanghai'
    assert 'summaries in English' in model.requests[-1]['messages'][0]['content']


def test_organization_rename_and_profiles_are_role_and_session_scoped(flow):
    c, pid, _ = flow
    created = c.post('/api/organizations', json={'name': 'Parity organization'})
    assert created.status_code == 200
    organization_id = created.json()['id']
    url = '/api/organizations/' + organization_id
    assert c.patch(url, json={'name': '默认组织'}).status_code == 409
    assert c.patch(url, json={'name': 'Parity renamed'}).json()['name'] == 'Parity renamed'
    assert next(org for org in c.get('/api/organizations').json() if org['id'] == organization_id)['name'] == 'Parity renamed'

    analyst_email = 'parity-isolation@example.invalid'
    password = 'isolated-profile-test-password'
    assert c.post('/api/auth/users', json={'name': analyst_email, 'password': password}).status_code == 200
    assert c.patch('/api/auth/profile', json={'first_name': 'Admin', 'last_name': 'Local'}).status_code == 200
    analyst = TestClient(app)
    login = analyst.post('/api/auth/login', json={'name': analyst_email, 'password': password})
    assert login.status_code == 200
    assert analyst.patch('/api/auth/profile', json={'first_name': 'No CSRF'}).status_code == 403
    analyst.headers['X-CSRF-Token'] = login.json()['csrf']
    assert analyst.patch(url, json={'name': 'Unauthorized'}).status_code == 403
    assert analyst.patch('/api/projects/' + pid, json={'description': 'Unauthorized'}).status_code in (403, 404)
    assert analyst.get('/api/auth/profile').json() == {'first_name': '', 'last_name': '', 'email': analyst_email}
    assert analyst.patch('/api/auth/profile', json={'email': 'invalid'}).status_code == 400
    assert analyst.patch('/api/auth/profile', json={'email': ' other@example.invalid '}).json() == {
        'first_name': '', 'last_name': '', 'email': 'other@example.invalid',
    }
    assert analyst.patch('/api/auth/profile', json={'first_name': 'Analyst', 'last_name': 'Private'}).json() == {
        'first_name': 'Analyst', 'last_name': 'Private', 'email': 'other@example.invalid',
    }
    assert analyst.get('/api/auth/me').json()['name'] == analyst_email
    assert analyst.get('/api/auth/profile').json()['email'] == 'other@example.invalid'
    assert c.get('/api/auth/profile').json() == {'first_name': 'Admin', 'last_name': 'Local', 'email': ''}
    assert analyst.patch('/api/auth/profile', json={'email': ''}).status_code == 200
    assert analyst.get('/api/auth/profile').json()['email'] == ''
    analyst.close()


def test_discussion_tracking_scopes_runs_ratings_and_feedback(flow):
    owner, pid, _ = flow
    question = 'Tracked fixture orders'
    response = owner.post('/api/runs', json={
        'project_id': pid, 'mode': 'query', 'question': question, 'sql': 'SELECT COUNT(*) FROM Orders',
    })
    assert response.status_code == 200
    run = wait(owner, response.json()['id'])
    assert run['status'] == 'completed'
    assert owner.post('/api/runs/' + run['id'] + '/rating', json={'helpful': True}).status_code == 200
    assert owner.post('/api/runs/' + run['id'] + '/feedback', json={'expected': 'Trace fixture comment'}).status_code == 200
    traces = owner.get('/api/projects/' + pid + '/discussion-traces').json()
    trace = next(item for item in traces if item['id'] == run['conversation_id'])
    assert (trace['mode'], trace['positive'], trace['negative']) == ('query', 1, 0)
    assert trace['feedback'] == ['Trace fixture comment']
    url = '/api/projects/' + pid + '/thread-tracing'
    tracked = next(item for item in owner.get(url).json()['traces'] if item['id'] == run['id'])
    assert tracked['thread_id'] == run['conversation_id']
    assert tracked['type'] == 'answer'
    assert tracked['rating'] == 'positive'
    assert tracked['feedback_id']
    detail = owner.get(url + '/' + run['id']).json()
    assert detail['question'] == question
    assert 'Orders' in detail['sql']
    assert detail['status'] == 'completed'

    analyst = TestClient(app)
    address = 'trace-reader@example.invalid'
    password = 'trace-only-test-password'
    account = owner.post('/api/auth/users', json={'name': address, 'password': password}).json()
    assert owner.patch('/api/projects/' + pid, json={'members': [account['id']]}).status_code == 200
    assert analyst.post('/api/auth/login', json={'name': address, 'password': password}).status_code == 200
    assert analyst.get('/api/projects/' + pid + '/discussion-traces').json() == []
    assert analyst.get(url).status_code == 403
    assert analyst.get(url + '/' + run['id']).status_code == 403
    other = owner.post('/api/projects', json={'name': 'Different tracing project', 'data_source': 'duckdb'}).json()
    assert owner.get('/api/projects/' + other['id'] + '/thread-tracing/' + run['id']).status_code == 404
    assert analyst.get('/api/runs', params={'project_id': pid, 'conversation_id': trace['id']}).json() == []
    assert analyst.get('/api/organizations/default/audit').status_code == 403
    analyst.close()


def test_organization_audit_separates_project_and_organization_actions(flow):
    admin, pid, _ = flow
    org = admin.post('/api/organizations', json={'name': 'Audit test org'}).json()
    assert admin.patch('/api/organizations/' + org['id'], json={'name': 'Audit test renamed'}).status_code == 200
    assert admin.patch('/api/projects/' + pid, json={'description': 'Audit test description'}).status_code == 200
    other_events = admin.get('/api/organizations/' + org['id'] + '/audit').json()
    assert [event['action'] for event in other_events] == ['rename_organization', 'create_organization']
    assert all(event['actor'] == 'admin' and event['kind'] == '组织' for event in other_events)
    events = admin.get('/api/organizations/default/audit').json()
    assert not any(event['target'] == org['id'] for event in events)
    assert any(event['target'] == pid and event['action'] == 'update_project_settings' for event in events)
    assert any(event['target'].startswith(pid + ':') and event['action'] == 'publish' for event in events)
    assert admin.get('/api/organizations/missing-organization/audit').status_code == 404


def test_project_access_control_enforces_members_groups_and_viewer_modules(flow):
    owner, pid, _ = flow
    base = '/api/projects/' + pid
    grants = base + '/access-control'
    password = 'isolated-access-fixture'
    account = owner.post('/api/auth/users', json={
        'name': 'role-fixture@example.invalid', 'password': password,
    }).json()
    other = owner.post('/api/organizations', json={'name': 'Role fixture org'}).json()['id']
    other_group = owner.post('/api/organizations/' + other + '/groups', json={'name': 'Other org'}).json()
    reader = TestClient(app)
    login = reader.post('/api/auth/login', json={'name': account['name'], 'password': password}).json()
    reader.headers['X-CSRF-Token'] = login['csrf']

    try:
        assert reader.get(base).status_code == 404
        assert owner.put(grants+'/groups/'+other_group['id'], json={'permission':'owner'}).status_code == 404
        assert owner.put(grants+'/members/'+owner.get('/api/auth/me').json()['id'], json={'permission':'viewer'}).status_code == 403
        own_group = owner.post('/api/organizations/default/groups', json={'name':'Test team','members':[account['id']]}).json()
        assert owner.put(grants+'/groups/'+own_group['id'], json={'permission':'viewer'}).status_code == 200
        visible = reader.get(base).json()
        assert visible['access'] == {'role':'viewer','modeling':True,'knowledge':True}
        assert visible['models']
        assert reader.put(grants+'/viewer-permissions', json={'modeling':'none','knowledge':'none'}).status_code == 403

        assert owner.put(grants+'/viewer-permissions', json={'modeling':'none','knowledge':'none'}).status_code == 200
        masked = reader.get(base).json()
        assert masked['models'] == masked['knowledge'] == []
        assert reader.get(base+'/explore?release=hidden').status_code==403
        assert reader.get(base+'/archive').status_code == 403
        release = visible['active_release_id']
        assert reader.get(base+'/lifecycle/releases/'+release+'/completions').status_code == 403
        assert reader.get(base+'/lifecycle/releases/'+release+'/definition', params={'path':'models/Orders/metadata.yml'}).status_code == 403
        assert reader.put(base+'/knowledge', json={'path':'rules/fixture.md','content':'denied','base_revision':visible['draft_revision']}).status_code == 403

        membership = grants+'/members/'+account['id']
        assert owner.put(membership,json={'permission':'contributor'}).status_code == 200
        granted=reader.get(base).json()
        assert granted['access']['role']=='contributor' and granted['models']
        orders=next(item for item in granted['models'] if item['key']=='Orders')['definition']
        updated={**orders,'properties':{'description':'Role fixture update'}}
        assert reader.put(base+'/entities/models/Orders',json={'definition':updated,'base_revision':granted['draft_revision']}).status_code==200
        revision=reader.get(base).json()['draft_revision']
        assert reader.put(base+'/entities/models/Missing',json={'definition':{**updated,'name':'Missing'},'base_revision':revision}).status_code==403
        assert reader.delete(base+'/entities/models/Orders',params={},headers=reader.headers).status_code in (403,422)
        assert reader.put(base+'/knowledge',json={'path':'rules/fixture.md','content':'test','base_revision':revision}).status_code==200
        assert reader.patch(base,json={'name':'denied'}).status_code==403

        assert owner.put(membership,json={'permission':'owner'}).status_code==200
        assert reader.patch(base,json={'description':'owner fixture'}).status_code==200
        assert reader.put(membership,json={'permission':'viewer'}).status_code==403
        assert owner.put(membership,json={'permission':None}).status_code==200
        assert reader.get(base).json()['access']['role']=='viewer'
        assert owner.put(grants+'/groups/'+own_group['id'],json={'permission':None}).status_code==200
        assert reader.get(base).status_code==404
    finally:
        reader.close()


def test_organization_activity_scopes_content_and_separates_sources(flow):
    client,pid,_=flow
    params={"start":0,"end":time.time()+300}
    activity='/api/organizations/default/activity'
    web_run=client.post('/api/runs',headers={'Sec-Fetch-Site':'same-origin'},json={
        'project_id':pid,'mode':'query','question':'Activity web run','sql':'SELECT COUNT(*) FROM Orders',
    }).json()
    assert wait(client,web_run['id'])['status']=='completed'
    api_run=client.post('/api/runs',json={
        'project_id':pid,'mode':'query','conversation_id':web_run['conversation_id'],'sql':'SELECT COUNT(*) FROM Orders',
    }).json()
    assert wait(client,api_run['id'])['status']=='completed'
    web=client.get(activity,params={**params,'source':'web'}).json()
    rest=client.get(activity,params={**params,'source':'api'}).json()
    row=next(item for item in web if item['id']=='run-'+web_run['id'])
    assert row['project_id']==pid and row['thread_link'] and row['action']=='Create'
    assert next(item for item in rest if item['id']=='run-'+api_run['id'])['action']=='Follow up asking'
    detail=client.get(activity+'/'+row['id']).json()
    assert detail['sql'] and detail['thread_title']=='Activity web run' and detail['status']=='Success'
    assert detail['duration_ms'] is not None
    directory=client.post('/api/organizations',json={'name':'Activity isolated organization'}).json()
    assert client.get('/api/organizations/'+directory['id']+'/activity/'+row['id']).status_code==404
    name='activity-audit-fixture@example.invalid'
    password='isolated-activity-admin-password'
    other=client.post('/api/auth/users',json={'name':name,'password':password,'role':'admin'})
    assert other.status_code==200
    with TestClient(app) as isolated:
        assert isolated.post('/api/auth/login',json={'name':name,'password':password}).status_code==200
        other_detail=isolated.get(activity+'/'+row['id']).json()
        assert other_detail['thread_id'] is None and not other_detail['thread_link']
        assert 'sql' not in other_detail and 'answer' not in other_detail and other_detail['question'] is None


def test_organization_key_can_query_but_cannot_read_a_sessions_runs(flow):
    client,pid,_=flow
    url='/api/organizations/default/api-keys'
    key=client.post(url,json={'name':'Query fixture key'}).json()
    headers={'Authorization':'Bearer '+key['key']}
    caller=TestClient(app,headers=headers)
    try:
        session_run=client.post('/api/runs',json={
            'project_id':pid,'mode':'query','sql':'SELECT COUNT(*) AS n FROM Orders',
        }).json()
        assert wait(client,session_run['id'])['status']=='completed'
        assert caller.get('/api/runs/'+session_run['id']).status_code==404
        assert caller.get('/api/runs',params={'project_id':pid}).json()==[]
        work=caller.post('/api/runs',json={
            'project_id':pid,'mode':'query','sql':'SELECT COUNT(*) AS n FROM Orders',
        })
        assert work.status_code==200
        rid=work.json()['id']
        assert wait(caller,rid)['status']=='completed'
        assert caller.get('/api/runs/'+rid+'/result').json()['rows']==[[2]]
    finally:
        client.delete(url+'/'+key['id'])
        caller.close()


def test_mcp_sql_uses_the_published_project_and_existing_account_acl(flow):
    from test_organization_mcp import oauth_token, tool

    _,pid,_=flow
    with TestClient(app,base_url="http://127.0.0.1") as admin:
        import os
        response=admin.post('/api/auth/login',json={'name':'admin','password':os.environ['WREN_UI_ADMIN_PASSWORD']})
        admin.headers['X-CSRF-Token']=response.json()['csrf']
        settings='/api/organizations/default/mcp'
        assert admin.patch(settings,json={'enabled':True}).status_code==200
        assert admin.patch(settings+'/projects/'+pid,json={'exposed':True}).status_code==200
        credentials,_=oauth_token(admin,'default')
        auth={'Authorization':'Bearer '+credentials['access_token']}
        caller=TestClient(app,base_url="http://127.0.0.1",headers=auth)
        try:
            schema=tool(caller,'get_project_metadata',{'projectId':pid})['structuredContent']
            assert any(item['name']=='Orders' for item in schema['models'])
            result=tool(caller,'run_sql',{'projectId':pid,'sql':'SELECT COUNT(*) AS n FROM Orders'})['structuredContent']
            assert result['status']=='completed'
            assert result['rows']==[[2]]
            denied=tool(caller,'run_sql',{'projectId':pid,'sql':'DELETE FROM Orders'})['structuredContent']
            assert denied['status']=='failed'
        finally:
            admin.patch(settings,json={'enabled':False})
            caller.close()


def test_agent_memory_learns_from_current_member_and_survives_a_new_thread(flow):
    from server import agent_memory

    client, project_id, provider = flow
    endpoint = f"/api/settings/agent/memories?project_id={project_id}"
    assert client.get(endpoint).json() == {"content": ""}
    assert client.get(endpoint).headers["cache-control"] == "no-store"

    correction = "请记住，订单数应排除测试订单"
    notebook = "# 订单口径\n- 排除测试订单"
    provider.requests = []
    provider.answers = [{"memory_only": True, "memory_update": {"evidence": correction, "markdown": notebook}}]
    submitted = client.post("/api/runs", json={
        "project_id": project_id, "mode": "ask", "home_mode": "agent", "question": correction,
    })
    assert submitted.status_code == 200, submitted.text
    remembered = wait(client, submitted.json()["id"])
    assert remembered["status"] == "completed", remembered
    assert remembered["result"]["overview"] == "已更新此项目的记忆。"
    assert "private_memory" not in remembered
    assert client.get(endpoint).json() == {"content": notebook}

    provider.answers = [{"sql":"SELECT COUNT(*) AS n FROM Orders", "summary":"统计订单数",
                         "memory_update":{"evidence":"This was never in the question","markdown":"Must not be saved"}}]
    new_thread = wait(client, client.post("/api/runs", json={
        "project_id":project_id, "mode":"ask", "home_mode":"agent", "question":"订单数是多少？",
    }).json()["id"])
    assert new_thread["status"] == "completed", new_thread
    assert new_thread["conversation_id"] != remembered["conversation_id"]
    assert json.loads(provider.requests[-1]["messages"][1]["content"])["private_project_memory"] == notebook
    assert client.get(endpoint).json() == {"content": notebook}

    owner_id = client.get("/api/auth/me").json()["id"]
    other = P.create("Other agent memory project", "duckdb", owner_id)["id"]
    other_endpoint = f"/api/settings/agent/memories?project_id={other}"
    assert client.get(other_endpoint).json() == {"content": ""}
    with S.db() as connection:
        assert agent_memory.update(connection, owner_id, other, "", "Other project notebook")

    member = S.user_add("agent-memory-project-member", "isolated-memory-pass", "analyst")
    project = S.get("project", project_id)
    project.setdefault("member_roles", {})[member["id"]] = "viewer"
    S.put("project", project, owner_id, project_id)
    unauthenticated = TestClient(app)
    assert unauthenticated.get(endpoint).status_code == 401
    member_client = TestClient(app)
    auth = member_client.post("/api/auth/login", json={
        "name": member["name"], "password": "isolated-memory-pass",
    }).json()
    assert member_client.get(endpoint).json() == {"content": ""}
    assert member_client.get(other_endpoint).status_code == 404
    assert member_client.delete(endpoint).status_code == 403
    with S.db() as connection:
        assert agent_memory.update(connection, member["id"], project_id, "", "Member's notebook")
    assert member_client.get(endpoint).json() == {"content": "Member's notebook"}

    snapshot = agent_memory.read(owner_id, project_id)
    assert client.delete(endpoint).json() == {"content": ""}
    with S.db() as connection:
        assert not agent_memory.update(connection, owner_id, project_id, snapshot["revision"], "Stale in-flight note")
    assert client.get(endpoint).json() == {"content": ""}
    assert client.get(other_endpoint).json() == {"content": "Other project notebook"}
    assert member_client.get(endpoint).json() == {"content": "Member's notebook"}

    provider.answers = [{"overview": "可用订单字段。"}]
    interactive = wait(client, client.post("/api/runs", json={
        "project_id":project_id, "mode":"ask", "home_mode":"interactive", "question":"有哪些字段？",
    }).json()["id"])
    assert interactive["status"] == "completed", interactive
    assert "private_project_memory" not in json.loads(provider.requests[-1]["messages"][1]["content"])
