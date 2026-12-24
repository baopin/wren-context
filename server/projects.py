from . import sources
import json, hashlib, re, shutil, time, secrets, tempfile
from pathlib import Path
from . import release_checks,knowledge_retrieval,settings_data,project_access
import yaml
from .storage import DATA, ROOT, LOCK, Problem, atomic, get, put, objects, secret, audit, db, workspace_id

KINDS={"models","views","cubes"}
DEFAULT_ORGANIZATION={"id":"default","name":"默认组织"}
NAME=re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,79}$")
def namecheck(name):
    if not isinstance(name,str) or not NAME.fullmatch(name):raise Problem("名称必须由字母、数字、下划线组成，且不能以数字开头")
    return name
def path_for(pid,release=None):
    p=DATA/"projects"/pid
    if release:
        if not re.fullmatch(r"[0-9a-f]{16}",release):raise Problem("无效版本")
        return p/"releases"/release
    return p/"source"
def project_visible(p,u):
    return not p.get("archived") and project_access.role(p,u) is not None

def initialize_workspace_ids():
    # Backfill legacy records in place. Internal keys, ownership and file paths stay unchanged.
    with LOCK, db() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("INSERT OR IGNORE INTO objects(kind,id,data) VALUES('organization',?,?)",
                  (DEFAULT_ORGANIZATION["id"],json.dumps(DEFAULT_ORGANIZATION,ensure_ascii=False)))
        rows=c.execute("SELECT kind,id,data FROM objects WHERE kind IN ('organization','project') ORDER BY kind,id").fetchall()
        for kind,internal,raw in rows:
            value=json.loads(raw)
            number=workspace_id(c,kind,internal)
            if value.get("public_id")!=number:
                value["public_id"]=number
                c.execute("UPDATE objects SET data=? WHERE kind=? AND id=?",
                          (json.dumps(value,ensure_ascii=False),kind,internal))


def check_project_name(name, organization_id, exclude=None):
    name=settings_data.bounded_text(name,100,"项目名称",required=True)
    if any(p["id"]!=exclude and not p.get("archived") and p.get("organization_id","default")==organization_id
           and p["name"].casefold()==name.casefold() for p in objects("project")):
        raise Problem("该组织中已存在同名项目",409,"project_exists")
    return name


def organization_records():
    entries = objects("organization")
    default = next((item for item in entries if item["id"] == DEFAULT_ORGANIZATION["id"]), DEFAULT_ORGANIZATION)
    others = sorted((item for item in entries if item["id"] != default["id"]), key=lambda item: item["name"].casefold())
    return [default, *others]


def organizations(u):
    items=organization_records()
    if u["role"]=="admin":
        return items
    visible={p.get("organization_id",DEFAULT_ORGANIZATION["id"]) for p in objects("project") if project_visible(p,u)}
    visible.update(item["organization_id"] for item in objects("organization_member") if item["user_id"]==u["id"])
    return [item for item in items if item["id"] in visible]

def checked_timezone(value):
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    if not isinstance(value, str) or len(value) > 100:
        raise Problem("无效时区")
    try:
        ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError):
        raise Problem("无效时区")
    return value


def ensure_default_project(organization, actor=None):
    # Persist the identity separately from editable names and data source settings.
    with LOCK:
        oid = organization["id"]
        for project in objects("project"):
            if project.get("organization_id", "default") == oid and not project.get("archived") and (
                project.get("is_default") or project["name"] == "Default Project"
            ):
                return status(project)
        return create("Default Project", owner=actor, organization_id=oid, is_default=True,
                      timezone=organization.get("timezone", "Asia/Shanghai"), response_language="zh-CN")


def create_organization(name,actor,timezone="Asia/Shanghai"):
    name=settings_data.bounded_text(name,60,"组织名称",required=True)
    with LOCK:
        if any(item["name"].casefold()==name.casefold() for item in organization_records()):
            raise Problem("组织名称已存在",409,"organization_exists")
        organization={"id":secrets.token_hex(12),"name":name,"timezone":checked_timezone(timezone)}
        put("organization",organization,actor)
        try:
            default = ensure_default_project(organization,actor)
        except Exception:
            with db() as conn:
                conn.execute("DELETE FROM objects WHERE kind='organization' AND id=?", (organization["id"],))
            raise
    audit(actor,"create_organization",organization["id"])
    return {**organization,"default_project":default}


