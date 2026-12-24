"""Project grants and organization groups for the access control settings."""
import secrets

from . import storage as S, settings_data

ROLES = ("viewer", "contributor", "owner")
MODULES = ("modeling", "knowledge")
DEFAULT_ORG = "default"


def organization_id(project):
    return project.get("organization_id", DEFAULT_ORG)


def organization_groups(org):
    return S.objects("organization_group", project=org)


def direct_roles(project):
    return {**dict.fromkeys(project.get("members", []), "viewer"), **project.get("member_roles", {})}


def role(project, user):
    if user["role"] == "admin":
        return "owner"
    if user["role"] == "organization_api":
        return "owner" if user["organization_id"] == organization_id(project) else None
    if user["role"] == "project_api":
        return "contributor" if user["project_id"] == project["id"] else None
    uid = user["id"]
    direct = direct_roles(project).get(uid)
    if direct == "owner" or not project.get("group_roles"):
        return direct
    candidates = [direct] if direct else []
    for group in organization_groups(organization_id(project)):
        grant = project["group_roles"].get(group["id"])
        if grant in ROLES and uid in group["members"]:
            candidates.append(grant)
    return max(candidates, key=ROLES.index, default=None)


def viewer_permissions(project):
    return {key: project.get("viewer_permissions", {}).get(key, "read") for key in MODULES}


def capabilities(project, user):
    grant = role(project, user)
    permissions = viewer_permissions(project)
    return {
        "role": grant,
        "modeling": grant != "viewer" or permissions["modeling"] == "read",
        "knowledge": grant != "viewer" or permissions["knowledge"] == "read",
    }


def require(project, user, *, owner=False, module=None, write=False):
    current = capabilities(project, user)
    if (owner and current["role"] != "owner" or
        module and not current[module] or
        write and current["role"] not in ("owner", "contributor")):
        raise S.Problem("当前项目权限不足", 403)
    return current


def org_accounts(org):
    memberships = {}
    for item in S.objects("organization_member"):
        memberships.setdefault(item["user_id"], set()).add(item["organization_id"])
    for item in S.objects("project"):
        for uid in direct_roles(item):
            memberships.setdefault(uid, set()).add(organization_id(item))
    with S.db() as conn:
        accounts = [dict(row) for row in conn.execute("SELECT id,name,role FROM users ORDER BY name COLLATE NOCASE")]
    for user in accounts:
        user["email"] = settings_data.email_for_account(user)
    return [user for user in accounts if user["role"] == "admin" or org in memberships.get(user["id"], set())]


def add_org_account(org, uid):
    S.put("organization_member", {"id": org+":"+uid, "user_id": uid, "organization_id": org}, project=org)


def save_group(org, body):
    name = settings_data.bounded_text(body.get("name"), 80, "群组名称", required=True)
    members = body.get("members", [])
    if not isinstance(members, list) or any(not isinstance(uid, str) for uid in members):
        raise S.Problem("请选择有效的组织成员")
    with S.LOCK:
        valid = {user["id"] for user in org_accounts(org)}
        if not set(members) <= valid:
            raise S.Problem("请选择有效的组织成员")
        if any(group["name"].casefold() == name.casefold() for group in organization_groups(org)):
            raise S.Problem("组织内已存在同名群组", 409)
        group = {"id": secrets.token_hex(12), "name": name, "members": list(dict.fromkeys(members))}
        S.put("organization_group", group, project=org)
        return group


def snapshot(project, actor):
    org = organization_id(project)
    accounts = org_accounts(org)
    groups = organization_groups(org)
    grants, group_roles = direct_roles(project), project.get("group_roles", {})
    manage = role(project, actor) == "owner"
    rows = [
        {**user, "permission": "owner" if user["role"] == "admin" else grants[user["id"]],
         "locked": user["role"] == "admin" or user["id"] == actor["id"]}
        for user in accounts if user["role"] == "admin" or user["id"] in grants
    ]
    return {
        "can_manage": manage, "members": rows, "viewer_permissions": viewer_permissions(project),
        "groups": [{**group, "permission": group_roles[group["id"]]} for group in groups if group["id"] in group_roles],
        "available_members": [user for user in accounts if user["role"] != "admin" and user["id"] not in grants] if manage else [],
        "available_groups": [group for group in groups if group["id"] not in group_roles] if manage else [],
    }


def update_grant(project, actor, subject, key, permission):
    if permission is not None and permission not in ROLES:
        raise S.Problem("无效的项目角色")
    org = organization_id(project)
    if subject == "members":
        account = next((user for user in org_accounts(org) if user["id"] == key), None)
        if account is None:
            raise S.Problem("该成员不属于当前组织", 404)
        if key == actor["id"] or account["role"] == "admin":
            raise S.Problem("自己的权限和管理员权限不可更改", 403)
        grants = direct_roles(project)
        if permission is None:
            grants.pop(key, None)
        else:
            grants[key] = permission
            add_org_account(org, key)
        project.update(members=list(grants), member_roles=grants)
    else:
        group = next((group for group in organization_groups(org) if group["id"] == key), None)
        if group is None:
            raise S.Problem("该群组不属于当前组织", 404)
        grants = dict(project.get("group_roles", {}))
        if permission is None:
            grants.pop(key, None)
        else:
            grants[key] = permission
        proposed = {**project, "group_roles": grants}
        if role(proposed, actor) != role(project, actor):
            raise S.Problem("自己的权限不可更改", 403)
        project["group_roles"] = grants
    S.put("project", project, project=project["id"])
    from . import review
    if review.enabled(project):
        review.revoke_changed(project,actor)
    S.audit(actor["id"], "update_project_access", project["id"])
