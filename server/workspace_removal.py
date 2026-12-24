"""Session-only workspace removal, with the reset journal for local files."""
import json
import secrets
import time
from . import jobs, project_access as access, project_reset as reset, projects, storage as s


def confirm(record, body):
    if body.get("confirmation") != record["name"] or body.get("public_id") != record["public_id"]:
        raise s.Problem("名称或 ID 不匹配，请刷新后核对当前工作区", 409)


def children(oid):
    return [p for p in s.objects("project") if access.organization_id(p) == oid]


def leave(oid, actor, body):
    with s.LOCK:
        org = s.get("organization", oid)
        confirm(org, body)
        uid = actor["id"]
        if actor["role"] == "admin":
            raise s.Problem("实例管理员拥有所有组织的访问权。请先由其他管理员调整实例角色。", 403)
        if not any(o["id"] == oid for o in projects.organizations(actor)):
            raise s.Problem("你已不在此组织中", 404)
        with s.db() as c:
            c.execute("BEGIN IMMEDIATE")
            for kind, records in (("project", children(oid)), ("organization_group", access.organization_groups(oid))):
                for item in records:
                    if uid not in item.get("members", []) and uid not in item.get("member_roles", {}):
                        continue
                    item["members"] = [m for m in item.get("members", []) if m != uid]
                    item.get("member_roles", {}).pop(uid, None)
                    c.execute("UPDATE objects SET data=? WHERE kind=? AND id=?", (json.dumps(item),kind,item["id"]))
            c.execute("DELETE FROM objects WHERE project=? AND kind='organization_member' AND json_extract(data,'$.user_id')=?", (oid,uid))
            c.execute("""DELETE FROM objects WHERE project=? AND owner=? AND kind IN
                         ('mcp_oauth_code','mcp_oauth_access','mcp_oauth_refresh','organization_invite')""",(oid,uid))
            for project in children(oid):
                c.execute("DELETE FROM objects WHERE project=? AND owner=? AND kind='project_api_key'", (project["id"],uid))
            c.execute("INSERT INTO audit(at,user_id,action,target) VALUES(?,?,?,?)",(time.time(),uid,"leave_organization",oid))
        return {"ok":True}


def remove(actor, body, *, pid=None, oid=None):
    with s.LOCK:
        if oid is not None:
            if actor["role"] != "admin":
                raise s.Problem("需要实例管理员权限",403)
            org = s.get("organization",oid)
            confirm(org,body)
            if oid == access.DEFAULT_ORG:
                raise s.Problem("系统启动依赖内置组织，无法删除。其他组织可由实例管理员删除。",409)
            records = children(oid)
        else:
            project = projects.access(pid,actor,write=True)
            confirm(project,body)
            records = [project]
        # Check all projects before moving any files. Keep allocated public IDs reserved.
        plans = []
        values = reset._read_secrets()
        for item in records:
            key = item["id"]
            runs = s.objects("run",project=key)
            if any(r["status"] not in jobs.FINAL | {"clarifying"} or r["id"] in jobs.PROCS for r in runs):
                raise s.Problem("项目仍有运行中或排队的任务，请先结束任务",409,"project_busy")
            plans.append(dict(project_id=key,request_id=secrets.token_hex(16),
                              runs=[r["id"] for r in runs],
                              secrets={k:values[k] for prefix in reset.PROJECT_SECRET_PREFIXES if (k:=prefix+key) in values}))
        staged = []
        try:
            for plan in plans:
                key = plan["project_id"]
                journal = s.DATA/".project-resets"/(key+"-"+plan["request_id"])
                journal.mkdir(parents=True,mode=0o700)
                s.atomic(journal/"plan.json",json.dumps(plan))
                staged.append((journal,plan))
                for name,path in reset._paths(key,plan["runs"]):
                    if path.exists():
                        path.rename(journal/name)
                reset._replace_project_secrets(key,{})
            with s.db() as c:
                c.execute("PRAGMA secure_delete=ON")
                c.execute("BEGIN IMMEDIATE")
                for plan in plans:
                    key = plan["project_id"]
                    c.execute("DELETE FROM objects WHERE project=? OR (kind='project' AND id=?)",(key,key))
                    commit = reset._commit_id(plan)
                    c.execute("INSERT INTO objects VALUES(?,?,?,?,?)",("project_reset_commit",commit,None,None,json.dumps({"id":commit})))
                if oid is not None:
                    c.execute("DELETE FROM objects WHERE project=? OR (kind='organization' AND id=?)",(oid,oid))
                else:
                    parent = access.organization_id(project)
                    c.execute("DELETE FROM objects WHERE kind='organization_invite' AND project=? AND EXISTS (SELECT 1 FROM json_each(data,'$.grants') WHERE key=?)",(parent,pid))
                    if project.get("is_default"):
                        c.execute("UPDATE objects SET data=json_set(data,'$.default_removed',1) WHERE kind='organization' AND id=?",(parent,))
                c.execute("INSERT INTO audit(at,user_id,action,target) VALUES(?,?,?,?)",
                          (time.time(),actor["id"],"delete_organization" if oid else "delete_project",oid or pid))
        except Exception:
            for journal,plan in reversed(staged):
                reset._finish(journal,plan,committed=False)
            raise
        for journal,plan in staged:
            reset._finish(journal,plan,committed=True)
        return {"ok":True}