def rename_organization(organization_id, name, actor):
    name = settings_data.bounded_text(name, 60, "组织名称", required=True)
    with LOCK:
        entries = organization_records()
        current = next((item for item in entries if item["id"] == organization_id), None)
        if current is None:
            raise Problem("组织不存在", 404, "not_found")
        if any(item["id"] != organization_id and item["name"].casefold() == name.casefold() for item in entries):
            raise Problem("组织名称已存在", 409, "organization_exists")
        if name == current["name"]:
            return current
        current = {**current, "name": name}
        put("organization", current)
        audit(actor, "rename_organization", organization_id)
    return current


def access(pid,u,write=False):
    p=get("project",pid)
    if not project_visible(p,u):raise Problem("项目不存在或不可访问",404)
    if write:project_access.require(p,u,owner=True)
    return p
def digest(root):
    h=hashlib.sha256()
    for p in sorted(root.rglob("*")):
        rel=p.relative_to(root)
        if any(x.startswith(".") for x in rel.parts) or rel.parts[0]=="target":continue
        if p.is_symlink():raise Problem("项目源文件不能使用软链接")
        if p.is_file():
            if p.stat().st_size>1024*1024:raise Problem("单个定义文件超过 1 MiB")
            h.update(str(rel).encode());h.update(p.read_bytes())
    return h.hexdigest()
def revision(pid):return digest(path_for(pid))
def check_revision(pid,rev):
    current=revision(pid)
    if not rev or rev!=current:
        raise Problem("项目已变化，请比较当前定义后重新保存。提交修订："+str(rev)+"；当前修订："+current,409,"revision_conflict")
def load_yaml(p,default=None):
    if not p.exists():return default
    try:return yaml.safe_load(p.read_text())
    except yaml.YAMLError as e:raise Problem("YAML 格式错误："+str(e)[:400])
def save_yaml(p,v):atomic(p,yaml.safe_dump(v,allow_unicode=True,sort_keys=False))
def status(p):
    root=path_for(p["id"]);rev=digest(root)
    return {"organization_id":DEFAULT_ORGANIZATION["id"],**p,"draft_revision":rev,"changed":rev!=p.get("published_revision"),"connection_configured":bool(secret("conn:"+p["id"])),"external_change":bool(p.get("last_ui_revision") and rev!=p["last_ui_revision"])}
def init_source(root,pid,name,source):
    for d in ["models","views","cubes","knowledge/rules","knowledge/sql","knowledge/glossary","knowledge/metrics","knowledge/caveats"]:(root/d).mkdir(parents=True)
    save_yaml(root/"wren_project.yml",{"schema_version":5,"name":name,"catalog":"wren","schema":"public","data_source":sources.dialect(source),"profile":pid})
    save_yaml(root/"relationships.yml",{"relationships":[]});save_yaml(root/"knowledge/knowledge.yml",{"schema_version":1})

def create(name,source="postgres",owner=None,organization_id=DEFAULT_ORGANIZATION["id"], *,
           project_type="agent", timezone="UTC", response_language="", is_default=False, unique_name=False):
    if project_type not in ("agent","classic"):
        raise Problem("无效项目类型")
    checked_timezone(timezone)
    settings_data.project_preferences({"response_language":response_language})
    if not isinstance(organization_id,str):
        raise Problem("无效组织")
    if organization_id!=DEFAULT_ORGANIZATION["id"]:
        get("organization",organization_id)
    if not isinstance(name,str) or not name.strip() or len(name)>100:raise Problem("请输入项目名称")
    if source not in [*sources.DRIVERS,"duckdb"]:raise Problem("数据源类型无效")
    if unique_name:name=check_project_name(name,organization_id)
    pid=secrets.token_hex(12)
    root=path_for(pid)
    name=name.strip()
    init_source(root,pid,name,source)
    p={"id":pid,"name":name,"organization_id":organization_id,"data_source":source,"members":[],"created_at":time.time(),"active_release_id":None,"published_revision":None,"archived":False,"timezone":"UTC"}
    p.update(timezone=timezone, response_language=response_language, project_type=project_type, is_default=is_default)
    from .organization_mcp import preferences
    with LOCK:
        p["mcp_exposed"]=preferences(organization_id)["default_exposed"]
        p["last_ui_revision"]=digest(root)
        put("project",p,owner,pid)
        return status(p)
