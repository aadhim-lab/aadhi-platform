"""Password reset by email and the operator back office (support tools for Aadhi's own staff).

Operators never see or set a customer's password: they send a reset link to the customer's own mailbox,
or, when mail cannot reach them, hand over a one-time link that expires within the hour. Every operator
action is written to account_events so the customer organization keeps an audit trail.
"""
import secrets
import time

from . import accounts, identity, mailer
from .security import hash_password
from .storage import connection

RESET_SECONDS = 3600
RESETS_PER_HOUR = 5


def initialize():
    with connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS password_resets (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            expires_at BIGINT NOT NULL,
            created_at BIGINT NOT NULL,
            requested_by TEXT
        )
        """)


def _now():
    return int(time.time())


def _require_operator(admin_email):
    if not accounts.is_platform_admin(admin_email):
        raise PermissionError("Platform administrator required")


def _user(db, user_id):
    row = db.execute("SELECT id,email,suspended_at FROM users WHERE id=?", (user_id,)).fetchone()
    if not row:
        raise LookupError("User not found")
    return row


def _tenants_of(db, user_id):
    return [r["tenant_id"] for r in db.execute("SELECT tenant_id FROM memberships WHERE user_id=?", (user_id,))]


def _issue_reset(user_id, requested_by=None):
    with connection() as db:
        recent = db.execute("SELECT COUNT(*) AS n FROM password_resets WHERE user_id=? AND created_at>?",
                            (user_id, _now() - 3600)).fetchone()["n"]
        if recent >= RESETS_PER_HOUR:
            raise OverflowError("Too many password reset requests. Try again in an hour.")
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO password_resets(token_hash,user_id,expires_at,created_at,requested_by) VALUES (?,?,?,?,?)",
                   (identity.digest(token), user_id, _now() + RESET_SECONDS, _now(), requested_by))
    return token, f"{mailer.public_url()}/workspace?reset={token}"


def _send_reset_mail(email, link, by_operator=False):
    lines = ["We received a request to reset the password for your Aadhi account.",
             "The link works once and expires in 1 hour. If you did not ask for this, you can ignore this email; your password stays the same."]
    if by_operator:
        lines[0] = "Aadhi support sent you this link to set a new password for your account."
    return mailer.send(email, "Reset your Aadhi password", "Set a new password", lines, ("Set new password", link), kind="password_reset")


# ------------------------------------------------------------------ self-service

def request_reset(email):
    """Always answers the same way, so the form never reveals whether an address has an account."""
    email = (email or "").strip().lower()
    with connection() as db:
        row = db.execute("SELECT id,suspended_at FROM users WHERE email=?", (email,)).fetchone()
    if row and not row["suspended_at"]:
        try:
            _, link = _issue_reset(row["id"])
            _send_reset_mail(email, link)
        except OverflowError:
            pass
    return {"requested": True}


def peek_reset(token):
    with connection() as db:
        row = db.execute("""SELECT u.email FROM password_resets r JOIN users u ON u.id=r.user_id
                            WHERE r.token_hash=? AND r.expires_at>?""", (identity.digest((token or "").strip()), _now())).fetchone()
    if not row:
        raise LookupError("This reset link is invalid or has expired. Request a new one.")
    return {"email": row["email"]}


def complete_reset(token, password):
    password_hash = hash_password(password)  # raises ValueError for a password that is too short
    now = _now()
    with connection() as db:
        row = db.execute("SELECT user_id FROM password_resets WHERE token_hash=? AND expires_at>?",
                         (identity.digest((token or "").strip()), now)).fetchone()
        if not row:
            raise LookupError("This reset link is invalid or has expired. Request a new one.")
        uid = row["user_id"]
        user = _user(db, uid)
        if user["suspended_at"]:
            raise PermissionError("This account is suspended. Contact Aadhi support.")
        db.execute("UPDATE users SET password_hash=? WHERE id=?", (password_hash, uid))
        db.execute("DELETE FROM password_resets WHERE user_id=?", (uid,))
        db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))  # sign out everywhere
        # Opening the link proves the mailbox, so an unconfirmed address counts as confirmed.
        db.execute("UPDATE users SET email_verified_at=?,email_verified_method='link' WHERE id=? AND (email_verified_at IS NULL OR email_verified_method='auto')",
                   (now, uid))
        for tenant in _tenants_of(db, uid):
            db.execute("""UPDATE subscriptions SET status='trial',started_at=?,ends_at=?,updated_at=?
                          WHERE tenant_id=? AND status='pending_verification'""",
                       (now, now + accounts.trial_days() * accounts.DAY, now, tenant))
            accounts.record(db, tenant, uid, "password_reset")
        email = user["email"]
    mailer.send(email, "Your Aadhi password was changed", "Password changed", [
        "The password for your Aadhi account was just changed, and every device was signed out.",
        "If this was not you, reply to this email or contact admin@aadhi.io straight away.",
    ], kind="security")
    return {"reset": True, "email": email}


# --------------------------------------------------------------- operator tools

def find_users(admin_email, query="", limit=50):
    _require_operator(admin_email)
    q = (query or "").strip().lower()
    with connection() as db:
        rows = db.execute("""SELECT u.id,u.email,u.created_at,u.email_verified_at,u.email_verified_method,u.suspended_at,u.last_login_at,
                                    (SELECT COUNT(*) FROM memberships m WHERE m.user_id=u.id) AS organizations
                             FROM users u WHERE LOWER(u.email) LIKE ? ORDER BY u.created_at DESC LIMIT ?""",
                          (f"%{q}%", max(1, min(int(limit), 200)))).fetchall()
        result = []
        for r in rows:
            item = dict(r)
            item["memberships"] = [dict(m) for m in db.execute(
                """SELECT m.tenant_id,t.name,m.role FROM memberships m JOIN tenants t ON t.id=m.tenant_id
                   WHERE m.user_id=? ORDER BY t.name""", (r["id"],))]
            result.append(item)
    return result


def _audit_user(db, user_id, action, detail):
    tenants = _tenants_of(db, user_id) or [None]
    for tenant in tenants:
        accounts.record(db, tenant, user_id, action, detail)


def operator_send_reset(admin_email, user_id):
    _require_operator(admin_email)
    with connection() as db:
        user = _user(db, user_id)
    if user["suspended_at"]:
        raise ValueError("Restore the account before sending a reset link")
    _, link = _issue_reset(user_id, requested_by=admin_email)
    status = _send_reset_mail(user["email"], link, by_operator=True)
    with connection() as db:
        _audit_user(db, user_id, "operator_password_reset", f"{admin_email}: reset link {status}")
    result = {"email": user["email"], "delivery": status, "expires_in": RESET_SECONDS}
    if status != "sent":
        # Mail did not go out: give the operator the one-time link to pass on through a channel they trust.
        result["link"] = link
    return result


def operator_verify_email(admin_email, user_id):
    _require_operator(admin_email)
    now = _now()
    with connection() as db:
        user = _user(db, user_id)
        db.execute("UPDATE users SET email_verified_at=?,email_verified_method='operator' WHERE id=?", (now, user_id))
        db.execute("DELETE FROM email_verifications WHERE user_id=?", (user_id,))
        for tenant in [r["tenant_id"] for r in db.execute("SELECT tenant_id FROM memberships WHERE user_id=? AND role='owner'", (user_id,))]:
            db.execute("""UPDATE subscriptions SET status='trial',started_at=?,ends_at=?,updated_at=?
                          WHERE tenant_id=? AND status='pending_verification'""",
                       (now, now + accounts.trial_days() * accounts.DAY, now, tenant))
        _audit_user(db, user_id, "operator_email_confirmed", admin_email)
    return {"email": user["email"], "verified": True}


def operator_sign_out(admin_email, user_id):
    _require_operator(admin_email)
    with connection() as db:
        user = _user(db, user_id)
        count = db.execute("SELECT COUNT(*) AS n FROM sessions WHERE user_id=?", (user_id,)).fetchone()["n"]
        db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        _audit_user(db, user_id, "operator_signed_out", f"{admin_email}: {count} sessions")
    return {"email": user["email"], "sessions_ended": count}


def operator_suspend(admin_email, user_id, suspended, reason=""):
    _require_operator(admin_email)
    with connection() as db:
        user = _user(db, user_id)
        if suspended and user["email"].lower() == (admin_email or "").strip().lower():
            raise ValueError("You cannot suspend your own account")
        db.execute("UPDATE users SET suspended_at=? WHERE id=?", (_now() if suspended else None, user_id))
        if suspended:
            db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM password_resets WHERE user_id=?", (user_id,))
        _audit_user(db, user_id, "operator_suspended" if suspended else "operator_restored", f"{admin_email}: {reason}".strip(": "))
    return {"email": user["email"], "suspended": bool(suspended)}


def organization_detail(admin_email, tenant):
    _require_operator(admin_email)
    since_day = _now() // 86400 - 29
    with connection() as db:
        org = db.execute("SELECT id,name,created_at FROM tenants WHERE id=?", (tenant,)).fetchone()
        if not org:
            raise LookupError("Organization not found")
        members = [dict(r) for r in db.execute(
            """SELECT u.id,u.email,m.role,u.created_at,u.email_verified_at,u.email_verified_method,u.suspended_at,u.last_login_at
               FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.tenant_id=?
               ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'admin' THEN 1 ELSE 2 END, u.email""", (tenant,))]
        invitations = [dict(r) for r in db.execute(
            "SELECT email,role,expires_at FROM team_invitations WHERE tenant_id=? AND expires_at>?", (tenant, _now()))]
        events = [dict(r) for r in db.execute(
            """SELECT e.action,e.detail,e.occurred_at,u.email AS user_email FROM account_events e
               LEFT JOIN users u ON u.id=e.user_id WHERE e.tenant_id=? ORDER BY e.occurred_at DESC LIMIT 60""", (tenant,))]
        orders = [dict(r) for r in db.execute(
            """SELECT id,plan,cycle,total,method,status,invoice_no,payment_ref,created_at,paid_at FROM billing_orders
               WHERE tenant_id=? ORDER BY created_at DESC LIMIT 30""", (tenant,))]
        ai_requests = 0
        if _has_columns(db, "assistant_usage", ("tenant_id", "day", "requests")):
            ai_requests = db.execute("SELECT COALESCE(SUM(requests),0) AS n FROM assistant_usage WHERE tenant_id=? AND day>=?",
                                     (tenant, since_day)).fetchone()["n"]
    records = {}
    for table in accounts._tenant_tables():
        if table in ("memberships", "subscriptions", "tenant_settings", "account_events", "billing_orders", "assistant_usage"):
            continue
        try:
            with connection() as db:
                n = db.execute(f'SELECT COUNT(*) AS n FROM "{table}" WHERE tenant_id=?', (tenant,)).fetchone()["n"]
        except Exception:
            continue
        if n:
            records[table] = n
    return {
        "organization": dict(org),
        "subscription": accounts.describe(tenant),
        "environment": accounts.environment(tenant),
        "members": members,
        "invitations": invitations,
        "usage": {"ai_requests_30d": ai_requests, "records": dict(sorted(records.items(), key=lambda kv: -kv[1])),
                  "total_records": sum(records.values())},
        "orders": orders,
        "events": events,
    }


def _has_columns(db, table, columns):
    import os
    try:
        if os.environ.get("AADHI_DATABASE_URL"):
            rows = db.execute("SELECT column_name FROM information_schema.columns WHERE table_name=?", (table,)).fetchall()
            names = {r["column_name"] for r in rows}
        else:
            names = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
    except Exception:
        return False
    return set(columns) <= names
