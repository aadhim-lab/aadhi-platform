"""Account lifecycle: email verification, the 7-day trial, subscription state, workspace
environments, policy acceptance and the platform operator role.

Trial rules
-----------
* A new organization's trial starts when its owner verifies their email (or at sign-up when
  verification is switched off). It lasts AADHI_TRIAL_DAYS (default 7).
* AADHI_TRIAL_REMINDER_DAYS (default 2) before the end, owners and billing contacts get an email
  with a link to pay, or to ask for an invoice.
* At the end the workspace becomes read-only (status `expired`) and owners are told the date on
  which the workspace data will be reset.
* AADHI_TRIAL_RESET_GRACE_DAYS (default 3) later, workspace data (tasks, plans, runs, agents,
  connectors, apps, files) is deleted. Accounts, memberships, billing records and the audit history
  are kept, so the organization can pay and start again.
* Paid periods follow the same notices and read-only state when they lapse; data of a paid
  organization is never reset automatically.
"""
import logging
import os
import secrets
import time

from . import identity, mailer
from .storage import connection, initialize as initialize_storage

log = logging.getLogger(__name__)

TERMS_VERSION = "2026-12-28"
ENVIRONMENTS = {
    "sandbox": "Sandbox (demo): for learning with Aadhi's built-in sample company. Do not connect your real systems yet.",
    "dev": "Development: your own connected systems, for building and trying agents.",
    "test": "Test: your own connected systems, for acceptance testing before production.",
    "prod": "Production: your live systems. Every write action still waits for approval.",
}
STATUSES = ("pending_verification", "trial", "active", "expired", "complimentary")
DAY = 86400


def _int_env(name, default):
    try:
        return int(float(os.environ.get(name, default)))
    except ValueError:
        return int(default)


def trial_days():
    return max(1, _int_env("AADHI_TRIAL_DAYS", "7"))


def reminder_days():
    return max(0, _int_env("AADHI_TRIAL_REMINDER_DAYS", "2"))


def reset_grace_days():
    return max(0, _int_env("AADHI_TRIAL_RESET_GRACE_DAYS", "3"))


def verification_required():
    """Verification is enforced whenever email can be delivered (or when forced on)."""
    mode = os.environ.get("AADHI_EMAIL_VERIFICATION", "auto").strip().lower()
    if mode in ("off", "0", "false", "no"):
        return False
    if mode in ("required", "on", "1", "true", "yes"):
        return True
    return mailer.configured()


def confirm_hours():
    """How long a new account may work before its email address must be confirmed."""
    return max(0, _int_env("AADHI_CONFIRM_EMAIL_HOURS", "72"))


DEFAULT_PLATFORM_ADMINS = "admin@aadhi.io,ops@aadhi.io,finance@aadhi.io"


def platform_admins():
    """Aadhi operators. Defaults to the company mailboxes until named people are configured."""
    raw = os.environ.get("AADHI_PLATFORM_ADMINS", "").strip() or DEFAULT_PLATFORM_ADMINS
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def is_platform_admin(email):
    """An operator address counts only once its owner has proven the mailbox (link from email), or for an
    account that existed before verification; an account self-registered while email was off never does."""
    email = (email or "").strip().lower()
    if email not in platform_admins():
        return False
    with connection() as db:
        row = db.execute("SELECT email_verified_method FROM users WHERE email=?", (email,)).fetchone()
    return bool(row and row["email_verified_method"] in ("link", "legacy"))


_ready = set()

def _database_key():
    return os.environ.get("AADHI_DATABASE_URL") or os.environ.get("AADHI_DB_PATH", "data/aadhi.db")

def ensure_ready():
    """Create the account tables once per database, for code paths that run before startup finished."""
    key = _database_key()
    if key not in _ready:
        initialize_storage()  # the organizations it refers to
        initialize()

