"""Activity from retained run records and organization-scoped audit events."""
import json
from . import jobs, project_access, projects, settings_data, storage

ORG_ACTIONS = {"create_organization","rename_organization","change_organization_role","accept_organization_invite","create_organization_api_key","revoke_organization_api_key","update_organization_mcp"}
PROJECT_ACTIONS = {"publish","rollback","import_project","update_project_settings","home_skill_config_changed",
                   "update_project_access","reset_project","update_project_mcp"}
RUN_STATUS = {"completed":"Success","failed":"Failed","cancelled":"Cancelled","expired":"Expired",
              "clarifying":"Waiting for clarification"}
MODES = {"interactive":"Interactive","agent":"Agentic","adhoc":"Ad hoc"}


def _scope(oid):
    if not any(org["id"] == oid for org in projects.organization_records()):
        raise storage.Problem("组织不存在",404)
    return {item["id"]:item for item in storage.objects("project") if project_access.organization_id(item)==oid}


def _identity(row):
    return {"actor":row["name"],"email":settings_data.email_for_account(row)}


def _audit_row(event, oid, actor, scoped, names):
    target=event["target"].partition(":")[0]
    action=event["action"]
    project=None
    if action=="web_login" and event["user_id"]==actor["id"]:
        kind,action="Auth","Login"
    elif action in ORG_ACTIONS and target==oid:
        kind="Organization"
    elif action in PROJECT_ACTIONS and target in scoped:
        kind="Project"
        project=scoped[target]
    else:
        return None
    return {"id":"audit-"+str(event["id"]),"at":event["at"],"kind":kind,"action":action,"status":"Success",
            "display_id":str(event["id"]),"source":"Web","project_id":project["id"] if project else None,
            "project_public_id":project.get("public_id") if project else None,
            "project_name":project["name"] if project else None,
            "project_link":bool(project and projects.project_visible(project,actor)),
            **names.get(event["user_id"],{"actor":event["user_id"],"email":""})}


def _runs(pid):
    fields=("owner_id","conversation_id","created_at","status","activity_source","activity_action",
            "mode","question","sql","usage")
    projection=", ".join(f"json_extract(data,'$.{key}') AS {key}" for key in fields)
    with storage.db() as conn:
        entries=conn.execute(
            "SELECT id,"+projection+" FROM objects WHERE kind='run' AND project=? "
            "AND json_extract(data,'$.conversation_id') IS NOT NULL "
            "AND json_type(data,'$.created_at') IN ('integer','real') "
            "AND NOT COALESCE(json_extract(data,'$.deleted'),0)",(pid,))
        return [{**dict(row),"usage":json.loads(row["usage"] or "{}")} for row in entries]


def _first_runs(runs):
    first={}
    for run in runs:
        thread=run["conversation_id"]
        key=(run["created_at"],run["id"])
        if thread not in first or key<first[thread]:
            first[thread]=key
    return first


def _run_row(run, project, actor, names, conversation, first_run):
    owns_thread=run["owner_id"]==actor["id"]
    usage=run.get("usage") or {}
    origin=run.get("activity_source") or "web"
    created=run.get("activity_action")
    if created is None and first_run:
        created="Create" if first_run[1]==run["id"] else "Follow up asking"
    return {
        "id":"run-"+run["id"],"display_id":run["id"],"at":run["created_at"],"kind":"Thread","action":created,
        "source":"API" if origin=="api" else "Web","api_type":run.get("mode"),"status":RUN_STATUS.get(run["status"],"Running"),
        "project_id":project["id"],"project_public_id":project.get("public_id"),"project_name":project["name"],"project_link":projects.project_visible(project,actor),
        "thread_id":run["conversation_id"] if owns_thread else None,
        "thread_link":bool(owns_thread and conversation and projects.project_visible(project,actor)),
        "question":(run.get("question") or (run.get("sql") if origin=="api" else None)) if owns_thread else None,
        "input":usage.get("input"),"cached_input":usage.get("cached_input"),"output":usage.get("output"),
        **names.get(run["owner_id"],{"actor":run["owner_id"],"email":""}),
    }


def list_activity(oid, actor, source, start, end):
    scoped=_scope(oid)
    rows=[]
    with storage.db() as conn:
        names={row["id"]:_identity(dict(row)) for row in conn.execute("SELECT id,name FROM users")}
        if source=="web":
            for item in conn.execute("SELECT * FROM audit WHERE at>=? AND at<?",(start,end)):
                event=_audit_row(dict(item),oid,actor,scoped,names)
                if event:
                    rows.append(event)

    for pid, project in scoped.items():
        threads={item["id"]:item for item in storage.objects("conversation",project=pid)}
        runs=_runs(pid)
        first_runs=_first_runs(runs)
        for run in runs:
            if (not start<=run["created_at"]<end or
                (run.get("activity_source") or "web")!=source):
                continue
            thread=run["conversation_id"]
            rows.append(_run_row(run,project,actor,names,threads.get(thread),first_runs.get(thread)))
    return sorted(rows,key=lambda item:(item["at"],item["id"]),reverse=True)


def activity_detail(oid, log_id, actor):
    scoped=_scope(oid)
    kind, _, key=log_id.partition("-")
    with storage.db() as conn:
        names={row["id"]:_identity(dict(row)) for row in conn.execute("SELECT id,name FROM users")}
        raw=conn.execute("SELECT * FROM audit WHERE id=?",(key,)).fetchone() if kind=="audit" else None
    if kind=="audit" and raw:
        row=_audit_row(dict(raw),oid,actor,scoped,names)
        if row:
            return row
    if kind!="run":
        raise storage.Problem("日志不存在或不可访问",404)
    run=storage.get("run",key)
    if (run.get("deleted") or run.get("project_id") not in scoped or not run.get("conversation_id")
        or not isinstance(run.get("created_at"),(int,float))):
        raise storage.Problem("日志不存在或不可访问",404)
    try:
        thread=storage.get("conversation",run["conversation_id"])
    except storage.Problem as error:
        if error.code!="not_found":raise
        thread=None
    first=None
    if not run.get("activity_action"):
        runs=_runs(run["project_id"])
        first=_first_runs(runs).get(run["conversation_id"])
    result=_run_row(run,scoped[run["project_id"]],actor,names,thread,first)
    result["duration_ms"]=max(0,round((run["updated_at"]-run["created_at"])*1000)) if (
        run["status"] in jobs.FINAL and "updated_at" in run) else None
    result["mode"]=MODES.get(run.get("home_mode"))
    if run["owner_id"]==actor["id"]:
        visible=jobs.visible_run(run)
        data=visible.get("result") or {}
        result.update(thread_title=thread["title"] if thread else None,
                      sql=data.get("sql") or visible.get("sql"),answer=data.get("answer") or data.get("overview"),
                      chart=data.get("chart_suggestion"))
    return result
