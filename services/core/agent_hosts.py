"""Give every agent in a workspace its own address: <workspace>-<agent>.<sites domain>.

Each organization gets a short workspace handle (for example "acme"). Every built-in
agent and every agent made in Agent Builder then has a stable address such as
acme-erp.aadhi.online. The address opens the workspace scoped to that agent, so a
team can bookmark, share, monitor and support each agent separately.

Addresses use a single DNS label, so the existing *.aadhi.online wildcard
certificate and DNS record cover them with no per-agent setup. Agent addresses and
published app addresses share one namespace and are checked against each other,
so neither can take the other's name.
"""
import os
import re
import time

from .identity import require_membership
from .storage import connection

BUILTIN = {
    # key: (title, workspace path)
    "erp": ("ERP Operations Agent", "/erp"),
    "apps": ("App Builder", "/builder"),
    "agents": ("Agent Builder", "/agent-builder"),
    "systems": ("Agents in your systems", "/actions"),
    "tasks": ("Tasks & schedules", "/tasks"),
    "tower": ("Agent Tower", "/agent-tower"),
}
RESERVED = {"www", "api", "app", "admin", "aadhi", "workspace", "static", "assets", "preview", "sites", "mail"}
LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
HANDLE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,22}[a-z0-9])$")


def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS workspace_handles (
            tenant_id TEXT PRIMARY KEY REFERENCES tenants(id), handle TEXT NOT NULL UNIQUE, created_at BIGINT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS agent_hosts (
            label TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id), kind TEXT NOT NULL,
            agent_key TEXT NOT NULL, created_at BIGINT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS agent_hosts_tenant ON agent_hosts(tenant_id)")
        db.execute("""CREATE TABLE IF NOT EXISTS session_handoffs (
            code_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), session_expires BIGINT NOT NULL,
            target_host TEXT NOT NULL, expires_at BIGINT NOT NULL)""")


def enabled():
    """Per-agent subdomains (acme-erp.aadhi.online) are off unless the operator turns them on.

    Every agent address opened the same workspace, needed a cross-origin sign-in hand-off and
    shared the *.aadhi.online namespace with customers' published apps, for no isolation benefit.
    Agents now have plain links inside the workspace (aadhi.online/erp); old addresses redirect.
    """
    return os.environ.get("AADHI_AGENT_SUBDOMAINS", "0") == "1"


def public_url():
    return os.environ.get("AADHI_PUBLIC_URL", "").strip().rstrip("/")


def domain():
    return os.environ.get("AADHI_SITES_DOMAIN", "").strip().lower()


def slugify(text, limit):
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return slug[:limit].strip("-")


def _taken(db, label):
    if label in RESERVED:
        return True
    if db.execute("SELECT 1 FROM agent_hosts WHERE label=?", (label,)).fetchone():
        return True
    try:
        return bool(db.execute("SELECT 1 FROM published_sites WHERE slug=?", (label,)).fetchone())
    except Exception:
        return False


def label_in_use(label):
    """True when an agent address already uses this label (checked before an app is published)."""
    with connection() as db:
        return bool(db.execute("SELECT 1 FROM agent_hosts WHERE label=?", (label,)).fetchone())


def _handle(db, tenant):
    row = db.execute("SELECT handle FROM workspace_handles WHERE tenant_id=?", (tenant,)).fetchone()
    if row:
        return row["handle"]
    name = db.execute("SELECT name FROM tenants WHERE id=?", (tenant,)).fetchone()
    base = slugify(name["name"] if name else "", 60) or "team"
    if len(base) > 20:  # keep whole words: "aadhi-qa-automated-check" -> "aadhi-qa-automated"
        cut = base[:21].rsplit("-", 1)[0] if "-" in base[:21] else ""
        base = cut if len(cut) >= 3 else base[:20].strip("-")
    if len(base) < 3:
        base = (base + "-team")[:20]
    candidate, n = base, 1
    while (db.execute("SELECT 1 FROM workspace_handles WHERE handle=?", (candidate,)).fetchone()
           or any(_taken(db, f"{candidate}-{key}") for key in BUILTIN)):
        n += 1
        candidate = f"{base[:20 - len(str(n)) - 1]}-{n}"
    db.execute("INSERT INTO workspace_handles VALUES (?,?,?)", (tenant, candidate, int(time.time())))
    return candidate


def _custom_key(name, used):
    base = slugify(name, 18) or "agent"
    key, n = base, 1
    while key in used or key in BUILTIN:
        n += 1
        key = f"{base[:18 - len(str(n)) - 1]}-{n}"
    return key


def _sync(db, tenant):
    """Make sure the workspace handle and an address for every live agent exist."""
    handle = _handle(db, tenant)
    rows = {r["agent_key"]: r for r in db.execute("SELECT * FROM agent_hosts WHERE tenant_id=?", (tenant,)).fetchall()}
    now = int(time.time())
    for key in BUILTIN:
        if key not in rows:
            label = f"{handle}-{key}"
            if not _taken(db, label):
                db.execute("INSERT INTO agent_hosts VALUES (?,?,?,?,?)", (label, tenant, "builtin", key, now))
    try:
        custom = db.execute("SELECT id,name FROM custom_agents WHERE tenant_id=? AND status!='retired' ORDER BY created_at",
                            (tenant,)).fetchall()
    except Exception:
        custom = []
    have = {r["agent_key"] for r in rows.values() if r["kind"] == "custom"}
    used = {r["label"][len(handle) + 1:] for r in rows.values() if r["label"].startswith(handle + "-")}
    for agent in custom:
        ref = "custom:" + agent["id"]
        if ref in have:
            continue
        key = _custom_key(agent["name"], used)
        label = f"{handle}-{key}"
        if len(label) > 63 or _taken(db, label):
            continue
        used.add(key)
        db.execute("INSERT INTO agent_hosts VALUES (?,?,?,?,?)", (label, tenant, "custom", ref, now))
    return handle


def _view(db, row, handle):
    if row["kind"] == "builtin":
        title, path = BUILTIN.get(row["agent_key"], (row["agent_key"], "/app"))
        status = "active"
    else:
        agent_id = row["agent_key"].split(":", 1)[1]
        found = db.execute("SELECT name,status FROM custom_agents WHERE id=?", (agent_id,)).fetchone()
        if not found:
            return None
        title, path, status = found["name"], "/agent-builder?agent=" + agent_id, found["status"]
    if enabled():
        host = row["label"] + ("." + domain() if domain() else "")
        url = "https://" + host if domain() else None
    else:
        host = (public_url().split("://", 1)[-1] if public_url() else "") + path
        url = public_url() + path if public_url() else None
    return {"label": row["label"], "host": host, "url": url, "subdomain": enabled(),
            "kind": row["kind"], "agent": row["agent_key"], "title": title, "path": path, "status": status,
            "workspace": handle}


def list_hosts(uid, tenant):
    with connection() as db:
        require_membership(db, uid, tenant)
        db.execute("BEGIN IMMEDIATE")
        handle = _sync(db, tenant)
        rows = db.execute("SELECT * FROM agent_hosts WHERE tenant_id=? ORDER BY kind, created_at", (tenant,)).fetchall()
        hosts = [v for v in (_view(db, r, handle) for r in rows) if v and v["status"] != "retired"]
    return {"workspace": handle, "domain": domain() or None, "subdomains": enabled(), "hosts": hosts}


def set_handle(uid, tenant, handle):
    handle = (handle or "").strip().lower()
    if not HANDLE.match(handle) or handle in RESERVED:
        raise ValueError("Use 3 to 24 lowercase letters, numbers and hyphens for the workspace name")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Only owners and admins can rename the workspace address")
        current = _sync(db, tenant)
        if handle == current:
            return list_hosts(uid, tenant)
        if db.execute("SELECT 1 FROM workspace_handles WHERE handle=?", (handle,)).fetchone():
            raise FileExistsError("That workspace name is already taken")
        rows = db.execute("SELECT * FROM agent_hosts WHERE tenant_id=?", (tenant,)).fetchall()
        renamed = []
        for r in rows:
            suffix = r["label"][len(current) + 1:]
            label = f"{handle}-{suffix}"
            if len(label) > 63 or (_taken(db, label) and not label.startswith(current + "-")):
                raise FileExistsError(f"{label} is already in use")
            renamed.append((label, r["label"]))
        db.execute("UPDATE workspace_handles SET handle=? WHERE tenant_id=?", (handle, tenant))
        for new, old in renamed:
            db.execute("UPDATE agent_hosts SET label=? WHERE label=?", (new, old))
    return list_hosts(uid, tenant)


def resolve(label, uid=None):
    """Public lookup for an agent address. The organization id is returned only to its members."""
    label = (label or "").strip().lower()
    if not LABEL.match(label):
        return None
    with connection() as db:
        row = db.execute("SELECT * FROM agent_hosts WHERE label=?", (label,)).fetchone()
        if not row:
            return None
        handle = db.execute("SELECT handle FROM workspace_handles WHERE tenant_id=?", (row["tenant_id"],)).fetchone()
        view = _view(db, row, handle["handle"] if handle else "")
        if not view or view["status"] == "retired":
            return None
        view["member"] = False
        if uid:
            try:
                require_membership(db, uid, row["tenant_id"])
                view["member"] = True
                view["tenant_id"] = row["tenant_id"]
            except Exception:
                pass
    return view


# ---------------------------------------------------------------- single sign-on across agent addresses
# Each agent address is its own browser origin, so the workspace sign-in (kept per origin) does not
# carry over. Opening an address from the workspace hands over a one-time code in the URL fragment
# (never sent to servers or logs); the agent address redeems it once, within a minute, for a new
# session that ends when the original session ends.

HANDOFF_TTL = 60


def create_handoff(token, uid, host):
    import hashlib
    import secrets
    host = (host or "").strip().lower()
    root = bool(domain()) and host == domain()  # back to the main workspace from an agent address
    label = "" if root else host.split(".", 1)[0]
    if not root and (not LABEL.match(label) or (domain() and host != f"{label}.{domain()}")):
        raise ValueError("Unknown agent address")
    with connection() as db:
        if not root:
            row = db.execute("SELECT tenant_id FROM agent_hosts WHERE label=?", (label,)).fetchone()
            if not row:
                raise LookupError("Unknown agent address")
            require_membership(db, uid, row["tenant_id"])
        session = db.execute("SELECT expires_at FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        if not session:
            raise PermissionError("Session expired")
        code = secrets.token_urlsafe(32)
        now = int(time.time())
        db.execute("DELETE FROM session_handoffs WHERE expires_at<?", (now,))
        db.execute("INSERT INTO session_handoffs VALUES (?,?,?,?,?)",
                   (hashlib.sha256(code.encode()).hexdigest(), uid, session["expires_at"], label, now + HANDOFF_TTL))
    return {"code": code, "expires_in": HANDOFF_TTL}


def redeem_handoff(code, label):
    import hashlib
    import secrets
    if not isinstance(code, str) or not 20 <= len(code) <= 100:
        raise PermissionError("Invalid sign-in link")
    now = int(time.time())
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        digest = hashlib.sha256(code.encode()).hexdigest()
        row = db.execute("SELECT * FROM session_handoffs WHERE code_hash=?", (digest,)).fetchone()
        db.execute("DELETE FROM session_handoffs WHERE code_hash=?", (digest,))
        if not row or row["expires_at"] < now or row["target_host"] != (label or "") or row["session_expires"] <= now:
            raise PermissionError("This sign-in link has expired. Open the agent again from the workspace.")
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions(token_hash,user_id,expires_at,issued_at) VALUES (?,?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), row["user_id"], row["session_expires"], now))
    return {"access_token": token, "token_type": "bearer", "expires_in": row["session_expires"] - now}


