import os,tempfile,time,json,math,concurrent.futures
from pathlib import Path
os.environ['WREN_UI_DATA']=tempfile.mkdtemp(prefix='wren-scale-')
from server import storage as S,projects as P,runtime as R
import duckdb
S.init();p=P.create('Scale benchmark','duckdb','test');pid=p['id'];P.configure(pid,{})
f=S.DATA/'projects'/pid/'database';f.mkdir()
with duckdb.connect(str(f/'scale.duckdb')) as db:
 db.execute('CREATE TABLE facts AS SELECT i AS id,'+','.join(f'i%{n+2} AS field_{n}' for n in range(19))+' FROM range(100000) t(i)')
cols=[{'name':n,'type':'bigint'} for n in ['id',*[f'field_{i}' for i in range(19)]]]
for i in range(50):P.save_yaml(P.path_for(pid)/f'models/Model{i}/metadata.yml',{'name':f'Model{i}','table_reference':{'catalog':'scale','schema':'main','table':'facts'},'columns':cols})
p=P.publish(pid,P.revision(pid),'test');root=P.path_for(pid,p['active_release_id']);conn=S.secret('conn:'+pid)
def run(i):
 t=time.perf_counter();r=R.query(root,'duckdb',conn,'SELECT COUNT(*) AS n FROM Model0');assert r['rows']==[[100000]];return time.perf_counter()-t
run(0)
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:times=list(pool.map(run,range(20)))
print(json.dumps({'models':50,'fields':1000,'rows':100000,'concurrency':2,'samples':20,'sql_p95_seconds':sorted(times)[18],'scope':'native adapter COUNT query, excludes browser and model','logical_cpus':len(os.sched_getaffinity(0)),'memory_kib':int(Path('/proc/meminfo').read_text().splitlines()[0].split()[1])},indent=2))
