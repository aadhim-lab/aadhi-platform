"""Spending caps for the paid cloud models (Claude, OpenAI, DeepSeek, Ollama Cloud).

Every cloud call is priced from its token counts (or, when a provider streams without usage, from
the text length at ~4 characters a token) and added to a per-day, per-provider, per-organization
ledger. Three limits apply, all in US dollars and all set in platform.env:

* AADHI_<PROVIDER>_BUDGET_USD   total spend allowed on that provider's key (the prepaid credit)
* AADHI_<PROVIDER>_DAILY_USD    spend per UTC day on that provider, across all organizations
* AADHI_ORG_DAILY_USD           spend per UTC day for one organization, across all providers

When a limit is reached the provider is skipped and the router falls back to the next model, ending
on the Aadhi-hosted model, which has no per-token cost. <PROVIDER> is ANTHROPIC, OPENAI, DEEPSEEK
or OLLAMA. Prices are list prices per million tokens; unknown models are priced high on purpose.
"""
import logging
import os
import threading
import time
from contextlib import contextmanager

from . import storage

log = logging.getLogger("aadhi.ai_budget")

PAID = ("claude", "openai", "deepseek", "ollama_cloud")
ENV = {"claude": "ANTHROPIC", "openai": "OPENAI", "deepseek": "DEEPSEEK", "ollama_cloud": "OLLAMA"}

# Defaults sized for the prepaid demo credit: DeepSeek $10, Claude $20, OpenAI $10.
DEFAULT_BUDGET = {"claude": 20.0, "openai": 10.0, "deepseek": 10.0, "ollama_cloud": 10.0}
DEFAULT_DAILY = {"claude": 3.0, "openai": 1.5, "deepseek": 1.5, "ollama_cloud": 1.0}
DEFAULT_ORG_DAILY = 1.0

# USD per million tokens (input, output). DeepSeek uses its peak-hour rates to stay on the safe side.
PRICES = {
    "deepseek-flash": (0.30, 1.20),
    "deepseek-v4-pro": (1.32, 3.96),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-fable-5-2": (8.00, 40.00),
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6.2-sol": (2.00, 10.00),
    "gpt-6.3-astra": (8.00, 40.00),
}
# Input the provider still had from the call before, which agents send again with every step (https://api-docs.deepseek.com/quick_start/pricing).
# Providers without an entry are counted at the full price.
REPEATED = {"deepseek-flash": 0.006, "deepseek-v4-pro": 0.044}
UNKNOWN_PRICE = (8.00, 40.00)
OLLAMA_CLOUD_PRICE = (0.50, 2.00)  # subscription plan; priced so heavy use still shows up

_lock = threading.Lock()


def _money(name, default):
    try:
        return max(0.0, float(os.environ.get(name, "") or default))
    except ValueError:
        return default


def budget(provider):
    return _money(f"AADHI_{ENV[provider]}_BUDGET_USD", DEFAULT_BUDGET[provider])


def daily(provider):
    return _money(f"AADHI_{ENV[provider]}_DAILY_USD", DEFAULT_DAILY[provider])


def org_daily():
    return _money("AADHI_ORG_DAILY_USD", DEFAULT_ORG_DAILY)


def price(provider, model):
    if provider == "ollama_cloud":
        return OLLAMA_CLOUD_PRICE
    model = (model or "").lower()
    if model in PRICES:
        return PRICES[model]
    # Dated or suffixed ids (claude-haiku-5-5-20261101, gpt-6-luna-2026-09-22) price as their family.
    for known in sorted(PRICES, key=len, reverse=True):
        if model.startswith(known):
            return PRICES[known]
    return UNKNOWN_PRICE


def cost(provider, model, input_tokens, output_tokens, repeated_tokens=0):
    """``repeated_tokens`` is the part of the input that the provider read from its cache."""
    rate_in, rate_out = price(provider, model)
    repeated = min(max(0, repeated_tokens), max(0, input_tokens))
    rate_repeated = next((REPEATED[k] for k in REPEATED if (model or "").lower().startswith(k)), rate_in) if provider != "ollama_cloud" else rate_in
    return ((max(0, input_tokens) - repeated) * rate_in + repeated * rate_repeated + max(0, output_tokens) * rate_out) / 1_000_000


def tokens(chars):
    return (max(0, int(chars)) + 3) // 4


