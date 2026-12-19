"""AI plans: which models an organization's agents use, and how it moves to a bigger package.

Every organization starts on Aadhi Free, which runs on the Aadhi-hosted open model (no per-token
cost to the customer). Aadhi Pro and Enterprise route the heavy work (App Builder, Application
Factory, agents preparing records) to premium models such as Claude or GPT, billed through Aadhi.
Claude and ChatGPT have no free API tier, so premium routes only exist when the platform operator
configures them (AADHI_PREMIUM_MODEL names a route in AADHI_AI_ROUTES).
"""
import contextvars
import os
import time
import uuid

from . import ai_gateway, identity, storage

PLANS = {
    "free": {
        "name": "Aadhi Free",
        "price": "Free",
        "engine": "Aadhi open model (hosted by Aadhi)",
        "summary": "Every agent, App Builder and Application Factory on the Aadhi-hosted model. Good for trying things out and small teams.",
        "limits": ["100 AI assistant requests a day", "Fair-use App Builder builds", "Publish to yourname.aadhi.online", "Community support"],
    },
    "pro": {
        "name": "Aadhi Pro",
        "price": "Contact us",
        "engine": "Claude and GPT through Aadhi",
        "summary": "Faster, higher-quality results: complete multi-page apps, better records and plans. Usage is billed through Aadhi, no keys to manage.",
        "limits": ["5,000 AI requests a day", "Priority App Builder builds", "Premium models for builds and agents", "Email support"],
    },
    "enterprise": {
        "name": "Aadhi Enterprise",
        "price": "Contact us",
        "engine": "Dedicated models, your cloud or ours",
        "summary": "Dedicated capacity, custom domains, single sign-on, data residency and an SLA.",
        "limits": ["Custom limits", "Custom domains for published apps", "Private model deployment", "Named support engineer"],
    },
}

_tenant = contextvars.ContextVar("aadhi_ai_tenant", default=None)


def initialize():
    with storage.connection() as db:
        db.execute("CREATE TABLE IF NOT EXISTS tenant_ai_plan (tenant_id TEXT PRIMARY KEY, plan TEXT NOT NULL, updated_at BIGINT NOT NULL, updated_by TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS ai_plan_requests (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, uid TEXT NOT NULL, plan TEXT NOT NULL, note TEXT, created_at BIGINT NOT NULL)")


def plan_of(tenant):
    if not tenant:
        return "free"
    with storage.connection() as db:
        row = db.execute("SELECT plan FROM tenant_ai_plan WHERE tenant_id=?", (tenant,)).fetchone()
    return row["plan"] if row and row["plan"] in PLANS else "free"


def premium_route():
    """The configured premium model alias, if the operator set one up and its key is present."""
    alias = os.environ.get("AADHI_PREMIUM_MODEL", "").strip()
    if not alias:
        return None
    try:
        route = ai_gateway.routes().get(alias)
    except ValueError:
        return None
    if not route:
        return None
    if route.get("provider") in ("anthropic", "openai") and not os.environ.get(route.get("key_env", "AADHI_AI_API_KEY")):
        return None
    return alias


def use_tenant(tenant):
    """Mark the organization the current model calls are for (works across the build thread)."""
    return _tenant.set(tenant)


def model_for(default=None):
    """Premium model for paid organizations when configured; otherwise the default model."""
    tenant = _tenant.get()
    if tenant and plan_of(tenant) != "free":
        alias = premium_route()
        if alias:
            return alias
    return default


def engines():
    provider = os.environ.get("AADHI_AI_PROVIDER", "ollama")
    local_model = os.environ.get("AADHI_AI_MODEL", "qwen3:8b")
    try:
        configured = ai_gateway.routes()
    except ValueError:
        configured = {}
    providers = {r.get("provider") for r in configured.values()}
    premium = premium_route()
    return [
        {"id": "aadhi", "name": "Aadhi open model", "detail": local_model + (" on Aadhi servers" if provider == "ollama" else ""),
         "plans": ["free", "pro", "enterprise"], "status": "active" if provider == "ollama" else "available"},
        {"id": "claude", "name": "Claude (Anthropic)", "detail": "Best for App Builder and long documents",
         "plans": ["pro", "enterprise"], "status": "active" if provider == "anthropic" or (premium and configured[premium].get("provider") == "anthropic") else ("configured" if "anthropic" in providers else "with Pro")},
        {"id": "openai", "name": "GPT (OpenAI)", "detail": "Alternative premium model",
         "plans": ["pro", "enterprise"], "status": "configured" if "openai" in providers else "with Pro"},
    ]


def _usage(tenant):
    day = int(time.time() // 86400)
    limit = int(os.environ.get("AADHI_ASSISTANT_DAILY_LIMIT", "100"))
    with storage.connection() as db:
        row = db.execute("SELECT requests FROM assistant_usage WHERE tenant_id=? AND day=?", (tenant, day)).fetchone()
    return {"used": row["requests"] if row else 0, "limit": limit, "resets_at": (day + 1) * 86400 * 1000}


def overview(uid, tenant):
    with storage.connection() as db:
        role = identity.require_membership(db, uid, tenant)
        requests = [dict(r) for r in db.execute(
            "SELECT id,plan,note,created_at FROM ai_plan_requests WHERE tenant_id=? ORDER BY created_at DESC LIMIT 5", (tenant,)).fetchall()]
    plan = plan_of(tenant)
    return {"plan": plan, "plans": [{"id": k, **v} for k, v in PLANS.items()], "engines": engines(), "usage": _usage(tenant),
            "premium_ready": bool(premium_route()), "requests": requests, "can_manage": role in ("owner", "admin")}


def request_upgrade(uid, tenant, plan, note=""):
    if plan not in ("pro", "enterprise"):
        raise ValueError("Choose Pro or Enterprise")
    note = (note or "").strip()[:1000]
    with storage.connection() as db:
        role = identity.require_membership(db, uid, tenant)
        if role not in ("owner", "admin"):
            raise PermissionError("Only an owner or admin can change the plan")
        rid = uuid.uuid4().hex
        db.execute("INSERT INTO ai_plan_requests VALUES (?,?,?,?,?,?)", (rid, tenant, uid, plan, note, int(time.time() * 1000)))
    try:
        from . import notifications
        notifications.send(tenant, "info", f"{PLANS[plan]['name']} requested",
                           "The Aadhi team will contact you to set up billing and switch your agents to premium models.",
                           link="/ai-hub")
    except Exception:
        pass
    return {"id": rid, "plan": plan, "status": "requested"}


def set_plan(tenant, plan, by="operator"):
    """Operator action (CLI/admin) once billing is agreed."""
    if plan not in PLANS:
        raise ValueError("Unknown plan")
    with storage.connection() as db:
        db.execute("DELETE FROM tenant_ai_plan WHERE tenant_id=?", (tenant,))
        db.execute("INSERT INTO tenant_ai_plan VALUES (?,?,?,?)", (tenant, plan, int(time.time() * 1000), by))