def initialize():
    with connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS email_verifications (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            expires_at BIGINT NOT NULL,
            created_at BIGINT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS subscriptions (
            tenant_id TEXT PRIMARY KEY,
            plan TEXT NOT NULL DEFAULT 'trial',
            status TEXT NOT NULL,
            started_at BIGINT,
            ends_at BIGINT,
            reminder_sent_at BIGINT,
            expired_at BIGINT,
            reset_at BIGINT,
            billing_cycle TEXT,
            updated_at BIGINT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tenant_settings (
            tenant_id TEXT PRIMARY KEY,
            environment TEXT NOT NULL DEFAULT 'sandbox',
            environment_ack_by TEXT,
            environment_ack_at BIGINT,
            policy_version TEXT,
            updated_at BIGINT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS account_events (
            id TEXT PRIMARY KEY,
            tenant_id TEXT,
            user_id TEXT,
            action TEXT NOT NULL,
            detail TEXT,
            occurred_at BIGINT NOT NULL
        )
        """)
        # Organizations that existed before trials keep working without an end date.
        db.execute("""INSERT INTO subscriptions(tenant_id,plan,status,started_at,updated_at)
                      SELECT id,'complimentary','complimentary',?,? FROM tenants
                      WHERE id NOT IN (SELECT tenant_id FROM subscriptions)""", (_now(), _now()))
        admin_orgs = [r["tenant_id"] for r in db.execute(
            """SELECT m.tenant_id,u.email FROM memberships m JOIN users u ON u.id=m.user_id JOIN subscriptions s ON s.tenant_id=m.tenant_id
               WHERE m.role='owner' AND s.plan='trial' AND u.email_verified_method IN ('link','legacy')""") if is_platform_admin(r["email"])]
    if admin_orgs:
        mark_internal(admin_orgs)
    _ready.add(_database_key())


def _now():
    return int(time.time())


def record(db, tenant, user, action, detail=""):
    import uuid
    db.execute("INSERT INTO account_events(id,tenant_id,user_id,action,detail,occurred_at) VALUES (?,?,?,?,?,?)",
               (str(uuid.uuid4()), tenant, user, action, (detail or "")[:500], int(time.time() * 1000)))


# ---------------------------------------------------------------- sign-up and verification

def on_registered(user_id, tenant_id, email, later=None):
    """Start the organization's trial and ask for the email address to be confirmed.

    The trial starts straight away, so a new person can get something done before opening their mailbox.
    `later` runs the email after the answer has been sent: a slow mail server must not hold up sign-up."""
    now = _now()
    needs = verification_required()
    with connection() as db:
        if needs:
            db.execute("UPDATE users SET email_verified_at=NULL WHERE id=?", (user_id,))
        else:
            db.execute("UPDATE users SET email_verified_at=?,email_verified_method='auto' WHERE id=? AND email_verified_at IS NULL", (now, user_id))
        if tenant_id:
            db.execute("INSERT INTO subscriptions(tenant_id,plan,status,started_at,ends_at,updated_at) VALUES (?,?,?,?,?,?)",
                       (tenant_id, "trial", "trial", now, now + trial_days() * DAY, now))
            db.execute("INSERT INTO tenant_settings(tenant_id,environment,updated_at) VALUES (?,?,?)",
                       (tenant_id, "sandbox", now))
            record(db, tenant_id, user_id, "organization_created")
    if needs:
        (later or (lambda task, *args: task(*args)))(send_verification, user_id)


def start_waiting_trials(user_id):
    """Accounts from before trials started at sign-up were left waiting for the email: start theirs at the next visit."""
    now = _now()
    with connection() as db:
        waiting = [r["tenant_id"] for r in db.execute(
            """SELECT s.tenant_id FROM subscriptions s JOIN memberships m ON m.tenant_id=s.tenant_id
               WHERE m.user_id=? AND m.role='owner' AND s.status='pending_verification'""", (user_id,))]
        for tenant in waiting:
            if db.execute("""UPDATE subscriptions SET status='trial',started_at=?,ends_at=?,updated_at=?
                             WHERE tenant_id=? AND status='pending_verification'""",
                          (now, now + trial_days() * DAY, now, tenant)).rowcount:
                record(db, tenant, user_id, "trial_started")


def confirmation_reached(user_id):
    with connection() as db:
        row = db.execute("SELECT email FROM users WHERE id=?", (user_id,)).fetchone()
    return bool(row and mailer.reached(row["email"], "verification"))


def resend_failed_confirmations(now=None):
    """Send confirmation links again that the mail server refused. While nothing goes out, one address
    is tried every half hour; as soon as mail works again, everyone who missed their link gets it."""
    if not mailer.configured():
        return 0
    now = (now or _now()) * 1000
    with connection() as db:
        missed = db.execute("""SELECT u.id,MAX(o.created_at) AS tried,
                                      SUM(CASE WHEN o.error NOT LIKE '%uthentication%' THEN 1 ELSE 0 END) AS refused
                               FROM users u JOIN email_outbox o ON o.recipient=u.email AND o.kind='verification'
                               WHERE u.email_verified_at IS NULL AND u.suspended_at IS NULL AND o.created_at>?
                               GROUP BY u.id HAVING SUM(CASE WHEN o.status='sent' THEN 1 ELSE 0 END)=0 ORDER BY tried""",
                            (now - 14 * DAY * 1000,)).fetchall()
        last = db.execute("SELECT status,created_at FROM email_outbox WHERE status<>'logged' ORDER BY created_at DESC LIMIT 1").fetchone()
    sent = 0
    working = bool(last and last["status"] == "sent")
    for person in missed:
        if (person["refused"] or 0) >= 3:
            continue  # this address itself is refused
        if not working and now - last["created_at"] < 1_800_000:
            break
        try:
            working = send_verification(person["id"])["sent"]
        except OverflowError:
            continue
        if not working:
            break
        sent += 1
    return sent


def owner_confirmed(tenant):
    """Whether Aadhi may send mail for this organization: an owner has a confirmed address."""
    if not verification_required():
        return True
    with connection() as db:
        return bool(db.execute("""SELECT 1 FROM memberships m JOIN users u ON u.id=m.user_id
                                  WHERE m.tenant_id=? AND m.role='owner' AND u.email_verified_at IS NOT NULL LIMIT 1""", (tenant,)).fetchone())


def confirm_by(tenant):
    """When the owner's email address has to be confirmed at the latest (epoch seconds)."""
    return (subscription(tenant).get("started_at") or 0) + confirm_hours() * 3600


# What reaches other people under Aadhi's name waits for a confirmed address, whatever the account's age.
_NEEDS_CONFIRMED = ("/invitations", "/sites", "/environment", "/owner")


def needs_confirmed_email(user_id, tenant, rest=""):
    """The message to show when this person has to confirm their email before this change, else None."""
    if not verification_required() or is_verified(user_id):
        return None
    if rest.startswith(_NEEDS_CONFIRMED):
        return "Confirm your email address first: open the link we sent you, or choose “Send it again” at the top of the page."
    # Nobody is locked out over a message that Aadhi itself could not deliver.
    if confirm_by(tenant) <= _now() and confirmation_reached(user_id):
        return "Confirm your email address to carry on: open the link we sent you, or choose “Send it again” at the top of the page."
    return None


def send_verification(user_id):
    with connection() as db:
        user = db.execute("SELECT email,email_verified_at,email_verified_method FROM users WHERE id=?", (user_id,)).fetchone()
        # Accounts accepted without a check (email delivery was off) can still prove their mailbox later.
        if not user or (user["email_verified_at"] and user["email_verified_method"] != "auto"):
            return {"sent": False, "verified": True}
        recent = db.execute("SELECT COUNT(*) AS n FROM email_verifications WHERE user_id=? AND created_at>?",
                            (user_id, _now() - 3600)).fetchone()["n"]
        if recent >= 5:
            raise OverflowError("Too many verification emails. Try again in an hour.")
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO email_verifications(token_hash,user_id,expires_at,created_at) VALUES (?,?,?,?)",
                   (identity.digest(token), user_id, _now() + 2 * DAY, _now()))
    link = f"{mailer.public_url()}/workspace?verify={token}"
    status = mailer.send(user["email"], "Verify your email for Aadhi", "Confirm your email address", [
        "Welcome to Aadhi. Your workspace is ready, and you can use it right away.",
        "Please confirm that this is your email address, so that you keep access and can invite your team. The link works for 48 hours.",
    ], ("Verify email", link), kind="verification")
    return {"sent": status == "sent", "delivery": status}


def verify_email(token):
    now = _now()
    with connection() as db:
        row = db.execute("SELECT user_id FROM email_verifications WHERE token_hash=? AND expires_at>?",
                         (identity.digest(token.strip()), now)).fetchone()
        if not row:
            raise LookupError("This verification link is invalid or has expired. Sign in to send a new one.")
        uid = row["user_id"]
        db.execute("UPDATE users SET email_verified_at=?,email_verified_method='link' WHERE id=? AND (email_verified_at IS NULL OR email_verified_method='auto')", (now, uid))
        db.execute("DELETE FROM email_verifications WHERE user_id=?", (uid,))
        owned = [r["tenant_id"] for r in db.execute(
            "SELECT tenant_id FROM memberships WHERE user_id=? AND role='owner'", (uid,))]
        for tenant in owned:
            db.execute("""UPDATE subscriptions SET status='trial',started_at=?,ends_at=?,updated_at=?
                          WHERE tenant_id=? AND status='pending_verification'""",
                       (now, now + trial_days() * DAY, now, tenant))
            record(db, tenant, uid, "email_verified")
        email = db.execute("SELECT email FROM users WHERE id=?", (uid,)).fetchone()["email"]
    # Aadhi's own operators run internal organizations: no trial clock and no billing.
    if is_platform_admin(email):
        mark_internal(owned)
    return {"verified": True, "user_id": uid}


def mark_internal(tenants):
    now = _now()
    with connection() as db:
        for tenant in tenants:
            db.execute("""UPDATE subscriptions SET plan='internal',status='complimentary',ends_at=NULL,expired_at=NULL,updated_at=?
                          WHERE tenant_id=? AND status<>'active'""", (now, tenant))
            record(db, tenant, None, "internal_organization")


def is_verified(user_id):
    with connection() as db:
        row = db.execute("SELECT email_verified_at FROM users WHERE id=?", (user_id,)).fetchone()
    return bool(row and row["email_verified_at"])


def profile(user_id):
    with connection() as db:
        row = db.execute("SELECT email,email_verified_at,terms_version,terms_accepted_at,created_at FROM users WHERE id=?",
                         (user_id,)).fetchone()
    if not row:
        return {}
    return {"email": row["email"], "email_verified": bool(row["email_verified_at"]),
            "verification_required": verification_required(),
            "confirmation_sent": bool(row["email_verified_at"]) or mailer.reached(row["email"], "verification"),
            "terms_version": row["terms_version"], "current_terms_version": TERMS_VERSION,
            "platform_admin": is_platform_admin(row["email"]),
            "operator_pending": row["email"] in platform_admins() and not is_platform_admin(row["email"])}


def accept_terms(user_id):
    with connection() as db:
        db.execute("UPDATE users SET terms_version=?,terms_accepted_at=? WHERE id=?", (TERMS_VERSION, _now(), user_id))
    return {"terms_version": TERMS_VERSION}


# ---------------------------------------------------------------- subscription state

def subscription(tenant):
    with connection() as db:
        row = db.execute("SELECT * FROM subscriptions WHERE tenant_id=?", (tenant,)).fetchone()
    if not row:
        return {"tenant_id": tenant, "plan": "complimentary", "status": "complimentary", "ends_at": None}
    return dict(row)


PAUSED_MESSAGE = "Your trial or plan has ended, so agents and tasks are paused. Request a quote under Plan & billing to continue."


class PlanEnded(RuntimeError):
    """Work was refused because the organization's trial or plan has ended."""

    def __init__(self):
        super().__init__(PAUSED_MESSAGE)


def _lapsed(sub, now):
    """Ended, also in the minutes before the worker's sweep has marked it."""
    return sub["status"] == "expired" or bool(sub["status"] in ("trial", "active") and sub.get("ends_at") and sub["ends_at"] <= now)


def paused_tenants():
    """SQL subquery: the organizations whose trial or plan has ended. Nothing of theirs runs in the background.
    Their work stays where it is and goes on when they have a plan. Call it outside an open transaction."""
    ensure_ready()
    return ("(SELECT tenant_id FROM subscriptions WHERE status='expired' OR "
            f"(status IN ('trial','active') AND ends_at IS NOT NULL AND ends_at<={_now()}))")


def require_plan(tenant):
    """The last guard before something that costs money, such as a call to an AI model."""
    if tenant:
        ensure_ready()
        if not writable(tenant):
            raise PlanEnded()


def describe(tenant):
    """Subscription state with what the workspace may do, for the banner and billing page."""
    sub = subscription(tenant)
    now = _now()
    ends = sub.get("ends_at")
    status = sub["status"] = "expired" if _lapsed(sub, now) else sub["status"]
    days_left = max(0, -(-(ends - now) // DAY)) if ends and status in ("trial", "active") else None
    reset_on = None
    if status == "expired" and not sub.get("reset_at") and sub.get("plan") == "trial":
        reset_on = (sub.get("expired_at") or ends or now) + reset_grace_days() * DAY
    return {**sub, "days_left": days_left, "read_only": status in ("expired",),
            "reset_on": reset_on, "trial_days": trial_days(), "grace_days": reset_grace_days()}


def writable(tenant):
    return not _lapsed(subscription(tenant), _now())


def activate_paid(db, tenant, plan, cycle, by=None):
    """Extend a paid period from today or from the current end, whichever is later."""
    now = _now()
    row = db.execute("SELECT status,ends_at FROM subscriptions WHERE tenant_id=?", (tenant,)).fetchone()
    base = now
    if row and row["status"] == "active" and row["ends_at"] and row["ends_at"] > now:
        base = row["ends_at"]
    ends = base + (365 if cycle == "yearly" else 30) * DAY
    if row:
        db.execute("""UPDATE subscriptions SET plan=?,status='active',started_at=COALESCE(started_at,?),ends_at=?,
                      billing_cycle=?,reminder_sent_at=NULL,expired_at=NULL,updated_at=? WHERE tenant_id=?""",
                   (plan, now, ends, cycle, now, tenant))
    else:
        db.execute("INSERT INTO subscriptions(tenant_id,plan,status,started_at,ends_at,billing_cycle,updated_at) VALUES (?,?,?,?,?,?,?)",
                   (tenant, plan, "active", now, ends, cycle, now))
    # Paid plans use the premium model routes (see ai_plans).
    ai_plan = "enterprise" if plan == "enterprise" else "pro"
    db.execute("""INSERT INTO tenant_ai_plan(tenant_id,plan,updated_at,updated_by) VALUES (?,?,?,?)
                  ON CONFLICT(tenant_id) DO UPDATE SET plan=excluded.plan,updated_at=excluded.updated_at,updated_by=excluded.updated_by""",
               (tenant, ai_plan, now * 1000, by))
    record(db, tenant, by, "subscription_activated", f"{plan} {cycle} until {ends}")
    return ends


def admin_set_subscription(admin_email, tenant, status=None, extend_days=None, plan=None):
    if not is_platform_admin(admin_email):
        raise PermissionError("Platform administrator required")
    now = _now()
    with connection() as db:
        row = db.execute("SELECT * FROM subscriptions WHERE tenant_id=?", (tenant,)).fetchone()
        if not row:
            raise LookupError("Organization not found")
        ends = row["ends_at"] or now
        if extend_days:
            ends = max(ends, now) + int(extend_days) * DAY
        new_status = status or ("trial" if row["status"] in ("expired", "pending_verification") and row["plan"] == "trial" else row["status"])
        if extend_days and new_status == "expired":
            new_status = "trial" if row["plan"] == "trial" else "active"
        if new_status not in STATUSES:
            raise ValueError("Unknown status")
        db.execute("""UPDATE subscriptions SET status=?,plan=?,ends_at=?,expired_at=CASE WHEN ?='expired' THEN expired_at ELSE NULL END,
                      reminder_sent_at=CASE WHEN ? IS NULL THEN reminder_sent_at ELSE NULL END,updated_at=? WHERE tenant_id=?""",
                   (new_status, plan or row["plan"], None if new_status == "complimentary" else ends, new_status, extend_days, now, tenant))
        record(db, tenant, None, "subscription_changed_by_operator", f"{admin_email}: {new_status} {plan or row['plan']} +{extend_days or 0}d")
    return describe(tenant)


def list_organizations(admin_email):
    if not is_platform_admin(admin_email):
        raise PermissionError("Platform administrator required")
    with connection() as db:
        rows = db.execute("""SELECT t.id,t.name,t.created_at,s.plan,s.status,s.ends_at,s.reset_at,
                                (SELECT u.email FROM memberships m JOIN users u ON u.id=m.user_id
                                  WHERE m.tenant_id=t.id AND m.role='owner' LIMIT 1) AS owner_email,
                                (SELECT COUNT(*) FROM memberships m WHERE m.tenant_id=t.id) AS members
                             FROM tenants t LEFT JOIN subscriptions s ON s.tenant_id=t.id
                             ORDER BY t.created_at DESC LIMIT 500""").fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- environments

def environment(tenant):
    with connection() as db:
        row = db.execute("SELECT environment,environment_ack_at,policy_version FROM tenant_settings WHERE tenant_id=?",
                         (tenant,)).fetchone()
    env = row["environment"] if row else "sandbox"
    return {"environment": env, "description": ENVIRONMENTS[env],
            "acknowledged_at": row["environment_ack_at"] if row else None,
            "options": [{"id": k, "description": v} for k, v in ENVIRONMENTS.items()]}


def set_environment(uid, tenant, env, acknowledge):
    if env not in ENVIRONMENTS:
        raise ValueError("Unknown environment")
    now = _now()
    with connection() as db:
        role = identity.require_membership(db, uid, tenant)
        if not identity.can(role, "environment"):
            raise PermissionError("Owner or admin required")
        if env != "sandbox" and not acknowledge:
            raise ValueError("Confirm that your organization is responsible for actions in its own systems")
        db.execute("""INSERT INTO tenant_settings(tenant_id,environment,environment_ack_by,environment_ack_at,policy_version,updated_at)
                      VALUES (?,?,?,?,?,?) ON CONFLICT(tenant_id) DO UPDATE SET environment=excluded.environment,
                      environment_ack_by=COALESCE(excluded.environment_ack_by,tenant_settings.environment_ack_by),
                      environment_ack_at=COALESCE(excluded.environment_ack_at,tenant_settings.environment_ack_at),
                      policy_version=COALESCE(excluded.policy_version,tenant_settings.policy_version),updated_at=excluded.updated_at""",
                   (tenant, env, uid if env != "sandbox" else None, now if env != "sandbox" else None,
                    TERMS_VERSION if env != "sandbox" else None, now))
        record(db, tenant, uid, "environment_changed", env)
    return environment(tenant)


# ---------------------------------------------------------------- lifecycle sweep

def _contacts(db, tenant):
    return [r["email"] for r in db.execute(
        """SELECT u.email FROM memberships m JOIN users u ON u.id=m.user_id
           WHERE m.tenant_id=? AND m.role IN ('owner','billing')""", (tenant,))]


def _name(db, tenant):
    row = db.execute("SELECT name FROM tenants WHERE id=?", (tenant,)).fetchone()
    return row["name"] if row else "your organization"


def _date(ts):
    return time.strftime("%d %b %Y", time.gmtime(ts))


def sweep(now=None):
    """Send trial/period reminders, expire lapsed workspaces and reset expired trials after the grace period.
    Runs from the worker every few minutes; each step is recorded so nothing is sent twice."""
    from . import notifications
    now = now or _now()
    billing_link = f"{mailer.public_url()}/billing"
    done = {"reminded": 0, "expired": 0, "reset": 0, "links_resent": resend_failed_confirmations(now)}
    with connection() as db:
        due_reminders = db.execute("""SELECT tenant_id,plan,status,ends_at FROM subscriptions
            WHERE status IN ('trial','active') AND ends_at IS NOT NULL AND reminder_sent_at IS NULL AND ends_at-?<=?""",
            (now, reminder_days() * DAY if reminder_days() else 0)).fetchall()
        expiring = db.execute("""SELECT tenant_id,plan,status,ends_at FROM subscriptions
            WHERE status IN ('trial','active') AND ends_at IS NOT NULL AND ends_at<=?""", (now,)).fetchall()
        resets = db.execute("""SELECT tenant_id,expired_at FROM subscriptions
            WHERE status='expired' AND plan='trial' AND reset_at IS NULL AND expired_at IS NOT NULL AND expired_at+?<=?""",
            (reset_grace_days() * DAY, now)).fetchall()
    for row in due_reminders:
        if row["ends_at"] <= now:
            continue
        with connection() as db:
            claimed = db.execute("UPDATE subscriptions SET reminder_sent_at=? WHERE tenant_id=? AND reminder_sent_at IS NULL",
                                 (now, row["tenant_id"])).rowcount
            contacts, name = _contacts(db, row["tenant_id"]), _name(db, row["tenant_id"])
            if claimed:
                what = "free trial" if row["status"] == "trial" else "paid plan"
                notifications.notify(db, row["tenant_id"], "info", f"Your {what} ends on {_date(row['ends_at'])}",
                                     "Request a quote for a plan to keep your agents and data running.", "/billing")
        if not claimed:
            continue
        done["reminded"] += 1
        for email in contacts:
            if row["status"] == "trial":
                paragraphs = [f"The free Aadhi trial for <b>{name}</b> ends on <b>{_date(row['ends_at'])}</b>.",
                              "To keep your agents, apps and data, choose a plan and select <i>Request for quote</i> on the billing page. "
                              "Our team will email you a quote within one business day.",
                              f"If you do nothing, the workspace becomes read-only on that date and its data is reset {reset_grace_days()} days later."]
            else:
                paragraphs = [f"The Aadhi plan for <b>{name}</b> renews on <b>{_date(row['ends_at'])}</b>.",
                              "Request a quote for the next period from the billing page to avoid interruption."]
            mailer.send(email, f"Your Aadhi {'trial' if row['status'] == 'trial' else 'plan'} ends on {_date(row['ends_at'])}",
                        "Keep your Aadhi workspace running", paragraphs, ("Request for quote", billing_link),
                        kind="trial_reminder", tenant=row["tenant_id"])
    for row in expiring:
        with connection() as db:
            claimed = db.execute("UPDATE subscriptions SET status='expired',expired_at=?,updated_at=? WHERE tenant_id=? AND status IN ('trial','active')",
                                 (now, now, row["tenant_id"])).rowcount
            contacts, name = _contacts(db, row["tenant_id"]), _name(db, row["tenant_id"])
            if claimed:
                record(db, row["tenant_id"], None, "subscription_expired", row["plan"])
                notifications.notify(db, row["tenant_id"], "failure", "Your workspace is read-only",
                                     "The trial or plan has ended. Agents, schedules and queued work are paused. Request a quote for a plan to continue.", "/billing")
        if not claimed:
            continue
        done["expired"] += 1
        reset_date = _date(now + reset_grace_days() * DAY)
        for email in contacts:
            if row["plan"] == "trial":
                paragraphs = [f"The free trial for <b>{name}</b> has ended and the workspace is now read-only. Agents, schedules and queued work are paused.",
                              f"Start a plan before <b>{reset_date}</b> to continue where you left off. After that date the workspace data "
                              "(tasks, runs, agents, connections and apps) is reset; your account and team stay.",
                              "Request a quote from the billing page and our team will email you within one business day. Need more time? Reply to this email."]
            else:
                paragraphs = [f"The paid period for <b>{name}</b> has ended and the workspace is read-only until it is renewed. Agents, schedules and queued work are paused.",
                              "Your data is kept. Request a quote from the billing page to renew."]
            mailer.send(email, "Your Aadhi workspace is read-only", "Your workspace is paused", paragraphs,
                        ("Request for quote", billing_link), kind="trial_expired", tenant=row["tenant_id"])
    for row in resets:
        with connection() as db:
            claimed = db.execute("UPDATE subscriptions SET reset_at=?,updated_at=? WHERE tenant_id=? AND reset_at IS NULL",
                                 (now, now, row["tenant_id"])).rowcount
            contacts, name = _contacts(db, row["tenant_id"]), _name(db, row["tenant_id"])
        if not claimed:
            continue
        reset_workspace_data(row["tenant_id"])
        with connection() as db:
            record(db, row["tenant_id"], None, "workspace_reset", "trial ended without payment")
        done["reset"] += 1
        for email in contacts:
            mailer.send(email, "Your Aadhi trial workspace was reset", "Trial workspace reset", [
                f"As announced, the trial data for <b>{name}</b> has been reset.",
                "Your account and team are still here. Request a quote for a plan any time to start again.",
            ], ("Request for quote", billing_link), kind="trial_reset", tenant=row["tenant_id"])
    return done


# Kept on reset: who the organization is, who belongs to it, what it paid and what happened.
KEEP_ON_RESET = {"tenants", "users", "memberships", "team_invitations", "team_audit", "sessions", "subscriptions",
                 "tenant_settings", "account_events", "billing_orders", "tenant_ai_plan", "ai_plan_requests",
                 "workspace_handles", "email_outbox", "assistant_usage", "notifications", "notification_reads"}
CHILD_TABLES = [
    ("paused_schedules", "schedule_id", "schedules"),
    ("artifact_revisions", "artifact_id", "artifacts"),
    ("artifact_revisions", "base_id", "artifacts"),
    ("artifact_validation_details", "validation_id", "artifact_validations"),
    ("browser_execution_reports", "session_id", "browser_sessions"),
    ("connector_usage", "connector_id", "connectors"),
]


def _tenant_tables():
    with connection() as db:
        if os.environ.get("AADHI_DATABASE_URL"):
            rows = db.execute("""SELECT table_name AS name FROM information_schema.columns
                                 WHERE table_schema='public' AND column_name='tenant_id'""").fetchall()
            return sorted({r["name"] for r in rows})
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return sorted(n for n in names if "tenant_id" in {c[1] for c in db.execute(f"PRAGMA table_info({n})")})


def reset_workspace_data(tenant):
    """Delete an organization's workspace data, children first, retrying tables blocked by foreign keys."""
    tables = set(_tenant_tables())
    for child, column, parent in CHILD_TABLES:
        if parent in tables:
            try:
                with connection() as db:
                    db.execute(f"DELETE FROM {child} WHERE {column} IN (SELECT id FROM {parent} WHERE tenant_id=?)", (tenant,))
            except Exception:  # noqa: BLE001 - table may not exist in this deployment
                pass
    remaining = [t for t in tables if t not in KEEP_ON_RESET]
    for _ in range(6):
        blocked = []
        for table in remaining:
            try:
                with connection() as db:
                    db.execute(f"DELETE FROM {table} WHERE tenant_id=?", (tenant,))
            except Exception:  # noqa: BLE001 - a child row still points here; retry next pass
                blocked.append(table)
        if not blocked:
            return []
        remaining = blocked
    log.warning("Reset of %s left rows in %s", tenant, remaining)
    return remaining
