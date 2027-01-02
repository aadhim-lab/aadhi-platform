"""Agents that work on real external websites, and what every agent needs to work on real systems.

Website Monitor and Currency Watch read the public internet live (through the same
public-only egress checks as connectors), so they are useful from the first run.
REQUIREMENTS lists, per agent template, which systems must be connected before the
agent can work on the organization's own data instead of the sandbox.
"""
import hashlib
import html
import re
import time
from datetime import timedelta

from . import connector_http

MAX_URLS = 10
URL = re.compile(r"\b((?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s,;)\"']*)?)", re.I)
CURRENCIES = ["INR", "USD", "EUR", "GBP", "AED", "SGD", "JPY", "AUD", "CAD", "CHF", "CNY", "HKD", "SAR", "MYR", "THB", "NZD", "SEK", "ZAR"]
FX_API = "https://api.frankfurter.dev/v1"
# Currencies outside the ECB reference set that are pegged to the US dollar (units per 1 USD, set by their central banks).
USD_PEGS = {"AED": 3.6725, "SAR": 3.75}  # api.frankfurter.app now redirects here

TEMPLATES = {
    "web_monitor": {
        "name": "Website Monitor Agent",
        "summary": "Checks your websites and web apps on schedule: is each one up, how fast it answers, whether the page still shows what it should, and whether it changed. Raises an alert for anything wrong.",
        "keywords": {"website": 3, "websites": 3, "uptime": 3, "monitor": 2, "monitoring": 2, "down": 2, "outage": 3, "site": 2, "sites": 2,
                     "url": 2, "urls": 2, "availability": 3, "slow": 1, "page": 1, "pages": 1, "web": 1, "online": 1, "changed": 1, "changes": 1},
        "sources": ["The web addresses in your request (checked live over HTTPS)"],
        "steps": [
            ("read", "Visit each address", "Open every page over HTTPS from Aadhi's servers, like a visitor would."),
            ("check", "Check health", "Status code, response time, page title, the text that must appear, and whether the page changed since the last run."),
            ("plan", "Decide", "Anything down, slow, missing its text or changed is raised as an alert; healthy pages are reported."),
            ("approve", "Your approval", "You choose which alerts to raise to the team."),
            ("act", "Alert", "Approved alerts are sent to everyone in the organization as notifications and kept in the audit log."),
            ("report", "Report", "Each run keeps the response times so you can see trends."),
        ],
        "action": "Raise alert", "action_done": "Alert raised",
        "live": True,
    },
    "fx_watch": {
        "name": "Currency Watch Agent",
        "summary": "Reads live reference exchange rates (European Central Bank, via Frankfurter) for the currencies you trade, compares them with the previous business day and flags moves above your threshold.",
        "keywords": {"currency": 3, "currencies": 3, "exchange": 2, "forex": 3, "fx": 3, "rate": 1, "rates": 2, "usd": 2, "eur": 2, "gbp": 2,
                     "aed": 2, "dollar": 2, "euro": 2, "rupee": 2, "conversion": 2, "remittance": 2, "import": 1, "export": 1},
        "sources": ["ECB reference rates via api.frankfurter.app (live, no account needed)"],
        "steps": [
            ("read", "Read rates", "Fetch today's reference rates and the previous business day's."),
            ("check", "Compare", "Work out the move for each currency pair against your threshold."),
            ("plan", "Flag", "Big moves become alerts with the amount at stake for a typical transfer."),
            ("approve", "Your approval", "You choose which alerts to share with the team."),
            ("act", "Alert", "Approved alerts are sent to the organization as notifications."),
            ("report", "Record", "Rates are kept with every run for your records."),
        ],
        "action": "Raise alert", "action_done": "Alert raised",
        "live": True,
    },
}

EXAMPLES = [
    {"title": "Know when a website goes down", "template": "web_monitor",
     "text": "Every hour, check aadhi.online and aadhi.io are up, answer within 3 seconds and still show the word Aadhi, and alert me if anything is wrong."},
    {"title": "Watch exchange rates", "template": "fx_watch",
     "text": "Every weekday at 10 am, check the USD, EUR, GBP and AED rates against INR and alert me when any of them moves more than 0.5% in a day."},
]

