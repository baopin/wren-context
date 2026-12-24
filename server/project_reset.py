"""Reset a project's local state, recovering interrupted file moves on restart."""
import json
import logging
import re
import shutil
import time

from . import jobs, projects, storage

log = logging.getLogger(__name__)
PROJECT_SECRET_PREFIXES = ("conn:", "home_skills:", "home_skills_disabled:")


def _secret_file():
    return storage.DATA / "secrets.json"


def _read_secrets():
    path = _secret_file()
    return json.loads(path.read_text()) if path.exists() else {}


def _replace_project_secrets(pid, values):
    current = _read_secrets()
    for prefix in PROJECT_SECRET_PREFIXES:
        current.pop(prefix + pid, None)
    current.update(values)
    storage.atomic(_secret_file(), json.dumps(current, ensure_ascii=False))


def _paths(pid, runs):
    root = storage.DATA
    yield "project", root / "projects" / pid
    yield "profile", root / "profiles" / pid
    for rid in runs:
        yield "run-" + rid, root / "runs" / rid


def _commit_id(plan):
    return plan["project_id"] + ":" + plan["request_id"]


def _finish(journal, plan, *, committed):
    pid = plan["project_id"]
    if not committed:
        for key, path in _paths(pid, plan["runs"]):
            saved = journal / key
            if saved.exists():
                if key == "project" and path.exists():
                    shutil.rmtree(path)
                saved.rename(path)
        _replace_project_secrets(pid, plan["secrets"])
        (journal / "plan.json").unlink()
    try:
        shutil.rmtree(journal)
    except OSError:
        log.exception("Could not clean up the project reset journal for %s", pid)
        return
    if committed:
        storage.delete("project_reset_commit", _commit_id(plan))


def recover():
    with storage.LOCK:
        for journal in (storage.DATA / ".project-resets").glob("*"):
            manifest = journal / "plan.json"
            if not manifest.exists():
                shutil.rmtree(journal)
                continue
            plan = json.loads(manifest.read_text())
            with storage.db() as conn:
                committed = conn.execute("SELECT 1 FROM objects WHERE kind='project_reset_commit' AND id=?",
                                         (_commit_id(plan),)).fetchone() is not None
            _finish(journal, plan, committed=committed)


def reset(pid, actor, body):
    request_id = body.get("request_id")
    if not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f]{32}", request_id):
        raise storage.Problem("无效的重置请求")
    with storage.LOCK:
        project = projects.access(pid, actor, write=True)
        if request_id == project.get("last_reset_id"):
            return {"ok": True}
        if body.get("confirmation") != project["name"]:
            raise storage.Problem("请输入当前项目名称以确认重置")
        if body.get("base_reset_id") != project.get("last_reset_id"):
            raise storage.Problem("项目已重置，请刷新后再操作", 409)

        runs = storage.objects("run", project=pid)
        if any(run["status"] not in jobs.FINAL | {"clarifying"} or run["id"] in jobs.PROCS for run in runs):
            raise storage.Problem("此项目仍有任务正在运行或排队，请结束任务后再重置", 409, "project_busy")

        # These fields identify the project and its existing access grants.
        keep = ("id", "public_id", "name", "organization_id", "data_source", "created_at", "members", "member_roles", "group_roles", "viewer_permissions", "project_type", "is_default", "response_language")
        clean = {key: project[key] for key in keep if key in project}
        clean.update(timezone="UTC", active_release_id=None, published_revision=None, archived=False,
                     last_reset_id=request_id)
        secrets = _read_secrets()
        plan = {
            "project_id": pid,
            "request_id": request_id,
            "runs": [run["id"] for run in runs],
            "secrets": {key: secrets[key] for prefix in PROJECT_SECRET_PREFIXES if (key := prefix + pid) in secrets},
        }
        journal = storage.DATA / ".project-resets" / (pid + "-" + request_id)
        journal.mkdir(parents=True, mode=0o700)
        fresh = journal / "new"
        try:
            projects.init_source(fresh / "source", pid, project["name"], project["data_source"])
            clean["last_ui_revision"] = projects.digest(fresh / "source")
            storage.atomic(journal / "plan.json", json.dumps(plan, ensure_ascii=False))
            with storage.db() as conn:
                row = conn.execute("SELECT owner FROM objects WHERE kind='project' AND id=?", (pid,)).fetchone()
        except Exception:
            shutil.rmtree(journal, ignore_errors=True)
            raise
        try:
            for key, path in _paths(pid, plan["runs"]):
                if path.exists():
                    path.rename(journal / key)
            fresh.rename(projects.path_for(pid).parent)
            _replace_project_secrets(pid, {})
            with storage.db() as conn:
                conn.execute("PRAGMA secure_delete=ON")
                conn.execute("DELETE FROM objects WHERE project=? AND kind!='project'", (pid,))
                conn.execute("INSERT OR REPLACE INTO objects VALUES(?,?,?,?,?)",
                             ("project", pid, row["owner"], pid, json.dumps(clean, ensure_ascii=False)))
                commit_id = _commit_id(plan)
                conn.execute("INSERT INTO objects VALUES(?,?,?,?,?)",
                             ("project_reset_commit", commit_id, None, None, json.dumps({"id": commit_id})))
                conn.execute("INSERT INTO audit(at,user_id,action,target) VALUES(?,?,?,?)",
                             (time.time(), actor["id"], "reset_project", pid))
        except Exception:
            _finish(journal, plan, committed=False)
            raise
        _finish(journal, plan, committed=True)
        return {"ok": True}
