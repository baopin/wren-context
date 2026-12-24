import hashlib,json,time,datetime,concurrent.futures
from pathlib import Path
from decimal import Decimal,InvalidOperation
import httpx
import argparse
parser=argparse.ArgumentParser()
parser.add_argument("cases",type=Path)
parser.add_argument("output",type=Path)
parser.add_argument("--base",default="http://127.0.0.1:3018/api")
parser.add_argument("--data",type=Path,default=Path("data"))
args=parser.parse_args()
file=args.cases
cases=json.loads(file.read_text())
a=json.loads((args.data/"bootstrap-admin.json").read_text())
c=httpx.Client(base_url=args.base,trust_env=False,timeout=20)
r=c.post("/auth/login",json={"name":a["username"],"password":a["password"]});r.raise_for_status()
c.headers["X-CSRF-Token"]=r.json()["csrf"]
project=next(x for x in c.get("/projects").json() if x["name"]=="销售演示（合成数据）")
provider=c.get("/settings/model")
provider.raise_for_status()
provider=provider.json()
if not provider["configured"] or not provider["revision"]:
    raise RuntimeError("Configured and revisioned live model is required")
settings={"temperature":0,"max_tokens":2000}
if provider["base_url"].rstrip("/")=="https://api.deepseek.com/v1" and provider["model"]=="deepseek-flash":
    settings.update(max_tokens=4096,thinking={"type":"disabled"})
settings["timeout_seconds"]=provider["timeout_seconds"]

def normalize(rows):
 def norm(x):
    try:return Decimal(str(x))
    except InvalidOperation:return x
 return [[norm(x) for x in row] for row in rows]
def run(pair):
 i,case=pair
 r=c.post("/runs",json={"project_id":project["id"],"mode":"ask","question":case["question"],"expected_release_id":project["active_release_id"]})
 r.raise_for_status();rid=r.json()["id"]
 deadline=time.monotonic()+215
 while time.monotonic()<deadline:
    r=c.get("/runs/"+rid);r.raise_for_status();item=r.json()
    if item["status"] in ("completed","clarifying","failed","expired","cancelled"):break
    time.sleep(.5)
 result=item.get("result",{});kind=case["kind"];status=item["status"]
 passed=(status=="completed" and normalize(result.get("rows",[]))==normalize(case["expected"])) if kind=="answer" else (status=="clarifying" and bool(item.get("clarification")) if kind=="clarify" else item.get("error",{}).get("code")=="unsupported_question")
 return {"index":i+1,**case,"model":provider["model"],"settings":settings,"project_id":project["id"],"case_set_sha256":hashlib.sha256(file.read_bytes()).hexdigest(),"release":item["release_id"],"model_revision":item["model_revision"],"at":item["created_at"],"status":status,"sql":result.get("sql"),"rows":result.get("rows"),"clarification":item.get("clarification"),"error":item.get("error"),"passed":passed}
with concurrent.futures.ThreadPoolExecutor(2) as pool,args.output.open("x") as out:
 for row in pool.map(run,enumerate(cases)):
    out.write(json.dumps(row,ensure_ascii=False)+"\n");out.flush()