SETTINGS_KEYS = {"web_monitor": {"urls", "must_contain", "slow_ms"}, "fx_watch": {"base", "currencies", "threshold_percent"}}


def _urls(text):
    found = []
    for match in URL.finditer(text or ""):
        if match.start() and text[match.start() - 1] in "@.-_":
            continue  # the domain of an email address is not a website to check
        url = match.group(1).rstrip(".")
        if "@" in url or re.fullmatch(r"\d+(\.\d+)+", url):
            continue
        if not url.lower().startswith(("http://", "https://")):
            url = "https://" + url
        url = re.sub(r"^http://", "https://", url, flags=re.I)
        if url not in found:
            found.append(url)
    return found[:MAX_URLS]


def design_settings(template, text):
    if template == "web_monitor":
        must = re.search(r"(?:show|shows|contain|contains|include|includes|say|says)\s+(?:the\s+(?:word|text|phrase)\s+)?[\"“']?([^\"”'.,;]{2,60})", text, re.I)
        slow = re.search(r"within\s+(\d+(?:\.\d+)?)\s*(ms|milliseconds|s|sec|secs|seconds)\b", text, re.I)
        slow_ms = int(float(slow.group(1)) * (1 if slow.group(2).lower().startswith("m") else 1000)) if slow else 3000
        settings = {"urls": _urls(text) or ["https://aadhi.online/"], "must_contain": must.group(1).strip() if must else None,
                    "slow_ms": max(200, min(slow_ms, 60000))}
        return settings, [f"Checks {len(settings['urls'])} address{'es' if len(settings['urls']) != 1 else ''} over HTTPS; it only reads pages and never signs in or submits forms."]
    if template == "fx_watch":
        upper = re.findall(r"\b[A-Z]{3}\b", text.upper())
        named = {"DOLLAR": "USD", "EURO": "EUR", "POUND": "GBP", "DIRHAM": "AED", "YEN": "JPY", "RUPEE": "INR"}
        picks = [c for c in upper if c in CURRENCIES] + [code for word, code in named.items() if word in text.upper()]
        base = "INR"
        against = re.search(r"\b(?:against|vs|versus|in|to)\s+([A-Z]{3})\b", text.upper())
        if against and against.group(1) in CURRENCIES:
            base = against.group(1)
        currencies = [c for c in dict.fromkeys(picks) if c != base][:8] or ["USD", "EUR", "GBP", "AED"]
        move = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
        threshold = float(move.group(1)) if move else 0.5
        return {"base": base, "currencies": currencies, "threshold_percent": max(0.05, min(threshold, 20.0))}, \
            ["Reads reference rates only; it never books a trade or moves money."]
    return {}, []


def validate_setting(key, value):
    if key == "urls":
        if not isinstance(value, list) or not 1 <= len(value) <= MAX_URLS or not all(isinstance(v, str) and len(v) <= 500 for v in value):
            raise ValueError(f"Give 1 to {MAX_URLS} web addresses")
        urls = _urls(" ".join(value))
        if len(urls) != len(value):
            raise ValueError("Every address must be a public web address such as https://example.com/page")
        return urls
    if key == "must_contain":
        if value is not None and (not isinstance(value, str) or len(value) > 80):
            raise ValueError("The text to look for must be at most 80 characters")
        return (value or "").strip() or None
    if key == "slow_ms":
        if isinstance(value, bool) or type(value) is not int or not 200 <= value <= 60000:
            raise ValueError("Slow threshold must be 200 to 60,000 milliseconds")
        return value
    if key == "base":
        if value not in CURRENCIES:
            raise ValueError("Unknown currency")
        return value
    if key == "currencies":
        if not isinstance(value, list) or not 1 <= len(value) <= 12 or any(v not in CURRENCIES for v in value):
            raise ValueError("Choose 1 to 12 supported currencies")
        return list(dict.fromkeys(value))
    if key == "threshold_percent":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.05 <= value <= 20:
            raise ValueError("Threshold must be between 0.05% and 20%")
        return float(value)
    raise ValueError(f"Unknown setting: {key}")


# ---------------------------------------------------------------- website monitor