# ---------------------------------------------------------------- what an agent address shows

ACTIVITY_KINDS = {"erp": ("run",), "apps": ("build",), "agents": ("agent_run",), "systems": ("action",), "tasks": ("run",), "tower": None}


def summary(uid, tenant, label, activity):
    """This agent's own work: counts, approvals waiting and recent runs (not the whole workspace)."""
    with connection() as db:
        require_membership(db, uid, tenant)
        row = db.execute("SELECT * FROM agent_hosts WHERE label=? AND tenant_id=?", (label, tenant)).fetchone()
        if not row:
            raise LookupError("Unknown agent address")
        handle = db.execute("SELECT handle FROM workspace_handles WHERE tenant_id=?", (tenant,)).fetchone()
        view = _view(db, row, handle["handle"] if handle else "")
    items = activity.get("items", [])
    if row["kind"] == "custom":
        items = [i for i in items if i["kind"] == "agent_run" and i.get("agent") == view["title"]]
    else:
        kinds = ACTIVITY_KINDS.get(row["agent_key"])
        if kinds:
            items = [i for i in items if i["kind"] in kinds]
        if row["agent_key"] == "erp":
            items = [i for i in items if "ERP" in (i.get("source") or "") + (i.get("agent") or "")]
        elif row["agent_key"] == "tasks":
            items = [i for i in items if (i.get("source") or "").lower().startswith("task")]
    counts = {}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {"agent": view, "counts": counts, "recent": items[:8]}
