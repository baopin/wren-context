"""Reproduce the tested runtime on this Alpine/Linux 3.10 environment.
Downloads are hash-checked against committed lock metadata; no system writes.
"""
import concurrent.futures,hashlib,io,json,os,stat,subprocess,sys,tarfile,urllib.request,zipfile
from pathlib import Path
R=Path(__file__).resolve().parents[1]
if (R/'data/services.json').exists():raise SystemExit('Stop application before bootstrapping runtime')
(R/'scripts/python').chmod(0o755)
cache=R/'work/downloads';cache.mkdir(parents=True,exist_ok=True)
root=R/'.runtime/compat';root.mkdir(parents=True,exist_ok=True)
def read(p):return json.loads((R/p).read_text())
def fetch(url,path,digest):
 if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest()==digest:return path
 part=path.with_suffix(path.suffix+'.part');path.parent.mkdir(parents=True,exist_ok=True)
 with urllib.request.urlopen(url,timeout=60) as src,part.open('wb') as dst:
  while data:=src.read(1024*1024):dst.write(data)
 if hashlib.sha256(part.read_bytes()).hexdigest()!=digest:raise RuntimeError('Checksum mismatch: '+path.name)
 part.replace(path);return path

def extract(t,dest):
 for m in t.getmembers():
  if m.issym() and m.linkname.startswith('/'):
   m.linkname=os.path.relpath(dest/m.linkname.lstrip('/'),(dest/m.name).parent)
  t.extract(m,dest,filter='data')

packages=read('config/runtime-packages.lock.json')['debian']
def package(item):
 n,f=item;p=fetch('https://deb.debian.org/debian/'+f['filename'],cache/'bullseye'/Path(f['filename']).name,f['sha256']);return n,p
with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
 for name,p in pool.map(package,packages.items()):
  data=p.read_bytes();pos=8
  while pos<len(data):
   h=data[pos:pos+60];size=int(h[48:58]);n=h[:16].decode().strip().rstrip('/');body=data[pos+60:pos+60+size];pos+=60+size+size%2
   if n.startswith('data.tar'):
    with tarfile.open(fileobj=io.BytesIO(body),mode='r:*') as t:extract(t,root)
    break
py=read('config/python-runtime.lock.json');p=fetch(py['url'],cache/py['name'],py['sha256'])
with tarfile.open(p) as t:extract(t,R/'.runtime')
loader=root/'lib/x86_64-linux-gnu/ld-linux-x86-64.so.2';libs=str(R/'.runtime/python/lib')+':'+str(root/'lib/x86_64-linux-gnu')+':'+str(root/'usr/lib/x86_64-linux-gnu')
patch=root/'usr/bin/patchelf'
for exe in [R/'.runtime/python/bin/python3.12',*list((root/'usr/lib/postgresql/13/bin').glob('*')),root/'usr/bin/redis-server',root/'usr/bin/redis-cli']:
 if exe.is_file() and exe.read_bytes()[:4]==b'\x7fELF':
  subprocess.run([str(loader),'--library-path',libs,str(patch),'--set-interpreter',str(loader),'--force-rpath','--set-rpath',libs,str(exe)],check=True)
# Private PostgreSQL tests use GMT and never depend on a cross-project tzdata alias.
python=R/'.runtime/python/bin/python3.12'
subprocess.run([str(python),'-m','venv','--without-pip',str(R/'.venv')],check=True)
# Load private libstdc++ for Python wheels on this musl host; do not pass it to Node.
site=R/'.venv/lib/python3.12/site-packages/sitecustomize.py'
site.write_text("import os,ctypes\nfrom pathlib import Path\nR=Path(__file__).resolve().parents[4]\nD=R/'.runtime/compat'\nlibs=str(D/'lib/x86_64-linux-gnu')+':'+str(D/'usr/lib/x86_64-linux-gnu')\nos.environ['LD_LIBRARY_PATH']=libs\nctypes.CDLL(str(D/'usr/lib/x86_64-linux-gnu/libstdc++.so.6'),mode=ctypes.RTLD_GLOBAL)\n")
u=read('config/uv.lock.json');metadata=json.load(urllib.request.urlopen('https://pypi.org/pypi/uv/'+u['name'].split('-')[1]+'/json',timeout=30))
asset=next(x for x in metadata['urls'] if x['filename']==u['name']);p=fetch(asset['url'],cache/u['name'],u['sha256'])
with zipfile.ZipFile(p) as z:
 n=next(n for n in z.namelist() if n.endswith('/uv'));uv=R/'work/uv';uv.write_bytes(z.read(n));uv.chmod(0o755)
env={**os.environ,'UV_CACHE_DIR':str(R/'work/uv-cache'),'UV_LINK_MODE':'copy'}
subprocess.run([str(uv),'pip','install','--python',str(R/'.venv/bin/python'),'-r',str(R/'requirements.lock')],env=env,check=True)
print('Private runtime ready. Run npm ci --prefix web --legacy-peer-deps, then build the frontend.')
