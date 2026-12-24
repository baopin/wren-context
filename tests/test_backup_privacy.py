import os,json,sqlite3,subprocess,sys,zipfile
from pathlib import Path
from server.storage import ROOT

def test_backup_defaults_and_explicit_full(tmp_path):
 data=tmp_path/"data";data.mkdir()
 (data/"secrets.json").write_text('{"key":"private-token"}')
 (data/"profiles").mkdir()
 (data/"profiles/secret.yml").write_text("password: private-token")
 with sqlite3.connect(data/"app.sqlite") as db:
  db.execute("CREATE TABLE objects(kind TEXT,data TEXT)")
  db.execute("INSERT INTO objects VALUES('run',?)",('{"result":"private-result"}',))
 for full in (False,True):
  archive=tmp_path/("full.zip" if full else "safe.zip")
  cmd=[sys.executable,str(ROOT/"scripts/backup.py"),"backup",str(archive)]
  if full:cmd+=["--include-secrets","--include-results"]
  subprocess.run(cmd,env={**os.environ,"WREN_UI_DATA":str(data)},check=True)
  with zipfile.ZipFile(archive) as z:
   assert ("data/secrets.json" in z.namelist())==full
   assert ("data/profiles/secret.yml" in z.namelist())==full
   raw=z.read("data/app.sqlite")
   assert (b"private-result" in raw)==full
  restored=tmp_path/("restored-full" if full else "restored-safe")
  subprocess.run([sys.executable,str(ROOT/"scripts/backup.py"),"restore",str(archive)],env={**os.environ,"WREN_UI_DATA":str(restored)},check=True)
  assert (restored/"secrets.json").exists()==full