def _fetch(url, request=None):
    request = request or connector_http.request
    started = time.monotonic()
    status, headers, body = request("GET", url, headers={"User-Agent": "AadhiMonitor/1.0 (+https://aadhi.io)", "Accept": "text/html,*/*"}, timeout=15)
    return status, headers, body, int((time.monotonic() - started) * 1000)


def _visible_text(raw):
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def web_monitor_run(settings, as_of, previous=None, request=None):
    """previous: {url: fingerprint} from the last run, to spot changed pages."""
    previous = previous or {}
    slow_ms = settings.get("slow_ms") or 3000
    must = settings.get("must_contain")
    items, fingerprints = [], {}
    for n, url in enumerate(settings.get("urls") or [], 1):
        problems, checks = [], []
        title, ms, status = "", None, None
        try:
            status, headers, body, ms = _fetch(url, request)
            raw = body[:2_000_000].decode("utf-8", "replace")
            match = re.search(r"(?is)<title[^>]*>(.*?)</title>", raw)
            title = re.sub(r"\s+", " ", html.unescape(match.group(1))).strip()[:120] if match else ""
            if 300 <= status < 400:
                checks.append(f"Redirects to {headers.get('location', 'another address')[:120]}")
            elif status >= 400:
                problems.append(f"Answered with HTTP {status}")
            else:
                checks.append(f"HTTP {status}")
            if ms > slow_ms:
                problems.append(f"Slow: {ms / 1000:.1f}s (limit {slow_ms / 1000:.1f}s)")
            else:
                checks.append(f"{ms} ms")
            text = _visible_text(raw)
            if must and status < 300:
                if must.lower() in text.lower():
                    checks.append(f"Shows “{must}”")
                else:
                    problems.append(f"Does not show “{must}”")
            fingerprint = hashlib.sha256(text.encode()).hexdigest()[:16]
            fingerprints[url] = fingerprint
            if url in previous and previous[url] != fingerprint and status < 300:
                problems.append("Page content changed since the last run")
            elif url in previous:
                checks.append("Unchanged")
        except Exception as error:  # noqa: BLE001 - every failure is a finding for the monitor
            reason = str(error) or error.__class__.__name__
            if "private" in reason.lower() or "public" in reason.lower() or "https" in reason.lower():
                reason = "Not a public HTTPS address"
            problems.append("Unreachable: " + reason[:160])
        items.append({
            "id": f"URL-{n}", "title": url, "subtitle": title or "—", "category": "Website", "source": "Live check",
            "amount": None, "currency": None, "due_date": as_of.isoformat(),
            "due_label": f"{ms} ms" if ms is not None else "No answer",
            "recommendation": "act" if problems else "info", "reasons": problems, "checks": checks,
            "priority": "high" if any(p.startswith(("Unreachable", "Answered")) for p in problems) else "normal",
            "response_ms": ms, "http_status": status, "url": url,
        })
    bad = [i for i in items if i["recommendation"] == "act"]
    summary = (f"Checked {len(items)} address{'es' if len(items) != 1 else ''}: "
               + (f"{len(bad)} need{'s' if len(bad) == 1 else ''} attention." if bad else "all healthy."))
    times = [i["response_ms"] for i in items if i["response_ms"] is not None]
    totals = {"healthy": len(items) - len(bad), "problems": len(bad), "fingerprints": fingerprints}
    if times:
        totals["average_ms"] = round(sum(times) / len(times))
    return summary, items, totals


# ---------------------------------------------------------------- currency watch

def _rates(path, request=None):
    import json
    request = request or connector_http.request
    url = FX_API + path
    for _ in range(3):  # follow a moved service (301/302/307/308) instead of failing
        status, headers, body = request("GET", url, headers={"Accept": "application/json", "User-Agent": "AadhiCurrencyWatch/1.0"}, timeout=15)
        if status in (301, 302, 303, 307, 308) and headers.get("location", "").startswith("https://"):
            url = headers["location"]
            continue
        break
    if status != 200:
        raise RuntimeError(f"rate service answered HTTP {status}")
    return json.loads(body.decode())


