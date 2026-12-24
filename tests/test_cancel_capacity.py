"""Exercise real process termination and the scheduler capacity in isolated storage."""
import os,time,json,threading
from pathlib import Path
from server import storage as S, jobs as J

def test_cancel_real_local_process_and_capacity(monkeypatch,tmp_path):
 S.init()
 p={'id':'cancel_project','data_source':'duckdb','active_release_id':'release'}
 u={'id':'cancel_user'}
 root=tmp_path;(root/'scripts').mkdir()
 worker=root/'scripts/python'
 worker.write_text('#!/bin/sh\nexec sleep 60\n');worker.chmod(0o700)
 monkeypatch.setattr(J,'ROOT',root)
 monkeypatch.setattr(J,'path_for',lambda *args:root)
 runs=[J.create_run(p,u,{'mode':'query','sql':'SELECT 1'}) for _ in range(12)]
 deadline=time.monotonic()+5
 while len(J.PROCS)<2 and time.monotonic()<deadline:time.sleep(.02)
 assert len(J.PROCS)==2, [(S.get("run",r["id"]), str(S.DATA)) for r in runs]
 from server.storage import Problem
 import pytest
 with pytest.raises(Problem) as e:J.create_run(p,u,{'mode':'query','sql':'SELECT 1'})
 assert e.value.code=='queue_full'
 processes=list(J.PROCS.values());t=time.monotonic()
 for r in runs:J.cancel(r['id'])
 ack=time.monotonic()-t
 assert ack<1
 while any(proc.poll() is None for proc in processes) and time.monotonic()-t<5:time.sleep(.02)
 assert all(proc.poll() is not None for proc in processes)
 elapsed=time.monotonic()-t
 deadline=time.monotonic()+5
 while J.PROCS and time.monotonic()<deadline:time.sleep(.02)
 assert not J.PROCS
 assert all(S.get('run',r['id'])['status']=='cancelled' for r in runs)
 (tmp_path/'cancel-capacity.json').write_text(json.dumps({'status':'passed','running_slots':2,'accepted_jobs':12,'job_13':'queue_full','cancel_ack_seconds':ack,'local_exit_seconds':elapsed,'scope':'actual scheduler and real local sleep worker; remote database/model cancellation not confirmed'},indent=2))


def test_cancel_does_not_wait_for_project_write_lock():
 S.init()
 r={"id":"cancellable-while-publishing","status":"queued","events":[]}
 S.put("run",r)
 states=[]
 with S.LOCK:
  thread=threading.Thread(target=lambda:states.append(J.cancel(r["id"])["status"]))
  thread.start()
  thread.join(timeout=.8)
  settled=not thread.is_alive()
 thread.join(timeout=2)
 assert settled and states==["cancelled"]
 S.delete("run",r["id"])
