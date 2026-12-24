"""Organization controls and the tools offered at the MCP endpoint."""
import json
import time

from . import jobs, project_access, projects, settings_data, storage

KIND="organization_mcp"
VERSIONS=("2025-11-25","2025-06-18","2025-03-26")

# Explicit descriptions and schemas keep the endpoint independent of Python internals.
def _tool(name, description, arguments, read_only=True):
    props={field:{"type":"string"} for field in arguments}
    return {"name":name,"description":description,"inputSchema":{"type":"object","properties":props,
            "required":list(arguments),"additionalProperties":False},"annotations":{"readOnlyHint":read_only}}


TOOLS=[
    _tool("list_projects","List the exposed projects your account can access.",()),
    _tool("get_project_metadata","Read the published semantic schema for an exposed project.",("projectId",)),
    _tool("ask","Ask a business question using an exposed project.",("projectId","question")),
    _tool("run_sql","Run one read-only query against the published semantic model.",("projectId","sql")),
    _tool("get_run","Retrieve the result of a query started by this account.",("projectId","runId")),
]


def preferences(oid):
    try:stored=storage.get(KIND,oid)
    except storage.Problem as error:
        if error.code!="not_found":raise
        stored={}
    return {"enabled":bool(stored.get("enabled")),"default_exposed":bool(stored.get("default_exposed"))}


def _org_projects(oid):
    return [project for project in storage.objects("project")
            if not project.get("archived") and project_access.organization_id(project)==oid]


def available_organizations(actor):
    return [org for org in projects.organizations(actor) if preferences(org["id"])["enabled"]]


def _summary(project):
    return {"id":project["id"],"name":project["name"],"data_source":project["data_source"],
            "exposed":bool(project.get("mcp_exposed"))}


def get_settings(oid):
    if not any(org["id"]==oid for org in projects.organization_records()):
        raise storage.Problem("组织不存在",404)
    return {**preferences(oid),"projects":[_summary(p) for p in _org_projects(oid)]}


def update_settings(oid,values,actor):
    if not values or set(values)-{"enabled","default_exposed"} or any(type(value) is not bool for value in values.values()):
        raise storage.Problem("无效的 MCP 设置")
    if not any(org["id"]==oid for org in projects.organization_records()):
        raise storage.Problem("组织不存在",404)
    with storage.LOCK:
        updated={**preferences(oid),**values}
        storage.put(KIND,{"id":oid,**updated},project=oid)
        storage.audit(actor["id"],"update_organization_mcp",oid)
    return updated


def set_exposed(oid,pid,value,actor):
    if type(value) is not bool:
        raise storage.Problem("无效的 MCP 项目设置")
    with storage.LOCK:
        project=projects.access(pid,actor,write=True)
        if project_access.organization_id(project)!=oid:
            raise storage.Problem("项目不存在或不可访问",404)
        project["mcp_exposed"]=value
        storage.put("project",project,project=pid)
        storage.audit(actor["id"],"update_project_mcp",pid)
        return _summary(project)


def _project(oid,pid,actor):
    if not preferences(oid)["enabled"]:
        raise storage.Problem("此组织尚未启用 MCP",403)
    project=projects.access(pid,actor)
    if project_access.organization_id(project)!=oid or not project.get("mcp_exposed"):
        raise storage.Problem("项目未开放或不可访问",404)
    return project


def _manifest(project):
    release=project.get("active_release_id")
    if not release:
        return {}
    return json.loads((projects.path_for(project["id"],release)/"target/mdl.json").read_text())


def _run_state(run,actor):
    safe=jobs.visible_run(run)
    value={"runId":safe["id"],"status":safe["status"]}
    available=safe.get("result") or {}
    if available:
        value.update({field:available[field] for field in
                      ("answer","overview","columns","rows","sql","row_count","truncated","chart_suggestion") if field in available})
        if "rows" in value and len(value["rows"])>250:
            value.update(rows=value["rows"][:250],truncated=True)
    if safe.get("error"):
        value["error"]=safe["error"].get("message")
    if safe.get("clarification"):
        value["clarification"]=safe["clarification"]
    if safe.get("result_expired"):
        value["result_expired"]=True
    if not project_access.capabilities(projects.access(run["project_id"],actor),actor)["modeling"]:
        value.pop("sql",None)
    return value


def tools():
    import os
    if os.getenv("WREN_REVIEW_LAB")!="1":
        return TOOLS
    return TOOLS+[_tool("preview_metric","Preview a published metric. Requires approval in the project.",("projectId","term"))]


def call_tool(name,args,actor,oid):
    tool=next((tool for tool in tools() if tool["name"]==name),None)
    if not tool or not isinstance(args,dict) or set(args)!=set(tool["inputSchema"]["required"]):
        raise storage.Problem("工具或参数无效")
    if not preferences(oid)["enabled"]:
        raise storage.Problem("此组织尚未启用 MCP",403)
    if name=="list_projects":
        found=[]
        for project in _org_projects(oid):
            if not project.get("mcp_exposed") or not projects.project_visible(project,actor):
                continue
            summary={"projectId":project["id"],"name":project["name"],"description":project.get("description",""),
                     "fields":project.get("description_fields",[]),"dataSource":project["data_source"]}
            if project_access.capabilities(project,actor)["modeling"]:
                manifest=_manifest(project)
                summary["models"]=[item["name"] for item in manifest.get("models",[])]
            found.append(summary)
        return {"projects":found}
    pid=settings_data.bounded_text(args["projectId"],80,"项目 ID",required=True)
    with storage.LOCK:
        project=_project(oid,pid,actor)
        if name=="preview_metric":
            from . import review
            preview=review.dispatch(project,actor,"preview",{"term":args["term"]})
            return {"status":preview["status"],"plan":preview["plan"]}
        if name=="get_project_metadata":
            project_access.require(project,actor,module="modeling")
            manifest=_manifest(project)
            def columns(item):
                return [{"name":col["name"],"type":col.get("type")} for col in item.get("columns",[]) if not col.get("isHidden")]
            return {"projectId":pid,"name":project["name"],"published":bool(manifest),
                    "models":[{"name":item["name"],"columns":columns(item)} for item in manifest.get("models",[])],
                    "views":[{"name":item["name"],"columns":columns(item)} for item in manifest.get("views",[])]}
        if name=="get_run":
            run=storage.get("run",settings_data.bounded_text(args["runId"],80,"查询 ID",required=True))
            if run["owner_id"]!=actor["id"] or run["project_id"]!=pid or run.get("deleted"):
                raise storage.Problem("查询不存在或不可访问",404)
            if run.get("first_stage"):
                caps=project_access.require(project,actor,module="modeling")
                if not run.get("fixed_analysis") and not caps["knowledge"]:
                    raise storage.Problem("当前项目权限不足",403)
            return _run_state(run,actor)
        if name=="run_sql":
            project_access.require(project,actor,module="modeling")
            sql=settings_data.bounded_text(args["sql"],50000,"SQL",required=True)
            body={"mode":"query","sql":sql}
        else:
            question=settings_data.bounded_text(args["question"],5000,"问题",required=True)
            body={"mode":"ask","home_mode":"interactive","question":question}
        queued=jobs.create_run(project,actor,body,activity_source="api")
    deadline=time.monotonic()+15
    while True:
        run=storage.get("run",queued["id"])
        if run["status"] in jobs.FINAL or run["status"]=="clarifying" or time.monotonic()>=deadline:
            _project(oid,pid,actor)
            return _run_state(run,actor)
        time.sleep(.2)