def fx_watch_run(settings, as_of, request=None):
    base = settings.get("base") or "INR"
    currencies = [c for c in settings.get("currencies") or ["USD", "EUR"] if c != base]
    threshold = settings.get("threshold_percent") or 0.5
    wanted = currencies + [base]
    symbols = ",".join(dict.fromkeys([c for c in wanted if c not in USD_PEGS] + (["USD"] if any(c in USD_PEGS for c in wanted) else [])))
    try:
        start = (as_of - timedelta(days=7)).isoformat()
        series = _rates(f"/{start}..?base=EUR&symbols={symbols}", request)
    except Exception as error:  # noqa: BLE001
        return (f"Could not read live rates ({str(error)[:120]}). The agent will try again on its next run.", [],
                {"error": str(error)[:200]})
    days = sorted(series.get("rates", {}))
    if len(days) < 2:
        return "The rate service returned too little history to compare. The agent will try again on its next run.", [], {}
    today, before = {**series["rates"][days[-1]], "EUR": 1.0}, {**series["rates"][days[-2]], "EUR": 1.0}
    for day in (today, before):
        if "USD" in day:
            day.update({code: day["USD"] * peg for code, peg in USD_PEGS.items()})
    items = []
    for currency in currencies:
        if currency not in today or base not in today or currency not in before or base not in before:
            continue
        # Cross rate through EUR: 1 unit of currency = x base.
        now = today[base] / today[currency]
        prev = before[base] / before[currency]
        change = (now - prev) / prev * 100
        big = abs(change) >= threshold
        items.append({
            "id": f"FX-{currency}{base}", "title": f"1 {currency} = {now:,.4f} {base}", "subtitle": f"Was {prev:,.4f} on {days[-2]}",
            "category": "Exchange rate", "source": "ECB reference rate", "amount": None, "currency": base,
            "due_date": days[-1], "due_label": f"{'+' if change >= 0 else ''}{change:.2f}% since {days[-2]}",
            "recommendation": "act" if big else "info",
            "reasons": [f"Moved {abs(change):.2f}% (your threshold is {threshold}%)"] if big else [],
            "checks": [] if big else [f"Within ±{threshold}%"], "priority": "high" if abs(change) >= 2 * threshold else "normal",
            "rate": round(now, 6), "previous_rate": round(prev, 6), "change_percent": round(change, 3),
        })
    for item in items:
        code = item["id"][3:6]
        if code in USD_PEGS or base in USD_PEGS:
            item["source"] = f"ECB reference rate; {', '.join(c for c in (code, base) if c in USD_PEGS)} from its official US dollar peg"
    moved = [i for i in items if i["recommendation"] == "act"]
    missing = [c for c in currencies if not any(i["id"][3:6] == c for i in items)]
    summary = (f"Rates for {len(items)} currencies against {base} on {days[-1]}. "
               + (f"{len(moved)} moved more than {threshold}% since {days[-2]}." if moved else f"No move above {threshold}%.")
               + (f" No reference rate is published for {', '.join(missing)}." if missing else ""))
    return summary, items, {"as_of": days[-1], "previous": days[-2], "moved": len(moved), "sources": [
        {"name": "European Central Bank reference rates, through Frankfurter", "url": "https://frankfurter.dev/",
         "data_url": f"{FX_API}/{start}..?base=EUR&symbols={symbols}", "read_at": int(time.time())}]}


# ---------------------------------------------------------------- connections each agent needs

PAYMENTS = ["rest_razorpayx"]
ACCOUNTING = ["sample_erp", "rest_sap_odata", "rest_dynamics365", "rest_oracle_fusion", "rest_odata", "webapp_forms", "rest_custom"]
EMAIL = ["smtp_email", "rest_resend", "rest_brevo", "rest_sendgrid", "rest_microsoft_graph"]
CRM = ["rest_salesforce", "rest_hubspot", "rest_dynamics365", "webapp_forms", "rest_custom"]
CHAT = ["rest_slack", "rest_whatsapp"]
SHEETS = ["rest_google_sheets"]
HELPDESK = ["rest_servicenow", "rest_jira", "rest_custom", "mcp_custom"]

