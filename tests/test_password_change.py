import json
import secrets

import pytest
from fastapi.testclient import TestClient

from server import storage as S
from server.app import app

PATH = "/api/auth/password"


def login(client,name,password):
    r=client.post("/api/auth/login",json=dict(name=name,password=password))
    if r.is_success:
        client.headers["X-CSRF-Token"]=r.json()["csrf"]
    return r


def test_change_keeps_only_new_session():
    with TestClient(app) as client:
        other=TestClient(app)
        old=secrets.token_urlsafe(24)
        new="Az738294"
        u=S.user_add("change-"+secrets.token_hex(6),old)
        body=dict(current_password=old,new_password=new,confirm_password=new)
        assert client.post(PATH,json=body).status_code==401
        assert login(client,u["name"],old).is_success
        assert login(other,u["name"],old).is_success
        before=client.cookies["wren_session"]
        assert client.post(PATH,json=body,headers={"X-CSRF-Token":"bad"}).status_code==403
        assert client.post(PATH,json=dict(body,current_password="wrong")).status_code==400
        assert client.post(PATH,json=dict(body,confirm_password="mismatch")).status_code==400
        assert client.post(PATH,json=dict(body,new_password=old,confirm_password=old)).status_code==400
        assert other.get("/api/auth/me").is_success
        res=client.post(PATH,json=body)
        assert res.is_success and res.json()["ok"]
        assert res.headers["cache-control"]=="no-store"
        assert old not in res.text and new not in res.text
        assert client.cookies["wren_session"]!=before
        assert client.get("/api/auth/me").json()["csrf"]==res.json()["csrf"]
        assert other.get("/api/auth/me").status_code==401
        assert not login(other,u["name"],old).is_success
        assert login(other,u["name"],new).is_success
        assert client.post(PATH,json=body).status_code==403


@pytest.mark.parametrize("new", ["Ab12!","abcdefgh123","ABCDEFGH",None,True,"abc中文123"])
def test_invalid_new_password(new):
    from server.password_change import change
    with pytest.raises(S.Problem):
        change({}, "",dict(current_password="old",new_password=new,confirm_password=new))


def test_throttle():
    with TestClient(app) as client:
        old=secrets.token_urlsafe(24)
        u=S.user_add("change-"+secrets.token_hex(6),old)
        assert login(client,u["name"],old).is_success
        body=dict(current_password="wrong",new_password="abc123!@",confirm_password="abc123!@")
        for _ in range(5):
            assert client.post(PATH,json=body).status_code==400
        assert client.post(PATH,json=body).status_code==429
        assert login(client,u["name"],old).is_success


def test_fresh_install_credentials_survive_restart_until_rotated(tmp_path, monkeypatch):
    from server import password_change

    monkeypatch.delenv("WREN_UI_ADMIN_PASSWORD", raising=False)
    monkeypatch.setattr(S, "DATA", tmp_path)
    S.init()
    path = tmp_path / "bootstrap-admin.json"
    initial = json.loads(path.read_text())
    assert path.stat().st_mode & 0o077 == 0
    S.init()
    assert json.loads(path.read_text()) == initial
    name = initial["username"]
    session, actor = S.login(name, initial["password"])
    assert actor["role"] == "admin" and S.bootstrap_owner(name)
    new = secrets.token_urlsafe(20) + "a9X!"
    password_change.change(actor, session, dict(
        current_password=initial["password"], new_password=new, confirm_password=new))
    S.init()
    assert not path.exists()
    with pytest.raises(S.Problem) as failure:
        S.login(name, initial["password"])
    assert failure.value.status == 401
    assert S.login(name, new)[1]["id"] == actor["id"]
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setattr(S, "DATA", other)
    S.init()
    second = json.loads((other / path.name).read_text())
    assert second["username"] != name and second["password"] != initial["password"]