def published_source(pid,release_id,ref):
    root=path_for(pid,release_id).resolve()
    get("release",pid+":"+release_id)
    relative=Path(ref)
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        raise Problem("无效发布文件路径",404)
    if relative.parts[0] not in {"models","views","cubes","knowledge","relationships.yml","instructions.md"}:
        raise Problem("发布定义不可访问",404)
    path=(root/relative).resolve()
    if not path.is_relative_to(root) or not path.is_file() or path.suffix not in {".md",".yml",".sql"}:
        raise Problem("发布定义不可访问",404)
    if path.stat().st_size>1024*1024:raise Problem("发布文件超过读取上限",413)
    return {"source_ref":relative.as_posix(),"revision":release_id,"text":path.read_text()}

def validate_query_scope(pid,release_id,scope):
    if scope is None:return None
    if not isinstance(scope,dict) or scope.get("kind") not in ("model","metric"):
        raise Problem("提问范围无效")
    name=namecheck(scope.get("name"))
    root=path_for(pid,release_id)
    if scope["kind"]=="model":
        manifest=json.loads((root/"target/mdl.json").read_text())
        exists=any(item["name"]==name for item in manifest.get("models",[]))
    else:exists=(root/"knowledge/metrics"/(name+".md")).is_file()
    if not exists:raise Problem("提问范围不在当前发布版本内",409,"scope_unpublished")
    return {"kind":scope["kind"],"name":name}

def project_health(pid):
    p=get("project",pid)
    release_id=p.get("active_release_id")
    connection="untested" if secret("conn:"+pid) else "unconfigured"
    try:check=get("connection_check",pid)
    except Problem:check={}
    if connection!="unconfigured" and check and check.get("revision")==p.get("connection_revision"):connection=check["state"]
    if release_id:
        release=get("release",pid+":"+release_id)
        retrieval=release.get("retrieval")
        if not isinstance(retrieval,dict):retrieval={"state":"legacy","mode":"auto"}
        elif retrieval.get("state")=="ready" and not (path_for(pid,release_id)/knowledge_retrieval.INDEX).is_file():
            retrieval={**retrieval,"state":"missing"}
    else:retrieval={"state":"unpublished"}
    return {"engine":"0.18.0","release_id":release_id,"connection":connection,"retrieval":retrieval}

def browse(pid):
    root=path_for(pid);p=get("project",pid)
    docs={}
    for kind in KINDS:
        docs[kind]=[]
        for f in sorted((root/kind).glob("*/metadata.yml")):
            obj=load_yaml(f,{})
            if kind=="views" and (f.parent/"sql.yml").exists():obj.update(load_yaml(f.parent/"sql.yml",{}))
            if kind=="models" and (f.parent/"ref_sql.sql").exists():obj["ref_sql"]=(f.parent/"ref_sql.sql").read_text()
            docs[kind].append({"key":f.parent.name,"definition":obj,"yaml":yaml.safe_dump(obj,allow_unicode=True,sort_keys=False)})
    knowledge=[]
    knowledge_folders=[]
    for f in sorted((root/"knowledge").rglob("*")):
        relative=f.relative_to(root/"knowledge")
        if any(part.startswith(".") for part in relative.parts) or f.is_symlink():continue
        if f.is_dir():
            knowledge_folders.append(relative.as_posix());continue
        if not f.is_file() or not (f.name.endswith(".md") or f.name.endswith(".md.disabled")):continue
        knowledge.append({"path":str(f.relative_to(root/"knowledge")).removesuffix(".disabled"),"content":f.read_text(),"disabled":f.name.endswith(".disabled")})
    # A generic DuckDB fixture can hold arbitrary tables, including the small synthetic demo.
    # Only sample setup persists the dataset identity used for modeling and starter questions.
    sample_dataset = p.get("sample_dataset") if p.get("setup_source") == "sample" else None
    return {**status(p),**docs,"sample_dataset":sample_dataset,"health":project_health(pid),"relationships":(load_yaml(root/"relationships.yml",{}) or {}).get("relationships",[]),"knowledge":knowledge,"knowledge_folders":knowledge_folders,"project_yaml":(root/"wren_project.yml").read_text(),"retrieval_settings":knowledge_retrieval.settings(root),"regression_yaml":(root/release_checks.FILE_NAME).read_text() if (root/release_checks.FILE_NAME).exists() else "cases: []\n"}