def _day():
    return int(time.time() // 86400)


_TABLE = ("CREATE TABLE IF NOT EXISTS ai_spend (day BIGINT NOT NULL, provider TEXT NOT NULL, tenant_id TEXT NOT NULL, "
          "micro_usd BIGINT NOT NULL DEFAULT 0, requests BIGINT NOT NULL DEFAULT 0, "
          "input_tokens BIGINT NOT NULL DEFAULT 0, output_tokens BIGINT NOT NULL DEFAULT 0, "
          "PRIMARY KEY (day, provider, tenant_id))")


def initialize():
    with storage.connection() as db:
        db.execute(_TABLE)


@contextmanager
def _ledger():
    """A connection with the ledger table present (created on first use on any database)."""
    with storage.connection() as db:
        try:
            db.execute("SELECT 1 FROM ai_spend WHERE 1=0").fetchall()
        except Exception:  # noqa: BLE001 - table missing
            db.rollback() if hasattr(db, "rollback") else None
            db.execute(_TABLE)
        yield db


def current_tenant(tenant=None):
    if tenant:
        return tenant
    try:
        from . import ai_plans
        return ai_plans._tenant.get() or ""
    except Exception:  # noqa: BLE001 - plans module unavailable: unattributed spend
        return ""


def _spent(db, sql, args):
    row = db.execute(sql, args).fetchone()
    value = row["spent"] if row else 0
    return (value or 0) / 1_000_000


def blocked(provider, tenant=None):
    """Why ``provider`` may not be used now (a short reason), or None when it is within its limits."""
    if provider not in PAID:
        return None
    tenant = current_tenant(tenant)
    try:
        day = _day()
        with _ledger() as db:
            total = _spent(db, "SELECT SUM(micro_usd) AS spent FROM ai_spend WHERE provider=?", (provider,))
            today = _spent(db, "SELECT SUM(micro_usd) AS spent FROM ai_spend WHERE provider=? AND day=?", (provider, day))
            org = _spent(db, "SELECT SUM(micro_usd) AS spent FROM ai_spend WHERE tenant_id=? AND day=?", (tenant, day)) if tenant else 0.0
    except Exception as exc:  # noqa: BLE001 - never block answers because the ledger is unreadable
        log.warning("AI budget check failed: %s", exc)
        return None
    if total >= budget(provider):
        return f"{provider} credit limit reached (${budget(provider):.2f})"
    if today >= daily(provider):
        return f"{provider} daily limit reached (${daily(provider):.2f})"
    if tenant and org >= org_daily():
        return f"organization daily AI limit reached (${org_daily():.2f})"
    return None


def used_up(tenant):
    """Whether paid models are set up and every one of them is past a limit, for this organization."""
    from . import ai_router
    paid = [p for p in ai_router.configured_providers() if p in PAID]
    return bool(paid) and ai_router.tenant_policy(tenant)["allow_cloud"] and all(blocked(p, tenant) for p in paid)


def seconds_to_reset():
    return int(86400 - time.time() % 86400) + 60


def record(provider, model, input_tokens, output_tokens, tenant=None, repeated_tokens=0):
    """Add one call to the ledger. Returns its cost in USD."""
    if provider not in PAID:
        return 0.0
    usd = cost(provider, model, input_tokens, output_tokens, repeated_tokens)
    tenant = current_tenant(tenant)
    micro = int(round(usd * 1_000_000))
    try:
        day = _day()
        with _lock, _ledger() as db:
            row = db.execute("SELECT micro_usd FROM ai_spend WHERE day=? AND provider=? AND tenant_id=?", (day, provider, tenant)).fetchone()
            if row:
                db.execute("UPDATE ai_spend SET micro_usd=micro_usd+?, requests=requests+1, input_tokens=input_tokens+?, "
                           "output_tokens=output_tokens+? WHERE day=? AND provider=? AND tenant_id=?",
                           (micro, int(input_tokens), int(output_tokens), day, provider, tenant))
            else:
                db.execute("INSERT INTO ai_spend(day,provider,tenant_id,micro_usd,requests,input_tokens,output_tokens) VALUES (?,?,?,?,1,?,?)",
                           (day, provider, tenant, micro, int(input_tokens), int(output_tokens)))
    except Exception as exc:  # noqa: BLE001
        log.warning("AI spend not recorded: %s", exc)
    return usd


def status():
    """Spend and limits per paid provider, for the AI status panel and operators."""
    out = {}
    try:
        day = _day()
        with _ledger() as db:
            for p in PAID:
                total = _spent(db, "SELECT SUM(micro_usd) AS spent FROM ai_spend WHERE provider=?", (p,))
                today = _spent(db, "SELECT SUM(micro_usd) AS spent FROM ai_spend WHERE provider=? AND day=?", (p, day))
                out[p] = {"spent_usd": round(total, 4), "budget_usd": budget(p), "today_usd": round(today, 4), "daily_usd": daily(p)}
    except Exception as exc:  # noqa: BLE001
        log.warning("AI budget status failed: %s", exc)
    return {"providers": out, "org_daily_usd": org_daily()}
