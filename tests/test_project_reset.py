import os
import secrets

from fastapi.testclient import TestClient

from server import project_reset, projects, storage
from server.app import app


def test_reset_clears_only_current_project_and_is_idempotent():
    with TestClient(app) as client:
        identity = client.post("/api/auth/login", json={
            "name": "admin", "password": os.environ["WREN_UI_ADMIN_PASSWORD"],
        }).json()
        client.headers["X-CSRF-Token"] = identity["csrf"]
        other = projects.create("Preserved project", "duckdb", identity["id"])
        project = projects.create("Reset fixture", "duckdb", identity["id"])
        pid = project["id"]
        filepath = projects.path_for(pid).parent / "database" / "fixture.duckdb"
        filepath.parent.mkdir()
        filepath.write_bytes(b"isolated managed file")
        projects.configure(pid, {})
        storage.secret("home_skills:" + pid, {"custom_old": {"label": "old"}})
        storage.secret("home_skills:" + other["id"], {"custom_other": {"label": "keep"}})
        stored = storage.get("project", pid)
        stored.update(active_release_id="a" * 16, description="old", timezone="Asia/Shanghai",
                      viewer_permissions={"modeling":"none","knowledge":"none"})
        storage.put("project", stored, identity["id"], pid)
        rid = secrets.token_hex(12)
        run = {"id":rid, "project_id":pid, "status":"queued"}
        storage.put("run", run, identity["id"], pid)
        run_dir = storage.DATA / "runs" / rid
        run_dir.mkdir(parents=True)
        (run_dir / "worker.log").write_text("isolated run")
        storage.put("conversation", {"id":"reset-thread"}, identity["id"], pid)
        storage.put("release", {"id":pid+":old"}, identity["id"], pid)
        url = "/api/projects/" + pid + "/reset"
        request = {"request_id":secrets.token_hex(16), "confirmation":"Reset fixture"}
        assert client.post(url, json={**request, "confirmation":"Wrong"}).status_code == 400
        assert client.post(url, json=request).json()["error"]["code"] == "project_busy"
        storage.put("run", {**run,"status":"completed"}, identity["id"], pid)
        assert client.post(url, json=request).json() == {"ok":True}
        result = client.get("/api/projects/" + pid).json()
        assert result["name"] == "Reset fixture" and result["active_release_id"] is None
        assert result["timezone"] == "UTC" and "description" not in result
        assert result["viewer_permissions"] == stored["viewer_permissions"]
        assert not result["connection_configured"]
        assert not filepath.exists() and not run_dir.exists()
        assert not storage.objects("run",project=pid)
        assert not storage.objects("conversation",project=pid)
        assert not storage.objects("release",project=pid)
        assert not storage.secret("home_skills:" + pid)
        assert storage.secret("home_skills:" + other["id"])
        projects.configure(pid, {})
        assert client.post(url, json=request).json() == {"ok":True}
        assert client.post(url, json={**request,"request_id":secrets.token_hex(16)}).status_code == 409
        assert client.get("/api/projects/" + pid).json()["connection_configured"]


def test_failed_reset_restores_files_and_connection(monkeypatch):
    storage.init()
    actor = {"id":"reset-test-actor","role":"admin"}
    project = projects.create("Rollback fixture", "duckdb", actor["id"])
    pid = project["id"]
    projects.configure(pid, {})
    old_source = projects.path_for(pid) / "instructions.md"
    old_source.write_text("Keep until the transaction commits")
    real = project_reset._replace_project_secrets

    def fail_once(project_id, values):
        if not values:
            raise OSError("simulated interrupted write")
        real(project_id, values)

    monkeypatch.setattr(project_reset, "_replace_project_secrets", fail_once)
    import pytest
    with pytest.raises(OSError, match="simulated interrupted write"):
        project_reset.reset(pid, actor, {"request_id":secrets.token_hex(16), "confirmation":"Rollback fixture"})
    assert old_source.read_text() == "Keep until the transaction commits"
    assert storage.secret("conn:" + pid)
    assert (storage.DATA/"profiles"/pid/"profiles.yml").is_file()
    assert "last_reset_id" not in storage.get("project", pid)