def validate_entity_shape(kind,value):
    if kind=="models":
        columns=value.get("columns",[])
        if not isinstance(columns,list):
            raise Problem("columns 必须为字段数组",400,"invalid_definition")
        names=set()
        for i,column in enumerate(columns):
            if not isinstance(column,dict) or not isinstance(column.get("name"),str) or not column["name"].strip() or not isinstance(column.get("type"),str) or not column["type"].strip():
                raise Problem(f"columns[{i}] 必须含字段名称和类型",400,"invalid_definition")
            if column["name"] in names:
                raise Problem(f"columns[{i}] 字段名重复",400,"invalid_definition")
            names.add(column["name"])
            if column.get("is_calculated"):
                expression = column.get("expression")
                if not isinstance(expression, str) or not expression.strip():
                    raise Problem(f"columns[{i}].expression 缺少表达式",400,"invalid_definition")
                from sqlglot import parse, exp
                from sqlglot.errors import ParseError
                try:
                    statements = parse(f"SELECT {expression}", read="postgres")
                except ParseError as exc:
                    raise Problem(f"columns[{i}].expression 表达式语法无效",400,"invalid_definition") from exc
                if (len(statements) != 1 or not isinstance(statements[0], exp.Select)
                        or len(statements[0].expressions) != 1 or statements[0].args.get("from_")):
                    raise Problem(f"columns[{i}].expression 必须为单个计算表达式",400,"invalid_definition")
        if not value.get("table_reference") and not value.get("ref_sql"):
            raise Problem("模型必须指定物理表或 ref_sql",400,"invalid_definition")
    elif kind=="views" and (not isinstance(value.get("statement"),str) or not value["statement"].strip()):
        raise Problem("statement 必须为非空视图 SQL",400,"invalid_definition")
    elif kind=="cubes":
        for key in ("dimensions","measures"):
            if key in value and not isinstance(value[key],(list,dict)):
                raise Problem(f"{key} 必须为对象或数组",400,"invalid_definition")

def definition_impacts(pid,kind,key,fields):
    if kind not in KINDS|{"relationships"}:raise Problem("未知对象类型")
    namecheck(key)
    if not isinstance(fields,list) or len(fields)>200 or any(not isinstance(x,str) or len(x)>128 for x in fields):
        raise Problem("影响检查字段无效")
    root=path_for(pid)
    targets=fields or [key]
    pattern=re.compile(r"(?<![A-Za-z0-9_])(?:"+"|".join(re.escape(x) for x in targets)+r")(?![A-Za-z0-9_])")
    matches=[]
    for file in sorted(root.rglob("*")):
        relative=file.relative_to(root)
        if not file.is_file() or file.is_symlink() or any(part.startswith(".") or part=="target" for part in relative.parts):
            continue
        if file.suffix not in (".yml",".sql",".md") or file.stat().st_size>1024*1024:continue
        if not fields and relative.parts[:2]==(kind,key):continue
        if kind=="relationships" and relative.as_posix()=="relationships.yml":continue
        if pattern.search(file.read_text()):matches.append(relative.as_posix())
    return matches

