
import os
import time

from fastapi.testclient import TestClient

from server.app import app
from server import storage


def test_project_keys_and_history_are_scoped():
    storage.init()
    start = int(time.time()) - 60
    end = start + 120
    admin = TestClient(app)
    try:
        login = admin.post("/api/auth/login", json={
            "name":"admin","password":os.environ["WREN_UI_ADMIN_PASSWORD"],
        })
        admin.headers["X-CSRF-Token"] = login.json()["csrf"]
        first = admin.post("/api/projects", json={"name":"Project API fixture"}).json()["id"]
        other = admin.post("/api/projects", json={"name":"Other project fixture"}).json()["id"]
        base = f"/api/projects/{first}"
        history = base + "/api-history"
        keys = base + "/api-keys"
        dates = {"start":start,"end":end}
        assert admin.get(history, params=dates).json() == []
        response = admin.post(keys, json={"name":"Integration"})
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        record = response.json()
        token = record["key"]
        listed = admin.get(keys).json()[0]
        assert listed["masked_key"] != token and "key" not in listed
        assert token not in str(storage.get("project_api_key", record["id"]))
        assert admin.get(f"/api/projects/{other}/api-keys").json() == []

        client = TestClient(app, headers={"Authorization":"Bearer " + token})
        try:
            assert client.get(base + "/lifecycle/releases").status_code == 200
            assert client.get(f"/api/projects/{other}/lifecycle/releases").status_code == 404
            assert client.post("/api/projects", json={"name":"Unauthorized"}).status_code == 403
            assert client.patch(base, json={"name":"Unauthorized"}).status_code == 403
            assert client.get(keys).status_code == 401
            assert client.get(history, params=dates).status_code == 401
            failure = client.post("/api/runs", json={"project_id":first,"mode":"query","sql":"SELECT 1"})
            assert failure.status_code == 409
            calls = admin.get(history, params=dates).json()
            assert [row["status_code"] for row in calls] == [409,403,200]
            assert calls[0]["question"] == "SELECT 1"
            assert token not in str(calls)
            assert admin.get(history, params={"start":end,"end":end+60}).json() == []
            call = history + "/" + calls[0]["id"]
            assert admin.get(call).json()["question"] == "SELECT 1"
            assert admin.get(call.replace(first,other)).status_code == 404
            assert admin.get(keys).json()[0]["last_used_at"] is not None
            number=storage.get("project",first)["public_id"]
            public="/api/projects/"+number
            assert client.get(public+"/health").status_code==200
            assert client.get(public+"/lifecycle/releases").status_code==200
            assert client.get("/api/projects/"+storage.get("project",other)["public_id"]+"/health").status_code==404
            assert client.patch(public,json={"name":"Denied"}).status_code==403
            assert client.post("/api/runs",json={"project_id":number,"mode":"query","sql":"SELECT 1"}).status_code==409
            assert admin.delete(keys + "/" + record["id"]).status_code == 200
            assert client.get(base + "/lifecycle/releases").status_code == 401
        finally:
            client.close()
    finally:
        admin.close()
