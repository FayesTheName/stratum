"""Centralised identity: account provisioning, activation/reset tokens, role changes."""
import datetime as dt
import re

from .. import audit, db
from ..errors import ApiError, require
from ..rbac import PRIVILEGED_ROLES
from ..security import hash_password, new_token, password_problems, token_hash

BASE_ROLES_AGENT_MAY_GRANT = {"student", "parent", "teacher"}   # never privileged roles


def _username(conn, first, last):
    base = re.sub(r"[^a-z0-9]", "", (first[:1] + last).lower()) or "user"
    name, i = base, 1
    while db.scalar(conn, "SELECT 1 FROM users WHERE username=?", (name,)):
        i += 1
        name = "%s%d" % (base, i)
    return name


def provision_user(conn, first, last, email, role_key, agent="it", is_demo=0):
    """Create a PENDING account (no password) with a base role. Used by the IT agent during handovers."""
    if role_key not in BASE_ROLES_AGENT_MAY_GRANT:
        raise ApiError(403, "forbidden", "Agents may only grant base roles; '%s' needs a human privilege change." % role_key)
    if email:
        existing = db.row(conn, "SELECT id FROM users WHERE email=?", (email,))
        if existing:
            _grant(conn, existing["id"], role_key, None)
            return existing["id"], False
    uid = db.insert(conn, "users", {"username": _username(conn, first, last), "email": email, "display_name": "%s %s" % (first, last),
                                    "status": "pending", "is_demo": is_demo})
    _grant(conn, uid, role_key, None)
    audit.log(conn, None, "identity.provision", "user", uid, detail={"role": role_key}, agent=agent)
    return uid, True


def _grant(conn, uid, role_key, granted_by):
    conn.execute("INSERT OR IGNORE INTO user_roles (user_id, role_id, granted_by) SELECT ?, id, ? FROM roles WHERE key=?",
                 (uid, granted_by, role_key))


def issue_token(conn, ctx, user_id, purpose):
    require(ctx, "it.users.manage")
    u = db.row(conn, "SELECT id, status FROM users WHERE id=?", (user_id,))
    if not u:
        raise ApiError(404, "not_found", "User not found")
    if u["status"] in ("suspended", "archived"):
        raise ApiError(409, "conflict", "Account is %s." % u["status"])
    tok = new_token(24)
    with db.tx(conn):
        conn.execute("UPDATE account_tokens SET used_at=datetime('now') WHERE user_id=? AND used_at IS NULL", (user_id,))
        db.insert(conn, "account_tokens", {"user_id": user_id, "token_hash": token_hash(tok), "purpose": purpose, "created_by": ctx.user_id,
                                           "expires_at": (dt.datetime.utcnow() + dt.timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")})
        audit.log(conn, ctx, "identity.token.issue", "user", user_id, detail={"purpose": purpose})
    return {"token": tok, "purpose": purpose, "expires_in_days": 7,
            "note": "Deliver this one-time code to the account holder through a verified channel. Email delivery integration is not configured."}


def redeem_token(conn, token, password):
    rec = db.row(conn, "SELECT * FROM account_tokens WHERE token_hash=? AND used_at IS NULL AND expires_at > datetime('now')", (token_hash(token or ""),))
    if not rec:
        raise ApiError(400, "invalid_token", "This activation or reset code is invalid or has expired.")
    problems = password_problems(password)
    if problems:
        raise ApiError(422, "validation", "Password " + "; ".join(problems), {"fields": {"password": "; ".join(problems)}})
    with db.tx(conn):
        conn.execute("UPDATE users SET password_hash=?, status='active', failed_logins=0, locked_until=NULL WHERE id=?",
                     (hash_password(password), rec["user_id"]))
        conn.execute("UPDATE account_tokens SET used_at=datetime('now') WHERE id=?", (rec["id"],))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (rec["user_id"],))
        audit.log(conn, None, "identity.token.redeem", "user", rec["user_id"], detail={"purpose": rec["purpose"]})
    return {"ok": True}


def change_roles(conn, ctx, user_id, roles, confirm):
    """High-impact: change a user's roles. Super Administrator only, explicit confirmation, never self-escalation."""
    require(ctx, "it.privileges.change")
    if user_id == ctx.user_id:
        raise ApiError(403, "forbidden", "You cannot change your own privileges.")
    known = {r["key"] for r in db.rows(conn, "SELECT key FROM roles")}
    bad = [r for r in roles if r not in known]
    if bad:
        raise ApiError(422, "validation", "Unknown roles: %s" % ", ".join(bad))
    if not confirm:
        raise ApiError(428, "confirmation_required", "Changing account privileges is high-impact. Confirm to proceed.")
    before = [r["key"] for r in db.rows(conn, "SELECT r.key FROM user_roles ur JOIN roles r ON r.id=ur.role_id WHERE ur.user_id=?", (user_id,))]
    with db.tx(conn):
        conn.execute("DELETE FROM user_roles WHERE user_id=?", (user_id,))
        for r in roles:
            _grant(conn, user_id, r, ctx.user_id)
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))   # force re-login with new rights
        audit.log(conn, ctx, "identity.roles.change", "user", user_id,
                  detail={"before": before, "after": roles, "privileged_added": sorted(set(roles) & PRIVILEGED_ROLES - set(before))})
    return {"user_id": user_id, "roles": roles}