def import_source_models(pid, definitions, available, base):
    """Apply newly discovered relationships and models as one validated draft."""
    from .foreign_keys import imported_relationships
    with LOCK:
        check_revision(pid, base)
        root = path_for(pid)
        project = browse(pid)
        models = {row["key"]:row["definition"] for row in project["models"]}
        added = set()
        for definition in definitions:
            name = namecheck(definition["name"])
            if name in models:
                raise Problem("模型名称重复："+name, 409)
            validate_entity_shape("models", definition)
            models[name] = definition
            added.add(name)
        existing = project["relationships"]
        new = imported_relationships(available, models, added, existing)
        if not added:
            return project
        def apply(folder):
            for definition in definitions:
                save_yaml(folder/"models"/definition["name"]/"metadata.yml", definition)
            if new:
                save_yaml(folder/"relationships.yml", {"relationships":existing + new})
        with tempfile.TemporaryDirectory(prefix="import-validation-", dir=root.parent) as scratch:
            candidate = Path(scratch)/"source"
            shutil.copytree(root, candidate, ignore=shutil.ignore_patterns("target", ".wren", ".env"))
            apply(candidate)
            validate_draft_entity(candidate, project["data_source"], "models", definitions[0]["name"])
        check_revision(pid, base)
        apply(root)
        mark_ui(pid)
        return browse(pid)


def edit_entity(pid,kind,key,value,base):
    if kind not in KINDS:raise Problem("未知对象类型")
    namecheck(key)
    if not isinstance(value,dict):raise Problem("定义必须是对象")
    if value.get("name")!=key:raise Problem("定义的 name 必须与对象名称一致")
    with LOCK:
        check_revision(pid,base)
        validate_entity_shape(kind,value)
        source = path_for(pid)
        with tempfile.TemporaryDirectory(prefix="draft-validation-", dir=source.parent) as scratch:
            candidate = Path(scratch) / "source"
            shutil.copytree(source, candidate, ignore=shutil.ignore_patterns("target", ".wren", ".env"))
            write_entity(candidate, kind, key, value)
            validate_draft_entity(candidate, get("project", pid)["data_source"], kind, key)
            check_revision(pid, base)
            write_entity(source, kind, key, value)
            mark_ui(pid)
    return browse(pid)

def write_entity(root, kind, key, value):
    folder = root / kind / key
    save_yaml(folder / "metadata.yml", value)
    # The native loader gives these legacy sidecars priority over metadata.
    if kind == "views":
        (folder / "sql.yml").unlink(missing_ok=True)
    if kind == "models":
        (folder / "ref_sql.sql").unlink(missing_ok=True)

def validate_draft_entity(root, source, kind, key):
    from .runtime import check_sql, engine
    from wren.context import build_json, validate_project
    try:
        errors = [str(issue) for issue in validate_project(root) if issue.level == "error"]
        if errors:
            raise Problem("; ".join(errors)[:1200], 400, "invalid_definition")
        manifest = build_json(root)
        if kind in ("models", "views"):
            # Use Wren's planner to validate expressions without connecting to the data source.
            atomic(root / "target/mdl.json", json.dumps(manifest, ensure_ascii=False))
            eng, _ = engine(root, source, {})
            try:
                sql = check_sql(f'SELECT * FROM "{key}"', source, manifest)
                eng.dry_plan(sql)
            except Exception as exc:
                # A relationship can be added in a separate draft edit. Publishing still requires it.
                message = str(exc)
                missing_link = re.search(r"source column not found: ([A-Za-z_][A-Za-z0-9_]*)", message)
                pending_path = missing_link and any(
                    re.search(r"\." + re.escape(missing_link[1]) + r"\.", str(column.get("expression", "")))
                    for model in manifest.get("models", []) for column in model.get("columns", [])
                )
                if kind != "models" or ("relationship not found:" not in message and not pending_path):
                    raise
            finally:
                eng.close()
    except Problem:
        raise
    except Exception as exc:
        raise Problem(f"定义未通过 Wren 校验：{str(exc)[:800]}", 400, "invalid_definition") from exc
def delete_entity(pid,kind,key,base):
    if kind not in KINDS:raise Problem("未知对象类型")
    namecheck(key)
    with LOCK:
        check_revision(pid,base);target=path_for(pid)/kind/key
        if not target.exists():raise Problem("对象不存在",404)
        others=[]
        for f in path_for(pid).rglob("*"):
            if f.is_file() and target not in f.parents and f.suffix in [".yml",".sql"]:
                if re.search(r"(?<![A-Za-z0-9_])"+re.escape(key)+r"(?![A-Za-z0-9_])",f.read_text()):others.append(str(f.relative_to(path_for(pid))))
        if others:raise Problem("对象仍被引用，请先处理："+", ".join(others),409,"referenced")
        shutil.rmtree(target)
    mark_ui(pid)
    return browse(pid)
