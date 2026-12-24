"""Build a minimal source migration bundle without dependencies or private state."""
from pathlib import Path
import hashlib,json,tarfile,io,zipfile,subprocess,sys
root=Path(__file__).resolve().parents[1]
subprocess.run([sys.executable,str(root/'scripts/package_source.py')],check=True)
records={}
with zipfile.ZipFile(root/'artifacts/wren-context-ui-source.zip') as z:
 for name in z.namelist():
  if name!='SOURCE-MANIFEST.json':records[name]=z.read(name)
manifest={name:hashlib.sha256(data).hexdigest() for name,data in records.items()}
records['MIGRATION-MANIFEST.json']=json.dumps(manifest,indent=2).encode()
dest=root/'artifacts/wren-context-ui-debian-source.tar.gz'
with tarfile.open(dest,'w:gz',compresslevel=9) as t:
 for name,data in sorted(records.items()):
  info=tarfile.TarInfo('wren-context-ui/'+name);info.size=len(data)
  info.mode=0o755 if name.endswith('.sh') or name=='scripts/python' else 0o644
  t.addfile(info,io.BytesIO(data))
with tarfile.open(dest) as t:
 for name,sha in manifest.items():
  assert hashlib.sha256(t.extractfile('wren-context-ui/'+name).read()).hexdigest()==sha,name
  assert not any(p in ['node_modules','.venv','.runtime','.extras','.next','__pycache__'] for p in Path(name).parts)
  assert Path(name).parts[0] not in ['data','work','.git']
print(json.dumps({'status':'passed','file':dest.name,'source_files':len(manifest),'bytes':dest.stat().st_size,'private_state':False},indent=2))
