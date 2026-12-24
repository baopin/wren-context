"""Organization roles and single-use invitations for local accounts."""
import hashlib
import json
import secrets
import time

from . import project_access as access, projects, storage
from .settings_data import email_for_account

ROLES = ("admin", "member")


def can_manage(oid, actor):
    if actor["role"] == "admin":
        return True
    record = next((item for item in storage.objects("organization_member", project=oid)
                   if item["user_id"] == actor["id"]), {})
    return record.get("role") == "admin"


def require(oid, actor):
    if not any(org["id"] == oid for org in projects.organization_records()):
        raise storage.Problem("组织不存在", 404)
    if not can_manage(oid, actor):
        raise storage.Problem("需要该组织的管理员权限", 403)


def _membership(oid, uid, role):
    return {"id":oid+":"+uid, "user_id":uid, "organization_id":oid, "role":role}


def directory(oid):
    roles = {item["user_id"]:item.get("role", "member")
             for item in storage.objects("organization_member", project=oid)}
    profiles = {item["id"]:item for item in storage.objects("user_profile")}
    members = []
    for account in access.org_accounts(oid):
        instance_admin = account["role"] == "admin"
        profile = profiles.get(account["id"],{})
        name = " ".join(filter(None,(profile.get("first_name"),profile.get("last_name"))))
        members.append({**account,"display_name":name or account["name"],
                        "organization_role":"admin" if instance_admin else roles.get(account["id"],"member"),
                        "locked":instance_admin})
    return members


def change_role(oid, uid, role, actor):
    if role not in ROLES:
        raise storage.Problem("请选择有效的组织角色")
    with storage.LOCK:
        require(oid, actor)
        account = next((item for item in directory(oid) if item["id"] == uid),None)
        if not account:
            raise storage.Problem("该成员不在当前组织",404)
        if account["locked"] or uid == actor["id"]:
            raise storage.Problem("不能修改此成员的角色",403)
        record = _membership(oid,uid,role)
        with storage.db() as conn:
            conn.execute("INSERT OR REPLACE INTO objects VALUES(?,?,?,?,?)",
                         ("organization_member",record["id"],None,oid,json.dumps(record)))
            conn.execute("INSERT INTO audit(at,user_id,action,target) VALUES(?,?,?,?)",
                         (time.time(),actor["id"],"change_organization_role",oid+":"+uid))
        return {**account,"organization_role":role}


def invitation_projects(oid, actor):
    return [{"id":p["id"], "name":p["name"]} for p in storage.objects("project")
            if access.organization_id(p) == oid and access.role(p, actor) == "owner"]


def _validated_grants(oid, actor, role, grants):
    require(oid, actor)
    if role not in ROLES or not isinstance(grants, dict) or any(
            not isinstance(key, str) or value not in access.ROLES for key, value in grants.items()):
        raise storage.Problem("请选择有效的组织角色和项目权限")
    if grants and not set(grants) <= {p["id"] for p in invitation_projects(oid, actor)}:
        raise storage.Problem("不能授予这些项目的访问权限", 403)


def invite(oid, email, actor, *, role="member", grants=None):
    email = email.strip().lower() if isinstance(email,str) else ""
    if len(email)>80 or not email_for_account({"name":email}):
        raise storage.Problem("请输入有效的邮箱地址")
    with storage.LOCK:
        grants = {} if grants is None else grants
        _validated_grants(oid, actor, role, grants)
        if any(item["email"].lower() == email for item in directory(oid)):
            raise storage.Problem("该邮箱已属于组织成员",409)
        token = secrets.token_urlsafe(32)
        identifier = hashlib.sha256(token.encode()).hexdigest()
        now = time.time()
        invite_record = {"id":identifier, "organization_id":oid, "email":email, "expires_at":now+7*86400,
                         "role":role, "grants":grants}
        with storage.db() as conn:
            previous = conn.execute("SELECT id,data FROM objects WHERE kind='organization_invite' AND project=?", (oid,))
            obsolete = [(row["id"],) for row in previous
                        if (item:=json.loads(row["data"]))["email"]==email or item["expires_at"]<=now]
            conn.executemany("DELETE FROM objects WHERE kind='organization_invite' AND id=?",obsolete)
            conn.execute("INSERT INTO objects VALUES(?,?,?,?,?)",
                         ("organization_invite",identifier,actor["id"],oid,json.dumps(invite_record)))
        return {"token":token, "expires_at":invite_record["expires_at"]}


def accept(token, password, actor):
    if not isinstance(token,str) or len(token)!=43:
        raise storage.Problem("邀请链接无效或已过期",404)
    identifier = hashlib.sha256(token.encode()).hexdigest()
    with storage.LOCK,storage.db() as conn:
        row = conn.execute("SELECT owner,data FROM objects WHERE kind='organization_invite' AND id=?", (identifier,)).fetchone()
        invitation = json.loads(row["data"]) if row else None
        if not invitation or invitation["expires_at"] <= time.time():
            raise storage.Problem("邀请链接无效或已过期",404)
        email,oid = invitation["email"],invitation["organization_id"]
        # Check current authority again before redeeming the invitation.
        issuer = conn.execute("SELECT id, role FROM users WHERE id=?", (row["owner"],)).fetchone()
        if not issuer:
            raise storage.Problem("邀请链接已失效", 409)
        role = invitation.get("role", "member")
        grants = invitation.get("grants", {})
        _validated_grants(oid, dict(issuer), role, grants)
        accounts = conn.execute("SELECT id FROM users WHERE lower(name)=?",(email,)).fetchall()
        if len(accounts)>1 or accounts and (not actor or actor["id"] != accounts[0]["id"]):
            raise storage.Problem("请使用受邀邮箱登录后，再打开此邀请链接",409)
        if not accounts and actor:
            raise storage.Problem("请退出当前账户后接受邀请",409)
        if accounts:
            uid = accounts[0]["id"]
        else:
            if not isinstance(password,str) or not 12<=len(password)<=1000:
                raise storage.Problem("请设置至少 12 个字符的密码")
            uid = storage.user_add(email,password,connection=conn)["id"]
        record = _membership(oid,uid,role)
        for pid, permission in grants.items():
            result = conn.execute("SELECT data FROM objects WHERE kind='project' AND id=?", (pid,)).fetchone()
            project = json.loads(result["data"])
            members = access.direct_roles(project)
            if uid in members:
                raise storage.Problem("该成员的项目权限已变更，请重新邀请", 409)
            members[uid] = permission
            project.update(members=list(members), member_roles=members)
            conn.execute("UPDATE objects SET data=? WHERE kind='project' AND id=?",
                         (json.dumps(project, ensure_ascii=False), pid))
        conn.execute("INSERT OR IGNORE INTO objects VALUES(?,?,?,?,?)",
                     ("organization_member",record["id"],None,oid,json.dumps(record)))
        conn.execute("DELETE FROM objects WHERE kind='organization_invite' AND id=?", (identifier,))
        conn.execute("INSERT INTO audit(at,user_id,action,target) VALUES(?,?,?,?)",
                     (time.time(),uid,"accept_organization_invite",oid+":"+uid))
        return {"organization_id":oid}