def relationships(pid,value,base):
    if not isinstance(value,list):raise Problem("关系定义必须是数组")
    names=set()
    for r in value:
        if not isinstance(r,dict):raise Problem("每个关系必须是对象")
        n=namecheck(r.get("name"))
        if n in names:raise Problem("关系名重复")
        names.add(n)
    with LOCK:check_revision(pid,base);save_yaml(path_for(pid)/"relationships.yml",{"relationships":value})
    mark_ui(pid)
    return browse(pid)
def knowledge_relative(path,file=False):
    if not isinstance(path,str) or len(path)>400:raise Problem("无效知识路径")
    parts=path.split("/")
    if not 1<=len(parts)<=8:raise Problem("无效知识路径")
    if file:
        if not re.fullmatch(r"[\w][\w .-]{0,119}\.md",parts[-1]):raise Problem("无效知识文件名")
    for directory in parts[:-1] if file else parts:
        if not re.fullmatch(r"[\w][\w -]{0,78}[\w]|[\w]",directory):
            raise Problem("文件夹名称最多 80 字，可使用字母、数字、中文、下划线、连字符和内部空格")
    return Path(*parts)

def knowledge_target(pid,relative):
    current=path_for(pid)/"knowledge"
    if current.is_symlink():raise Problem("无效知识路径")
    for part in relative.parts:
        current=current/part
        if current.is_symlink():raise Problem("无效知识路径")
    return current


def create_knowledge_folder(pid,path,base):
    relative=knowledge_relative(path)
    with LOCK:
        check_revision(pid,base)
        folder=knowledge_target(pid,relative)
        if folder.exists():raise Problem("文件夹已存在",409)
        if len(relative.parts)>1 and not folder.parent.is_dir():raise Problem("上级文件夹不存在",404)
        atomic(folder/"_folder.yml","version: 1\n")
        mark_ui(pid)
        return browse(pid)

def knowledge(pid,path,content,base,remove=False,disabled=None,create=False):
    relative=knowledge_relative(path,file=True)
    if len(content.encode())>256*1024:raise Problem("知识条目超过 256 KiB")
    with LOCK:
        check_revision(pid,base);f=knowledge_target(pid,relative)
        if len(relative.parts)>1 and not f.parent.is_dir():raise Problem("上级文件夹不存在",404)
        dormant=f.with_name(f.name+".disabled")
        if dormant.is_symlink():raise Problem("无效知识路径")
        if disabled is not None and type(disabled) is not bool:raise Problem("停用状态必须为布尔值")
        if f.exists() and dormant.exists():raise Problem("知识存在活动和停用副本，请先处理冲突",409)
        if create and (f.exists() or dormant.exists()):raise Problem("知识文件已存在",409)
        if remove:
            f.unlink(missing_ok=True)
            dormant.unlink(missing_ok=True)
        else:
            inactive=dormant.exists() if disabled is None else disabled
            target=dormant if inactive else f
            current=dormant if dormant.exists() else f
            if current.exists() and target!=current:
                current.rename(target)
            atomic(target,content)
        if relative.parts[0] in ("rules","sql"):
            from .sample_knowledge import refresh_overview
            refresh_overview(path_for(pid), get("project",pid).get("sample_dataset"))
    mark_ui(pid)
    return browse(pid)
def save_retrieval(pid,base,config):
    config=knowledge_retrieval.parse_config(config)
    with LOCK:
        check_revision(pid,base)
        save_yaml(path_for(pid)/knowledge_retrieval.CONFIG,config)
        mark_ui(pid)
        return browse(pid)

def save_regression_suite(pid,base,text):
    release_checks.parse_suite(text)
    with LOCK:
        check_revision(pid,base)
        atomic(path_for(pid)/release_checks.FILE_NAME,text)
        mark_ui(pid)
        return browse(pid)

