#!/usr/bin/env python3
"""Offline backup/restore. Requires services to be stopped; never exports via HTTP."""
import os,sys,json,zipfile,hashlib,shutil,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];DATA=Path(os.environ.get('WREN_UI_DATA',ROOT/'data'))
service_lock=None
def ensure_stopped():
 global service_lock
 import fcntl
 DATA.mkdir(parents=True,exist_ok=True)
 service_lock=(DATA/'service.lock').open('a')
 try:fcntl.flock(service_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:raise SystemExit('API is running: stop before backup/restore')
 p=DATA/'services.json'
 if p.exists():
  for pid in json.loads(p.read_text()).values():
   try:os.kill(pid,0)
   except ProcessLookupError:continue
   raise SystemExit('Stop services before backup/restore')

def backup(dest,include_secrets=False,include_results=False):
 ensure_stopped()
 import sqlite3
 dest=Path(dest).resolve()
 if DATA.resolve() in dest.parents:raise SystemExit('Store the backup outside data/')
 dest.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix="backup-",dir=dest.parent) as staging:
  stage=Path(staging)
  for source in DATA.rglob('*'):
   rel=source.relative_to(DATA)
   if not source.is_file() or source.is_symlink():continue
   if any(parent.is_symlink() for parent in source.parents if parent!=DATA):continue
   if rel.parts[0]=='.project-resets':continue
   if 'logs' in rel.parts or source.name in ('services.json','service.lock','input.json','app.sqlite-wal','app.sqlite-shm'):continue
   if not include_secrets and (source.name in ('secrets.json','bootstrap-admin.json','.connection-key') or rel.parts[0]=='profiles'):continue
   if not include_results and rel.parts[0]=='runs':continue
   target=stage/rel
   target.parent.mkdir(parents=True,exist_ok=True)
   if rel.as_posix()=='app.sqlite':
    with sqlite3.connect(source) as original,sqlite3.connect(target) as snapshot:original.backup(snapshot)
    if not include_secrets or not include_results:
     with sqlite3.connect(target) as snapshot:
      snapshot.execute("PRAGMA secure_delete=ON")
      if not include_secrets:snapshot.execute("DELETE FROM objects WHERE kind IN ('organization_api_key','mcp_oauth_code','mcp_oauth_access','mcp_oauth_refresh')")
      if not include_results:snapshot.execute("DELETE FROM objects WHERE kind IN ('run','conversation','feedback','home_artifact','home_folder','home_rating','agent_memory')")
      snapshot.commit()
      snapshot.execute("VACUUM")
   else:shutil.copyfile(source,target)
  files=[p for p in stage.rglob('*') if p.is_file()]
  manifest={str(p.relative_to(stage)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
  fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
  with os.fdopen(fd,'wb') as output,zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED,strict_timestamps=False) as z:
   z.writestr('backup-manifest.json',json.dumps({'version':1,'engine':'0.18.0','files':manifest,'includes_secrets':include_secrets,'includes_results':include_results}))
   for p in files:z.write(p,'data/'+str(p.relative_to(stage)))
 print('Backup verified files:',len(files))


def restore(src):
 ensure_stopped()
 temp=DATA.with_name(DATA.name+'.restore-candidate')
 if temp.exists():raise SystemExit('Restore candidate already exists; inspect before retry')
 temp.mkdir(parents=True,mode=0o700)
 try:
  with zipfile.ZipFile(src) as z:
   meta=json.loads(z.read('backup-manifest.json'))
   if meta['version']!=1 or meta['engine']!='0.18.0':raise ValueError('Unsupported backup')
   for name,sha in meta['files'].items():
    rel=Path(name)
    if rel.is_absolute() or '..' in rel.parts:raise ValueError('Unsafe archive path')
    data=z.read('data/'+name)
    if hashlib.sha256(data).hexdigest()!=sha:raise ValueError('Checksum mismatch: '+name)
    p=temp/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);os.chmod(p,0o600)
  # Native profiles contain application-managed DuckDB paths: rebind after relocation.
  secrets_path=temp/'secrets.json'
  if secrets_path.exists():
   secrets=json.loads(secrets_path.read_text())
   for key,c in secrets.items():
    if key.startswith('conn:') and c.get('format')=='duckdb':c['url']=str((DATA/'projects'/key[5:]/'database').resolve())
   secrets_path.write_text(json.dumps(secrets))
   import yaml
   for profile in (temp/'profiles').glob('*/profiles.yml'):
    cfg=yaml.safe_load(profile.read_text())
    for pid,info in cfg.get('profiles',{}).items():
     if info.get('format')=='duckdb':info['url']=str((DATA/'projects'/pid/'database').resolve())
    profile.write_text(yaml.safe_dump(cfg,sort_keys=False))
  previous=DATA.with_name(DATA.name+'.before-restore')
  if previous.exists():raise ValueError('Previous restore snapshot exists; inspect it first')
  if DATA.exists():DATA.rename(previous)
  try:temp.rename(DATA)
  except:
   if previous.exists():previous.rename(DATA)
   raise
  print('Restored; previous data retained at',previous)
 finally:
  if temp.exists():shutil.rmtree(temp)
if __name__=='__main__':
 import argparse
 parser=argparse.ArgumentParser()
 parser.add_argument('action',choices=['backup','restore'])
 parser.add_argument('archive')
 parser.add_argument('--include-secrets',action='store_true')
 parser.add_argument('--include-results',action='store_true')
 args=parser.parse_args()
 if args.action=='restore':
  if args.include_secrets or args.include_results:parser.error('Include options apply to backup only')
  restore(args.archive)
 else:backup(args.archive,args.include_secrets,args.include_results)
