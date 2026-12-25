"""Change only the signed-in account's password after verifying its current password."""
import hashlib
import hmac
import secrets
import string
import time

from . import storage as S


def change(actor, session, body):
    current, new, confirm = (body.get(k) for k in ("current_password", "new_password", "confirm_password"))
    if not all(isinstance(value, str) and value for value in (current, new, confirm)):
        raise S.Problem("请输入原密码和两次新密码")
    if new != confirm:
        raise S.Problem("两次输入的新密码不一致")
    if new == current:
        raise S.Problem("新密码不能与原密码相同")
    groups = (string.ascii_lowercase, string.ascii_uppercase, string.digits, string.punctuation)
    if len(new) < 8 or sum(any(c in group for c in new) for group in groups) < 3:
        raise S.Problem("新密码至少 8 个字符，且包含大小写字母、数字、特殊字符中的至少 3 类")
    uid = actor["id"]
    session_id = hashlib.sha256(session.encode()).hexdigest()
    with S.db() as db:
        row = db.execute("SELECT salt,password FROM users WHERE id=?", (uid,)).fetchone()
        failures = db.execute("SELECT COUNT(*) FROM audit WHERE user_id=? AND action=? AND at>?",
                              (uid, "password_rejected", time.time()-300)).fetchone()[0]
    if failures >= 5:
        raise S.Problem("原密码尝试次数过多，请稍后再试", 429)
    if not row or not hmac.compare_digest(S.password_hash(current, row["salt"]), row["password"]):
        S.audit(uid, "password_rejected", "")
        raise S.Problem("原密码不正确", 400, "invalid_current_password")
    salt = secrets.token_hex(16)
    hashed = S.password_hash(new, salt)
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    with S.db() as db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        updated = db.execute("""UPDATE users SET salt=?,password=? WHERE id=? AND salt=?
            AND EXISTS(SELECT 1 FROM sessions WHERE id=? AND user_id=? AND expires>?)""",
            (salt, hashed, uid, row["salt"], session_id, uid, now))
        if not updated.rowcount:
            raise S.Problem("登录状态已变化，请重新登录", 401)
        db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        db.execute("INSERT INTO sessions VALUES(?,?,?,?)",
                   (hashlib.sha256(token.encode()).hexdigest(), uid, csrf, now+86400))
        db.execute("INSERT INTO audit(at,user_id,action,target) VALUES(?,?,?,?)",
                   (now, uid, "password_changed", ""))
    if S.bootstrap_owner(actor["name"]):
        try:
            (S.DATA / "bootstrap-admin.json").unlink(missing_ok=True)
        except OSError:
            S.audit(uid, "bootstrap_cleanup_failed", "")
    return token, csrf