def validate(pid):
    from wren.context import validate_project,build_json
    root=path_for(pid);issues=[]
    try:
        issues=[{"level":x.level,"path":x.path,"message":x.message} for x in validate_project(root)]
        if not any(x["level"]=="error" for x in issues):
            manifest=build_json(root)
            for model in manifest.get("models",[]):
                for col in model.get("columns",[]):
                    if re.match(r"(?i)^(decimal|numeric)\s*\(",col.get("type","")):
                        issues.append({"level":"warning","path":model['name']+'.'+col['name'],"message":"Wren 0.18.0 的语义计算建议使用 decimal 类型；decimal(p,s) 参与计算可能规划失败，原始数据库精度可保存到 properties.source_type。"})
    except Exception as e:issues.append({"level":"error","path":"project","message":str(e)[:1200]})
    return {"valid":not any(x["level"]=="error" for x in issues),"issues":issues,"revision":digest(root)}
def publish(pid,base,user,idempotency_key=None):
    from wren.context import validate_project,build_json
    if idempotency_key is not None and (not isinstance(idempotency_key,str) or not 1<=len(idempotency_key)<=128):
        raise Problem("发布幂等键必须是 1 至 128 字符")
    request_id=hashlib.sha256(json.dumps([pid,user,idempotency_key]).encode()).hexdigest() if idempotency_key else None
    with LOCK:
        if request_id:
            try:prior=get("publish_request",request_id)
            except Problem as exc:
                if exc.code!="not_found":raise
            else:
                if prior["base_revision"]!=base:raise Problem("幂等键已用于其他修订",409,"idempotency_conflict")
                return prior["response"]
        check_revision(pid,base)
        p=get("project",pid);source=path_for(pid);rel=base[:16];dest=path_for(pid,rel);temp=dest.with_name(rel+".candidate")
        if temp.exists():shutil.rmtree(temp)
        shutil.copytree(source,temp,ignore=shutil.ignore_patterns("target",".wren",".env"))
        try:
            from .sample_knowledge import refresh_overview
            refresh_overview(temp, p.get("sample_dataset"))
            errors=[x for x in validate_project(temp) if x.level=="error"]
            if errors:raise Problem("; ".join(str(x) for x in errors)[:1800],400,"validation_failed")
            manifest=build_json(temp);atomic(temp/"target/mdl.json",json.dumps(manifest,ensure_ascii=False))
            from .runtime import query
            connection=secret("conn:"+pid)
            if not connection:raise Problem("请先配置并测试数据连接",409,"connection_missing")
            if p["data_source"] not in ("duckdb","postgres","mysql"):
                from .runtime import probe_published_models
                probe_published_models(temp,p["data_source"],connection)
            else:
                for model in manifest.get("models",[])+manifest.get("views",[]):
                    quoted='"'+model['name'].replace('"','""')+'"'
                    query(temp,p["data_source"],connection,'SELECT * FROM '+quoted,mode="validate")
            from wren.memory.markdown import parse_query_markdown
            for example in (temp/"knowledge/sql").rglob("*.md"):
                saved=parse_query_markdown(example)
                if saved.get("sql"):query(temp,p["data_source"],connection,saved["sql"],mode="validate")
            index_status=knowledge_retrieval.build(temp)
            regression_count=release_checks.run_suite(temp,p["data_source"],connection,query)
            if digest(source)!=base:raise Problem("构建期间源文件变化",409)
            if not dest.exists():temp.rename(dest)
            else:shutil.rmtree(temp)
            release={"id":pid+":"+rel,"release_id":rel,"project_id":pid,"source_revision":base,"created_at":time.time(),"created_by":user,"status":"ready","retrieval":index_status,"regression_count":regression_count,"manifest_hash":hashlib.sha256((dest/"target/mdl.json").read_bytes()).hexdigest(),"knowledge_hash":digest(dest/"knowledge")}
            p.update(active_release_id=rel,published_revision=base)
            response=status(p)
            with db() as connection:
                connection.execute("INSERT OR IGNORE INTO objects VALUES(?,?,?,?,?)",("release",release["id"],user,pid,json.dumps(release,ensure_ascii=False)))
                connection.execute("INSERT OR REPLACE INTO objects VALUES(?,?,?,?,?)",("project",pid,None,pid,json.dumps(p,ensure_ascii=False)))
                connection.execute("INSERT INTO audit(at,user_id,action,target) VALUES(?,?,?,?)",(time.time(),user,"publish",release["id"]))
                if request_id:
                    request={"id":request_id,"base_revision":base,"response":response}
                    connection.execute("INSERT INTO objects VALUES(?,?,?,?,?)",("publish_request",request_id,user,pid,json.dumps(request,ensure_ascii=False)))
            return response
        except:
            if temp.exists():shutil.rmtree(temp)
            raise