REQUIREMENTS = {
    "bill_pay": [
        {"key": "bills", "label": "Where your bills and vendor invoices are", "why": "The agent reads open bills, due dates and invoice matches from it.", "templates": ACCOUNTING + SHEETS, "required": True},
        {"key": "payments", "label": "Business bank account for payouts (RazorpayX)", "why": "Approved bills are paid from here. Nothing is paid without your approval.", "templates": PAYMENTS, "required": True},
        {"key": "email", "label": "Email to send remittance advice", "why": "Payees get a receipt after each payment.", "templates": EMAIL, "required": False},
    ],
    "collections": [
        {"key": "ledger", "label": "Accounts receivable (ERP or accounting)", "why": "Open customer invoices and contacts.", "templates": ACCOUNTING + SHEETS, "required": True},
        {"key": "email", "label": "Email to send reminders", "why": "Approved reminders are emailed from your address.", "templates": EMAIL, "required": True},
        {"key": "chat", "label": "WhatsApp Business (optional)", "why": "Reminders on WhatsApp for customers who prefer it.", "templates": ["rest_whatsapp"], "required": False},
    ],
    "procurement": [
        {"key": "erp", "label": "ERP with items, stock and purchase orders", "why": "Stock levels and reorder points.", "templates": ACCOUNTING, "required": True},
        {"key": "email", "label": "Email to send requisitions to buyers", "why": "Approved requisitions are sent for purchase.", "templates": EMAIL, "required": False},
    ],
    "expense_audit": [
        {"key": "spend", "label": "Card transactions or expense export", "why": "The agent audits each transaction.", "templates": ACCOUNTING + SHEETS, "required": True},
    ],
    "gst_compliance": [
        {"key": "register", "label": "Purchase register (ERP or accounting)", "why": "Reconciled against GSTR-2B.", "templates": ACCOUNTING + SHEETS, "required": True},
        {"key": "email", "label": "Email for supplier follow-ups", "why": "Approved follow-ups go to suppliers.", "templates": EMAIL, "required": False},
    ],
    "cashflow": [
        {"key": "ledger", "label": "Receivables and payables (ERP or accounting)", "why": "Expected money in and out.", "templates": ACCOUNTING + SHEETS, "required": True},
        {"key": "bank", "label": "Bank balance (RazorpayX)", "why": "Starting balance for the forecast.", "templates": PAYMENTS, "required": False},
    ],
    "sales_followup": [
        {"key": "crm", "label": "CRM with deals and contacts", "why": "Finds deals that went quiet.", "templates": CRM + SHEETS, "required": True},
        {"key": "email", "label": "Email to send follow-ups", "why": "Approved follow-ups are emailed from your address.", "templates": EMAIL, "required": True},
    ],
    "support_triage": [
        {"key": "tickets", "label": "Helpdesk or support inbox", "why": "New tickets to triage.", "templates": HELPDESK + EMAIL, "required": True},
        {"key": "chat", "label": "Slack or WhatsApp for urgent alerts", "why": "Tickets about to breach their SLA are escalated.", "templates": CHAT, "required": False},
    ],
    "payroll_audit": [
        {"key": "payroll", "label": "Payroll register (HR or accounting)", "why": "Salaries, bank accounts and joiners/leavers.", "templates": ACCOUNTING + SHEETS, "required": True},
    ],
    "web_monitor": [
        {"key": "chat", "label": "Slack or WhatsApp for alerts (optional)", "why": "Alerts also go to a channel your team watches.", "templates": CHAT, "required": False},
    ],
    "fx_watch": [
        {"key": "chat", "label": "Slack or WhatsApp for alerts (optional)", "why": "Alerts also go to a channel your team watches.", "templates": CHAT, "required": False},
    ],
}


def connections(db, tenant, template):
    """Each need of the agent with the organization's matching active connections."""
    active = [dict(r) for r in db.execute("SELECT id,name,template FROM connectors WHERE tenant_id=? AND status='active'", (tenant,))]
    needs = []
    for need in REQUIREMENTS.get(template, []):
        matches = [{"id": c["id"], "name": c["name"], "template": c["template"]} for c in active if c["template"] in need["templates"]]
        needs.append({**{k: need[k] for k in ("key", "label", "why", "required")}, "connect": need["templates"][0],
                      "connected": matches, "ready": bool(matches)})
    return needs


def ready_for_live(needs):
    return all(n["ready"] for n in needs if n["required"])
