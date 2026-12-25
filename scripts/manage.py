#!/usr/bin/env python3
"""One API worker + one Next process; loopback by default."""
import os,sys,time,json,signal,subprocess,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];DATA=Path(os.environ.get('WREN_UI_DATA',ROOT/'data')).resolve();state=DATA/'services.json'
API_PORT=int(os.environ.get('WREN_API_PORT','8018'))
WEB_PORT=int(os.environ.get('WREN_WEB_PORT','3018'))
if not all(1024<=p<=65535 for p in (API_PORT,WEB_PORT)) or API_PORT==WEB_PORT:raise SystemExit('Invalid or duplicate service ports')

def alive(pid):
 try:os.kill(pid,0);return True
 except ProcessLookupError:return False

def stop():
 if not state.exists():return
 for pid in json.loads(state.read_text()).values():
  if alive(pid):
   try:os.killpg(pid,signal.SIGTERM)
   except ProcessLookupError:pass
 deadline=time.monotonic()+10
 while time.monotonic()<deadline and any(alive(p) for p in json.loads(state.read_text()).values()):time.sleep(.2)
 for pid in json.loads(state.read_text()).values():
  if alive(pid):
   try:os.killpg(pid,signal.SIGKILL)
   except ProcessLookupError:pass
 state.unlink(missing_ok=True)

def start():
 if state.exists() and any(alive(p) for p in json.loads(state.read_text()).values()):raise SystemExit('Services already running; stop first')
 logs=DATA/'logs';logs.mkdir(parents=True,exist_ok=True)
 env={**os.environ,'NEXT_TELEMETRY_DISABLED':'1'}
 env['NO_PROXY']=','.join(filter(None,[env.get('NO_PROXY',env.get('no_proxy','')),'127.0.0.1','localhost','::1']))
 env['no_proxy']=env['NO_PROXY']
 commands={'api':[str(ROOT/'scripts/python'),'-m','uvicorn','server.app:app','--host','127.0.0.1','--port',str(API_PORT)],'web':['node',str(ROOT/'web/server.cjs')]}
 pids={}
 node_env={k:v for k,v in env.items() if k not in ['LD_LIBRARY_PATH','LD_PRELOAD','PYTHONPATH','PYTHONHOME']}
 for name,cmd in commands.items():
  with (logs/(name+'.log')).open('a') as f:pids[name]=subprocess.Popen(cmd,cwd=ROOT,env=node_env if name=="web" else env,stdout=f,stderr=f,start_new_session=True).pid
 state.write_text(json.dumps(pids));os.chmod(state,0o600)
 for name,port in [('api',API_PORT),('web',WEB_PORT)]:
  deadline=time.monotonic()+30
  while time.monotonic()<deadline:
   try:
    with urllib.request.urlopen(f'http://127.0.0.1:{port}'+('/api/health' if name=='api' else '/'),timeout=2) as r:
     if r.status==200:break
   except Exception:time.sleep(1)
  else:stop();raise SystemExit(name+' readiness timeout; see data/logs')
 ready = subprocess.run([sys.executable, str(ROOT/"scripts/health.py")], env=env)
 if ready.returncode:
  stop()
  raise SystemExit("Listener check failed. Check service ports and data/logs.")
 lan = os.environ.get("WREN_LAN_HOST")
 endpoint = f"{lan}:{os.environ.get('WREN_LAN_PORT', '13018')}" if lan else f"localhost:{WEB_PORT}"
 print(f'Ready: http://{endpoint}/ · credentials: {DATA}/bootstrap-admin.json')

if __name__=='__main__':
 action=sys.argv[1] if len(sys.argv)>1 else 'status'
 if action=='start':start()
 elif action=='stop':stop();print('Stopped')
 elif action=='status':print(json.dumps({k:alive(v) for k,v in json.loads(state.read_text()).items()}) if state.exists() else 'Stopped')
 else:raise SystemExit('Usage: scripts/manage.py start|stop|status')
