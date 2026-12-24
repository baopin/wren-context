"""Persist authenticated requests after project access has been checked."""

import secrets
import time

from . import jobs, storage

KIND = "project_api_call"


def record(request, status_code, started_at, started_clock):
    project = getattr(request.state, "api_history_project", None)
    key = getattr(request.state, "api_key_actor", None)
    if project is None or key is None:
        return
    data = getattr(request.state, "api_history_input", {})
    route = request.scope["route"]
    storage.put(KIND, {
        "id": secrets.token_hex(12),
        "created_at": started_at,
        "duration_ms": round((time.monotonic() - started_clock) * 1000),
        "status_code": status_code,
        "status": "success" if 200 <= status_code < 300 else "failure",
        "api_type": data.get("mode") or request.method + " " + route.path,
        "method": request.method,
        "path": request.url.path,
        "question": data.get("question", ""),
        "thread_id": data.get("thread_id", ""),
        "run_id": data.get("run_id"),
        "key_name": key["name"],
    }, owner=key["id"], project=project)


def with_usage(entry, run):
    if run.get("usage"):
        entry.update(input_tokens=run["usage"].get("input"), output_tokens=run["usage"].get("output"))
    return entry


def list_calls(pid, start, end):
    storage.sweep()
    calls = [call for call in storage.objects(KIND, project=pid) if start <= call["created_at"] < end]
    related = {call["run_id"] for call in calls if call["run_id"]}
    runs = {run["id"]:run for run in storage.objects("run", project=pid)
            if run["id"] in related and not run.get("deleted")} if related else {}
    return [with_usage(call, runs.get(call["run_id"], {}))
            for call in sorted(calls, key=lambda item:(item["created_at"], item["id"]), reverse=True)]


def detail(pid, identifier):
    call = storage.get(KIND, identifier)
    with storage.db() as connection:
        scoped = connection.execute(
            "SELECT 1 FROM objects WHERE kind=? AND id=? AND project=?", (KIND, identifier, pid)
        ).fetchone()
    if not scoped:
        raise storage.Problem("API 调用记录不存在", 404)
    run = None
    if call["run_id"]:
        try:
            candidate = storage.get("run", call["run_id"])
        except storage.Problem as error:
            if error.code != "not_found":
                raise
        else:
            if candidate["project_id"] == pid and not candidate.get("deleted"):
                run = candidate
    return {**with_usage(call, run or {}), "run":jobs.visible_run(run) if run else None}
