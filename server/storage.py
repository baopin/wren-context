import os, json, sqlite3, secrets, hashlib, hmac, time, threading
from pathlib import Path
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("WREN_UI_DATA", str(ROOT / "data"))).resolve()
DATA.mkdir(parents=True, exist_ok=True)
os.chmod(DATA,0o700)
LOCK = threading.RLock()

class Problem(Exception):
    def __init__(self, message, status=400, code="invalid_request"):
        self.message, self.status, self.code = message, status, code

def atomic(path, text):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + secrets.token_hex(5) + ".tmp")
    try:
        with tmp.open("x") as f:
            os.chmod(tmp, 0o600); f.write(text); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)

@contextmanager
def db():
    c = sqlite3.connect(DATA / "app.sqlite", timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        yield c; c.commit()
    except:
        c.rollback(); raise
    finally: c.close()

def workspace_id(c, kind, internal):
    # Keep allocated numbers reserved even when an object is archived or removed.
    row = c.execute("SELECT number FROM workspace_ids WHERE kind=? AND internal=?", (kind, internal)).fetchone()
    if row:
        return str(row[0])
    number = c.execute("SELECT COALESCE(MAX(number),9999)+1 FROM workspace_ids").fetchone()[0]
    if number > 99999:
        raise Problem("五位 ID 已分配完毕", 409, "workspace_id_exhausted")
    c.execute("INSERT INTO workspace_ids(kind,internal,number) VALUES(?,?,?)", (kind,internal,number))
    return str(number)


def init():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,name TEXT UNIQUE NOT NULL,role TEXT NOT NULL,salt TEXT NOT NULL,password TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,csrf TEXT NOT NULL,expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS objects(kind TEXT NOT NULL,id TEXT NOT NULL,owner TEXT,project TEXT,data TEXT NOT NULL,PRIMARY KEY(kind,id));
        CREATE TABLE IF NOT EXISTS workspace_ids(
            kind TEXT NOT NULL, internal TEXT NOT NULL, number INTEGER UNIQUE NOT NULL CHECK(number BETWEEN 10000 AND 99999),
            PRIMARY KEY(kind,internal));
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT,at REAL,user_id TEXT,action TEXT,target TEXT);
        """)
        empty = c.execute("SELECT count(*) FROM users").fetchone()[0] == 0
    if empty:
        preset = os.environ.get("WREN_UI_ADMIN_PASSWORD")
        # Preserve explicit provisioning. Unattended installs get per-instance credentials.
        username = "admin" if preset else "owner-" + secrets.token_hex(5)
        password = preset or secrets.token_urlsafe(18)
        user_add(username, password, "admin")
        atomic(DATA / "bootstrap-admin.json", json.dumps({"username":username,"password":password}))
    # A service restart cannot resume an abandoned task safely.
    for r in objects("run"):
        if r["status"] not in ["completed","failed","cancelled","expired"]:
            r.update(status="failed", error={"code":"service_restarted","message":"服务已重启，请重新发起查询"})
            put("run",r,r["owner_id"],r["project_id"])

def bootstrap_owner(name):
    try:
        record = json.loads((DATA / "bootstrap-admin.json").read_text(encoding="utf8"))
        return isinstance(record, dict) and record.get("username") == name
    except (OSError, ValueError):
        return False


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),300000).hex()

def user_add(name,password,role="analyst",connection=None):
    if not name or len(name)>80 or len(password)<12 or role not in ("admin","analyst"):
        raise Problem("用户名、角色或密码不符合要求；密码至少 12 位")
    uid=secrets.token_hex(12);salt=secrets.token_hex(16)
    try:
        values=(uid,name,role,salt,password_hash(password,salt))
        if connection is None:
            with db() as c:c.execute("INSERT INTO users VALUES(?,?,?,?,?)",values)
        else:
            connection.execute("INSERT INTO users VALUES(?,?,?,?,?)",values)
    except sqlite3.IntegrityError:raise Problem("用户名已存在",409)
    return {"id":uid,"name":name,"role":role}

def login(name,password):
    with db() as c:
        row=c.execute("SELECT * FROM users WHERE name=?",(name,)).fetchone()
        salt=row["salt"] if row else "00"*16
        candidate=password_hash(password,salt)
        if not row or not hmac.compare_digest(candidate,row["password"]):raise Problem("用户名或密码错误",401)
        token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(24)
        # Do not create a session from a password checked before a concurrent change.
        created=c.execute("""INSERT INTO sessions SELECT ?,id,?,? FROM users WHERE id=? AND salt=?""",
                          (hashlib.sha256(token.encode()).hexdigest(),csrf,time.time()+86400,row["id"],salt))
        if not created.rowcount:raise Problem("用户名或密码错误",401)
    return token,{"id":row["id"],"name":row["name"],"role":row["role"],"csrf":csrf}

def current(request,admin=False,write=False):
    token=request.cookies.get("wren_session","")
    with db() as c:
        row=c.execute("SELECT u.id,u.name,u.role,s.csrf FROM sessions s JOIN users u ON s.user_id=u.id WHERE s.id=? AND s.expires>?",(hashlib.sha256(token.encode()).hexdigest(),time.time())).fetchone()
    if not row:raise Problem("请先登录",401,"unauthenticated")
    u=dict(row)
    if admin and u["role"]!="admin":raise Problem("需要管理员权限",403,"forbidden")
    if write and not hmac.compare_digest(request.headers.get("x-csrf-token",""),u["csrf"]):raise Problem("请求校验失败",403,"csrf")
    return u

def audit(user,action,target):
    with db() as c:c.execute("INSERT INTO audit(at,user_id,action,target) VALUES(?,?,?,?)",(time.time(),user,action,target))

def put(kind,data,owner=None,project=None):
    with db() as c:
        if kind in ("project","organization"):
            c.execute("BEGIN IMMEDIATE")
            data["public_id"]=workspace_id(c,kind,data["id"])
        c.execute("INSERT OR REPLACE INTO objects VALUES(?,?,?,?,?)",(kind,data["id"],owner,project,json.dumps(data,ensure_ascii=False)))

def get(kind,id):
    with db() as c:row=c.execute("SELECT data FROM objects WHERE kind=? AND id=?",(kind,id)).fetchone()
    if not row:raise Problem("对象不存在或不可访问",404,"not_found")
    return json.loads(row[0])

def objects(kind,owner=None,project=None):
    sql="SELECT data FROM objects WHERE kind=?";params=[kind]
    if owner is not None:sql+=" AND owner=?";params.append(owner)
    if project is not None:sql+=" AND project=?";params.append(project)
    with db() as c:return [json.loads(x[0]) for x in c.execute(sql,params)]

def delete(kind,id):
    with db() as c:c.execute("DELETE FROM objects WHERE kind=? AND id=?",(kind,id))

def secret(id,value=None):
    path=DATA/"secrets.json"
    with LOCK:
        d=json.loads(path.read_text()) if path.exists() else {}
        record = d.get(id,{}) if value is None else value
        if id.startswith("conn:") and record and record.get("format") != "duckdb":
            from cryptography.fernet import Fernet
            key=DATA/".connection-key"
            if value is not None and not key.exists():
                atomic(key,Fernet.generate_key().decode())
            if value is not None:
                record={"encrypted":Fernet(key.read_bytes()).encrypt(json.dumps(value).encode()).decode()}
            elif "encrypted" in record:
                return json.loads(Fernet(key.read_bytes()).decrypt(record["encrypted"].encode()))
        if value is not None:
            d[id]=record
            atomic(path,json.dumps(d,ensure_ascii=False))
            return value
        return record


_last_sweep=0
def retention():
    try:return get('settings','retention')
    except Problem:return {'id':'retention','result_days':7,'metadata_days':30}

def result_days(project):
    maximum=retention()["result_days"]
    if os.getenv("WREN_REVIEW_LAB")!="1":
        return maximum
    org=project.get("organization_id","default")
    try:
        days=get("review_retention",org)["days"]
    except Problem:
        return maximum
    return min(days,maximum)

def sweep(force=False):
    with LOCK:
        return _sweep(force)

def _sweep(force):
    global _last_sweep
    now=time.time()
    if not force and now-_last_sweep<60:return
    _last_sweep=now;cfg=retention()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute("DELETE FROM objects WHERE kind IN ('mcp_oauth_code','mcp_oauth_access','mcp_oauth_refresh') "
                  "AND json_extract(data,'$.expires')<=?",(now,))
        c.execute("DELETE FROM objects WHERE kind='project_api_call' AND json_extract(data,'$.created_at')<?",
                  (now-cfg['metadata_days']*86400,))
        rows=c.execute("SELECT id,data FROM objects WHERE kind='run'").fetchall()
        for row in rows:
            r=json.loads(row['data'])
            if r['status'] not in ['completed','failed','cancelled','expired','clarifying']:continue
            if r.get('deleted') or now-r['created_at']>cfg['metadata_days']*86400:
                from .jobs import PROCS
                if row['id'] in PROCS:continue
                c.execute("DELETE FROM objects WHERE kind='run' AND id=?",(row['id'],));continue
            if (r.get('result') or {}).get('expires_at',now+1)<=now:
                from .jobs import trace_kind
                r.setdefault("trace_kind", trace_kind(r, r["result"]))
                r.pop('result',None);r['result_expired']=True
                for e in r.get('events',[]):e.get('payload',{}).pop('result',None)
                c.execute("UPDATE objects SET data=? WHERE kind='run' AND id=?",(json.dumps(r,ensure_ascii=False),row['id']))

        for row in c.execute("SELECT id,data FROM objects WHERE kind='feedback'").fetchall():
            feedback=json.loads(row['data'])
            if now-feedback['created_at']>cfg['metadata_days']*86400:
                c.execute("DELETE FROM objects WHERE kind='feedback' AND id=?",(row['id'],))
            elif (feedback.get('result') or {}).get('expires_at',now+1)<=now:
                feedback.pop('result',None)
                c.execute("UPDATE objects SET data=? WHERE kind='feedback' AND id=?",(json.dumps(feedback,ensure_ascii=False),row['id']))
        # Drop dependent copies within the same transaction as the expired result.
        for row in c.execute("SELECT id,data FROM objects WHERE kind='review_workspace'").fetchall():
            from .review import purge
            book=json.loads(row["data"])
            queued=set(book["queue"])
            valid={v["id"] for v in c.execute("""SELECT id FROM objects WHERE kind='run' AND project=?
                 AND NOT COALESCE(json_extract(data,'$.deleted'),0)
                 AND json_extract(data,'$.result.expires_at')>?""",(row["id"],now))}
            count=purge({"id":row["id"]},book,now,valid)
            if count["removed"]:
                c.executemany("INSERT INTO audit(at,user_id,action,target) VALUES(?,?,?,?)",
                              [(now,"system","review.reminder.expired",key)
                               for key in queued-book["queue"].keys()])
                c.execute("UPDATE objects SET data=? WHERE kind='review_workspace' AND id=?",(json.dumps(book),row["id"]))
                c.execute("INSERT INTO audit(at,user_id,action,target) VALUES(?,?,?,?)",
                          (now,"system","review.expired",row["id"]))
