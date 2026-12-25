"""Self-service removal of a local account and its private records."""
import json
import logging
import re
import shutil

from . import jobs, storage

log = logging.getLogger(__name__)
PERSONAL_KINDS = (
    "user_profile", "agent_memory", "run", "conversation", "feedback", "dashboard",
    "home_folder", "home_artifact", "home_rating", "mcp_oauth_code", "mcp_oauth_access", "mcp_oauth_refresh",
)
CLEANUP_KIND = "account_run_cleanup"


def _clear_membership(conn, user_id):
    rows = conn.execute("SELECT kind,id,data FROM objects WHERE kind IN ('project','organization_group')")
    for row in rows.fetchall():
        value = json.loads(row["data"])
        members = value.get("members", [])
        roles = value.get("member_roles", {})
        if user_id not in members and user_id not in roles:
            continue
        value["members"] = [member for member in members if member != user_id]
        if "member_roles" in value:
            roles.pop(user_id, None)
        conn.execute("UPDATE objects SET data=? WHERE kind=? AND id=?",
                     (json.dumps(value, ensure_ascii=False), row["kind"], row["id"]))
    conn.execute("DELETE FROM objects WHERE kind='organization_member' AND json_extract(data,'$.user_id')=?",
                 (user_id,))


def delete_account(actor, confirm):
    if confirm is not True:
        raise storage.Problem("请确认删除账号")
    user_id = actor["id"]
    with storage.LOCK:
        with storage.db() as conn:
            conn.execute("PRAGMA secure_delete=ON")
            conn.execute("BEGIN IMMEDIATE")
            account = conn.execute("SELECT role FROM users WHERE id=?", (user_id,)).fetchone()
            if not account:
                raise storage.Problem("请先登录", 401, "unauthenticated")
            if account["role"] == "admin" and not conn.execute(
                "SELECT 1 FROM users WHERE role='admin' AND id<>? LIMIT 1", (user_id,)
            ).fetchone():
                raise storage.Problem("此账号是实例的最后一位管理员，请先添加另一位管理员。", 409, "last_admin")
            runs = [json.loads(row[0]) for row in conn.execute(
                "SELECT data FROM objects WHERE kind='run' AND owner=?", (user_id,)
            )]
            if any(run["status"] not in jobs.FINAL | {"clarifying"} or run["id"] in jobs.PROCS for run in runs):
                raise storage.Problem("此账号仍有运行中的任务，请结束后再删除。", 409, "account_busy")

            _clear_membership(conn, user_id)
            conn.execute("UPDATE objects SET data=json_set(data,'$.creator','') WHERE kind='organization_api_key' AND owner=?",
                         (user_id,))
            conn.execute("UPDATE objects SET data=json_remove(data,'$.created_by') WHERE kind='release' AND json_extract(data,'$.created_by')=?",
                         (user_id,))
            kinds = ",".join("?" for _ in PERSONAL_KINDS)
            conn.execute(f"DELETE FROM objects WHERE owner=? AND kind IN ({kinds})", (user_id, *PERSONAL_KINDS))
            conn.execute("UPDATE objects SET owner=NULL WHERE owner=?", (user_id,))
            conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM audit WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM users WHERE id=?", (user_id,))
            for run in runs:
                conn.execute("INSERT OR IGNORE INTO objects VALUES (?,?,NULL,NULL,?)",
                             (CLEANUP_KIND, run["id"], json.dumps({"id": run["id"]})))
            if storage.bootstrap_owner(actor["name"]):
                conn.execute("INSERT OR IGNORE INTO objects VALUES (?,?,NULL,NULL,?)",
                             (CLEANUP_KIND, "bootstrap-admin", '{"id":"bootstrap-admin"}'))
        finish_cleanup()


def finish_cleanup():
    with storage.LOCK:
        for item in storage.objects(CLEANUP_KIND):
            key = item["id"]
            try:
                if key == "bootstrap-admin":
                    (storage.DATA / "bootstrap-admin.json").unlink(missing_ok=True)
                elif re.fullmatch(r"[0-9a-f]{24}", key):
                    root = storage.DATA / "runs"
                    if root.is_symlink():
                        raise OSError("Run storage is a symbolic link")
                    folder = root / key
                    if folder.is_symlink():
                        folder.unlink()
                    elif folder.exists():
                        shutil.rmtree(folder)
                storage.delete(CLEANUP_KIND, key)
            except OSError:
                log.exception("Unable to finish account deletion file cleanup")