def rollback(pid,rel,user):
    with LOCK:
        release=get("release",pid+":"+rel)
        if not (path_for(pid,rel)/"target/mdl.json").is_file():raise Problem("版本文件不完整")
        p=get("project",pid);p.update(active_release_id=rel,published_revision=release["source_revision"]);put("project",p,project=pid)
    audit(user,"rollback",pid+":"+rel);return status(p)
def configure(pid,connection):
    with LOCK:return _configure(pid,connection)

def database_parameters(source, connection, previous=None):
    if not isinstance(connection,dict):raise Problem("连接参数必须是对象")
    if source not in ("postgres","mysql"):return sources.validate(source,connection,previous)
    v={**(previous or {}),**{k:v for k,v in connection.items() if k in ["host","port","database","user","password","ssl"] and v not in ["",None]}}
    for key in ("host","database","user"):
        if not isinstance(v.get(key),str) or not v[key].strip():raise Problem("缺少连接字段："+key)
        v[key]=v[key].strip()
    if any(key in v and not isinstance(v[key],kind) for key,kind in (("password",str),("ssl",bool))):
        raise Problem("连接字段格式无效")
    from .runtime import check_mysql_target, check_postgres_target
    (check_postgres_target if source=="postgres" else check_mysql_target)(v["host"])
    port=v.get("port")
    if not isinstance(port,(str,int)) or isinstance(port,bool) or not str(port).isdigit() or not 1<=int(port)<=65535:
        raise Problem("端口不合法")
    v["port"]=int(port)
    return v

def source_table_definition(source, table):
    name=namecheck(table["table"])
    reference={k:table[k] for k in ("schema","table")}
    if (source=="duckdb" or sources.dialect(source) in ("bigquery","spark","trino","databricks","snowflake")) and table.get("catalog"):reference["catalog"]=table["catalog"]
    definition={"name":name,"table_reference":reference,"columns":[]}
    if table["description"]:definition["properties"]={"description":table["description"]}
    keys=table["primary_keys"]
    if keys:definition["primary_key"]=keys[0] if len(keys)==1 else keys
    for column in table["columns"]:
        sql_type=column["type"]
        properties={"description":column["description"]} if column["description"] else {}
        if re.match(r"(?i)^(decimal|numeric)\s*\(",sql_type):
            properties["source_type"]=sql_type
            sql_type="decimal"
        definition["columns"].append({"name":column["name"],"type":sql_type,**({"properties":properties} if properties else {})})
    return definition

def _configure(pid,connection):
    if not isinstance(connection,dict):raise Problem("连接参数必须是对象")
    p=get("project",pid)
    if p["data_source"]=="duckdb":
        v={"url":str((DATA/"projects"/pid/"database").resolve()),"format":"duckdb"}
    else:
        v=database_parameters(p["data_source"],connection,secret("conn:"+pid))
    secret("conn:"+pid,v)
    p["connection_revision"]=secrets.token_hex(8);put("project",p,project=pid)
    # Native profile is a generated projection; secrets are referenced by env.
    envkey="WREN_UI_DB_PASSWORD_"+pid.upper()
    info=sources.public(v)
    for key in v.keys() & sources.PRIVATE:
        info[key]="$"+"{WREN_UI_DB_"+key.upper()+"_"+pid.upper()+"}"
    if v.get("password"):info["password"]="\u0024{"+envkey+"}"
    save_yaml(DATA/"profiles"/pid/"profiles.yml",{"active":pid,"profiles":{pid:{"datasource":sources.dialect(p["data_source"]),**info}}})
    return {"configured":True,"fields":sources.public(v)}


def mark_ui(pid):
    with LOCK:
        p=get("project",pid);p["last_ui_revision"]=revision(pid);put("project",p,project=pid)
