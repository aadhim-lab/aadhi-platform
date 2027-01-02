"""Agent Builder: create an agent from a plain-language request, deploy it and govern it.

A customer describes what they need ("pay all our bills before they are due, nothing
over 2 lakh without me"). The builder turns that into an agent blueprint: the purpose,
the data sources it reads, the steps it runs, the guardrails and the channels it is
reachable from (workspace, desktop app, mobile, REST API, MCP clients, schedule).

Safety model:
- Every run reads and proposes. Nothing with an effect happens until an owner or admin
  approves the specific items in the workspace. MCP and API callers can start runs and
  read results but cannot approve them.
- Approved actions execute in the Aadhi sandbox: payments, reminders, requisitions and
  cancellations are recorded with a sandbox confirmation. No real money moves and no
  message leaves the platform.
- The organization-wide stop in the Control Tower blocks every agent; each agent can
  also be paused on its own. Every change and decision is written to the agent audit log.
"""
import calendar
import json
import logging
import re
import time
import uuid
from datetime import date, datetime, timedelta, timezone

from . import notifications
from .identity import require_membership
from .storage import connection

MAX_AGENTS = 100
MAX_PURPOSE = 2000
MODE = "sandbox"
IST = timezone(timedelta(hours=5, minutes=30))
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def initialize():
    with connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS custom_agents (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            name TEXT NOT NULL,
            purpose TEXT NOT NULL,
            template TEXT NOT NULL,
            blueprint TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('active','paused','retired')),
            version INTEGER NOT NULL DEFAULT 1,
            next_run_at BIGINT,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at BIGINT NOT NULL,
            updated_at BIGINT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS custom_agents_tenant ON custom_agents(tenant_id, status);
        CREATE TABLE IF NOT EXISTS custom_agent_runs (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            agent_id TEXT NOT NULL REFERENCES custom_agents(id),
            status TEXT NOT NULL,
            trigger TEXT NOT NULL,
            summary TEXT NOT NULL,
            proposals TEXT NOT NULL,
            started_by TEXT,
            decided_by TEXT,
            created_at BIGINT NOT NULL,
            decided_at BIGINT
        );
        CREATE INDEX IF NOT EXISTS custom_agent_runs_agent ON custom_agent_runs(tenant_id, agent_id, created_at);
        CREATE TABLE IF NOT EXISTS custom_agent_actions (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            agent_id TEXT NOT NULL,
            run_id TEXT NOT NULL,
            item_id TEXT NOT NULL,
            action TEXT NOT NULL,
            target TEXT NOT NULL,
            amount DOUBLE PRECISION,
            currency TEXT,
            status TEXT NOT NULL,
            confirmation TEXT NOT NULL,
            approved_by TEXT NOT NULL,
            created_at BIGINT NOT NULL,
            UNIQUE (run_id, item_id)
        );
        CREATE TABLE IF NOT EXISTS custom_agent_events (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            agent_id TEXT,
            run_id TEXT,
            actor TEXT,
            channel TEXT NOT NULL,
            action TEXT NOT NULL,
            detail TEXT,
            created_at BIGINT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS custom_agent_events_tenant ON custom_agent_events(tenant_id, created_at)
        """)


def _now():
    return int(time.time())


def _event(db, tenant, actor, channel, action, *, agent=None, run=None, detail=None):
    db.execute("""INSERT INTO custom_agent_events(id,tenant_id,agent_id,run_id,actor,channel,action,detail,created_at)
                  VALUES (?,?,?,?,?,?,?,?,?)""",
               (str(uuid.uuid4()), tenant, agent, run, actor, channel, action, (detail or "")[:500] or None, _now()))


def _admin(db, uid, tenant):
    if require_membership(db, uid, tenant) not in ("owner", "admin"):
        raise PermissionError("Only owners and admins can do this")


# ---------------------------------------------------------------- templates

TEMPLATES = {
    "bill_pay": {
        "name": "Bill Payment Agent",
        "summary": "Collects every bill that is due across the organization, checks each one, and prepares a payment batch for approval.",
        "keywords": {"bill": 3, "bills": 3, "pay": 2, "payment": 1, "payments": 1, "utility": 2, "utilities": 2,
                     "electricity": 2, "rent": 2, "payable": 2, "payables": 2, "due": 1, "vendor": 1, "invoice": 1, "invoices": 1},
        "sources": ["Utility billers (power, water, telecom)", "Lease and rent schedule", "Software subscriptions",
                    "ERP vendor invoices (three-way matched)"],
        "steps": [
            ("read", "Collect bills", "Gather every open bill from the connected sources."),
            ("check", "Validate", "Check for duplicates, amount spikes against the last cycle, payee bank changes and failed invoice matches."),
            ("plan", "Prioritise", "Order by due date and late-fee exposure, apply your limits and build the payment batch."),
            ("approve", "Your approval", "You approve the batch, or individual bills, in the workspace."),
            ("act", "Pay (sandbox)", "Approved bills are paid from the sandbox operating account and a confirmation is recorded."),
            ("report", "Reconcile", "Receipts and an audit trail are kept for every payment."),
        ],
        "action": "Pay", "action_done": "Paid (sandbox)",
    },
    "collections": {
        "name": "Collections Agent",
        "summary": "Finds overdue customer invoices, drafts the right reminder for each one and queues them for approval.",
        "keywords": {"collect": 3, "collection": 3, "collections": 3, "overdue": 3, "receivable": 3, "receivables": 3,
                     "remind": 2, "reminder": 2, "reminders": 2, "dunning": 3, "customer": 1, "customers": 1, "outstanding": 2, "chase": 2},
        "sources": ["Accounts receivable ledger", "Customer contacts (CRM)"],
        "steps": [
            ("read", "Read receivables", "Load open customer invoices and contacts."),
            ("check", "Age and segment", "Group by days overdue and check for disputes or promised dates."),
            ("plan", "Draft reminders", "Write a reminder whose tone matches the age of the debt; escalate very old ones to finance."),
            ("approve", "Your approval", "You approve which reminders go out."),
            ("act", "Send (sandbox outbox)", "Approved reminders are placed in the sandbox outbox. Nothing is emailed."),
            ("report", "Track", "Promised dates and replies are tracked for the next run."),
        ],
        "action": "Send reminder", "action_done": "Queued in sandbox outbox",
    },
    "procurement": {
        "name": "Reorder Agent",
        "summary": "Watches stock against reorder points and raises purchase requisitions for approval.",
        "keywords": {"reorder": 3, "stock": 2, "inventory": 2, "purchase": 2, "requisition": 3, "requisitions": 3,
                     "procurement": 3, "procure": 3, "replenish": 3, "supplier": 1, "suppliers": 1, "materials": 1},
        "sources": ["ERP items and stock levels", "Open purchase orders", "Vendor lead times"],
        "steps": [
            ("read", "Read stock", "Load stock on hand, incoming orders and reorder points from the ERP."),
            ("check", "Find shortfalls", "Work out what will run short before new stock can arrive."),
            ("plan", "Size the orders", "Pick the preferred vendor and quantity for each item."),
            ("approve", "Your approval", "You approve the requisitions."),
            ("act", "Raise requisitions (sandbox)", "Approved requisitions are recorded. No purchase order is sent to a vendor."),
            ("report", "Follow up", "Delivery dates are checked on the next run."),
        ],
        "action": "Raise requisition", "action_done": "Requisition raised (sandbox)",
    },
    "expense_audit": {
        "name": "Spend Audit Agent",
        "summary": "Reviews card spend and software subscriptions for duplicates, unused seats and out-of-policy expenses.",
        "keywords": {"expense": 3, "expenses": 3, "subscription": 3, "subscriptions": 3, "card": 2, "cards": 2,
                     "duplicate": 2, "unused": 3, "licence": 2, "license": 2, "licenses": 2, "seats": 2, "policy": 2, "audit": 2, "spend": 2},
        "sources": ["Corporate card transactions", "Software subscriptions and seat usage", "Expense policy"],
        "steps": [
            ("read", "Read spend", "Load card transactions and subscription seat usage."),
            ("check", "Audit", "Flag duplicate charges, unused seats and expenses over policy."),
            ("plan", "Propose recoveries", "Propose refunds, seat reductions and cancellations with the saving for each."),
            ("approve", "Your approval", "You approve which actions to take."),
            ("act", "Request (sandbox)", "Approved requests are logged with a sandbox reference. No vendor is contacted."),
            ("report", "Savings", "Savings are tracked month over month."),
        ],
        "action": "Request recovery", "action_done": "Requested (sandbox)",
    },
    "custom": {
        "name": "Custom Agent",
        "summary": "An agent built around your description. It does each job on every run and shows you the result of each one.",
        "keywords": {},
        "sources": ["Connected systems you choose in Integrations"],
        "steps": [
            ("read", "Read", "Open your application and read the lists each job needs."),
            ("plan", "Work", "Do each job: find what is overdue or open, and prepare new records or reminders."),
            ("approve", "Your approval", "New records and emails wait for your yes, unless you always allow that kind of record."),
            ("report", "Report", "Show the result of every job, and email it when you ask for that."),
        ],
        "action": "Accept", "action_done": "Accepted",
    },
}

from . import agent_templates_more as _more
from . import agent_live as _live

from . import email_delivery as _mail

_log = logging.getLogger("aadhi.agent_builder")

EMAIL_TEMPLATE = {
    "name": "Email Agent",
    "summary": "Writes the email you asked for and sends it to the addresses you named: live data where the request names a source "
               "(weather), otherwise content written by Aadhi AI (offers, updates, summaries). Runs on its schedule and whenever you press Run now.",
    "keywords": {},
    "sources": ["Live data for the request (weather from Open-Meteo)", "Aadhi AI for offers, updates and summaries",
                "Your connected mailbox, or Aadhi mail when none is connected"],
    "steps": [
        ("read", "Gather", "Fetch the live data the request needs, or have Aadhi AI write the content."),
        ("plan", "Write", "Compose the email: subject, message and a table of items."),
        ("act", "Send", "Send it to the addresses you named, through your mailbox or Aadhi mail."),
        ("report", "Report", "Each run shows who it went to, when, and whether delivery succeeded."),
    ],
    "action": "Send email", "action_done": "Sent",
    "live": True,
}
TEMPLATES = {**{k: v for k, v in TEMPLATES.items() if k != "custom"}, **_more.TEMPLATES, **_live.TEMPLATES,
             "email_report": EMAIL_TEMPLATE, "custom": TEMPLATES["custom"]}

BILL_CATEGORIES = {
    "power": ["electricity", "power", "energy"],
    "water": ["water"],
    "telecom": ["internet", "broadband", "phone", "mobile", "telecom", "fibre", "fiber"],
    "rent": ["rent", "lease", "office space"],
    "software": ["software", "saas", "subscription", "subscriptions", "cloud"],
    "vendor": ["vendor", "supplier", "invoice", "invoices", "payable", "payables"],
}
CATEGORY_LABELS = {"power": "Electricity", "water": "Water", "telecom": "Telecom", "rent": "Rent",
                   "software": "Software", "vendor": "Vendor invoices"}


def _words(text):
    return re.findall(r"[a-z]+", text.lower())


_MONEY_OWED = re.compile(r"\b(?:customers?|clients?|debtors?|buyers?|invoices?|payments?|receivables?|bills?|dues|amounts?|money|collect\w*|dunning|chase|outstanding)\b", re.I)


def _in_own_app(text, template):
    """The request is about records in an application of theirs, not one of the ready-made finance agents."""
    from . import app_agent
    if template in app_agent.TEMPLATES or template == "web_monitor":
        return False
    if app_agent.APPLICATION.search(text):
        return True  # "Application: Library. Each run: ..." names the application and the jobs
    return template == "collections" and not _MONEY_OWED.search(text)  # overdue books are not overdue invoices


def classify(text):
    if _mail.wants_any(text):  # "send ... to someone@example.com" / "email me ..." is an email agent, whatever the topic
        return "email_report"
    words = _words(text)
    scores = {key: sum(t["keywords"].get(w, 0) for w in words) for key, t in TEMPLATES.items() if t["keywords"]}
    if _live._urls(text):  # web addresses in the request point at the website monitor
        scores["web_monitor"] += 3
    best = max(scores, key=lambda k: scores[k])
    from . import live_sources
    if live_sources.kind(text) in ("weather", "news") and scores[best] < 6:
        return "custom"  # "collect the top news" is a live-data agent, not a collections agent
    return best if scores[best] >= 3 and not _in_own_app(text, best) else "custom"


_MONEY = re.compile(r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|lakh|lakhs|lac|lacs|cr|crore|crores)?\b", re.I)
_LIMIT_WORDS = ("over", "above", "more than", "exceeding", "beyond", "under", "below", "up to", "upto", "limit", "max", "maximum", "less than", "cap")


def _amount(match):
    value = float(match.group(1).replace(",", ""))
    unit = (match.group(2) or "").lower()
    factor = {"k": 1e3, "thousand": 1e3, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
              "cr": 1e7, "crore": 1e7, "crores": 1e7}.get(unit, 1)
    return value * factor


def parse_limit(text, skip=None):
    """The per-item amount limit, when the request names one ("nothing over 2 lakh")."""
    lowered = text.lower()
    for match in _MONEY.finditer(lowered):
        raw = match.group(0)
        before = lowered[max(0, match.start() - 24):match.start()]
        has_currency = bool(re.search(r"₹|rs|inr", raw)) or match.group(2)
        if not has_currency or not any(w in before for w in _LIMIT_WORDS):
            continue
        value = _amount(match)
        if 100 <= value <= 1e10 and value != skip:
            return round(value, 2)
    return None


_AUTO = re.compile(r"auto(?:matically|-?pilot)?[- ]?(?:approve|pay|send|release|handle|action)?\b[^.;]*?\b(?:under|below|up to|upto|less than|within)\s+", re.I)


def parse_autopilot(text):
    """An autopilot limit from phrases like "automatically approve anything under ₹25,000"."""
    m = _AUTO.search(text or "")
    if not m:
        return None
    money = _MONEY.match(text, m.end())
    return _amount(money) if money and money.group(1) else None


def parse_window(text):
    match = re.search(r"(?:within|next|in|before)\s+(\d{1,2})\s+days", text.lower())
    if match and 1 <= int(match.group(1)) <= 60:
        return int(match.group(1))
    if re.search(r"\bthis week\b|\bnext week\b", text.lower()):
        return 7
    if re.search(r"\bthis month\b", text.lower()):
        return 30
    return None


def parse_schedule(text):
    lowered = text.lower()
    hour = 9
    at = re.search(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", lowered)
    if at:
        hour = int(at.group(1)) % 12 + (12 if at.group(3) == "pm" else 0)
    every = re.search(r"\b(?:every|each)\s+(\d{1,3})\s*(?:minutes|mins|min)\b", lowered)
    if every and 5 <= int(every.group(1)) <= 720:
        return {"kind": "interval", "minutes": int(every.group(1))}
    hours = re.search(r"\b(?:every|each)\s+(\d{1,2})\s*hours?\b", lowered)
    if hours and 1 <= int(hours.group(1)) <= 12:
        return {"kind": "interval", "minutes": int(hours.group(1)) * 60}
    if re.search(r"\b(?:every|each)\s+hour\b|\bhourly\b", lowered):
        return {"kind": "interval", "minutes": 60}
    for i, day in enumerate(WEEKDAYS):
        if re.search(rf"\b(?:every|each|on)\s+{day}s?\b", lowered) or re.search(rf"\b{day}s\b", lowered):
            return {"kind": "weekly", "weekday": i, "hour": hour}
    if re.search(r"\b(?:every|each|on)\s+(?:weekday|working day|business day)s?\b|\bweekdays\b", lowered):
        return {"kind": "weekdays", "hour": hour}
    if re.search(r"\b(?:every|each)\s+day\b|\bdaily\b|\bevery morning\b", lowered):
        return {"kind": "daily", "hour": hour}
    if re.search(r"\b(?:every|each)\s+week\b|\bweekly\b", lowered):
        return {"kind": "weekly", "weekday": 0, "hour": hour}
    monthly = re.search(r"\b(?:on the\s+)?(\d{1,2})(?:st|nd|rd|th)\s+of\s+(?:every|each)\s+month\b", lowered) or \
        re.search(r"\b(?:every|each)\s+month\s+on\s+the\s+(\d{1,2})(?:st|nd|rd|th)?\b", lowered)
    if monthly and 1 <= int(monthly.group(1)) <= 28:
        return {"kind": "monthly", "day": int(monthly.group(1)), "hour": hour}
    if re.search(r"\b(?:every|each)\s+month\b|\bmonthly\b", lowered):
        return {"kind": "monthly", "day": 1, "hour": hour}
    return None


def parse_categories(text):
    lowered = text.lower()
    if re.search(r"\ball\b|\bevery\b|\bentire\b|\bacross\b|\beverything\b", lowered):
        return sorted(BILL_CATEGORIES)
    picked = sorted(k for k, words in BILL_CATEGORIES.items() if any(re.search(rf"\b{w}\b", lowered) for w in words))
    return picked or sorted(BILL_CATEGORIES)


def describe_schedule(schedule):
    if not schedule:
        return "On demand"
    if schedule["kind"] == "interval":
        minutes = schedule["minutes"]
        return "Every hour" if minutes == 60 else f"Every {minutes // 60} hours" if minutes % 60 == 0 else f"Every {minutes} minutes"
    hour = schedule.get("hour", 9)
    clock = f"{hour % 12 or 12}:00 {'AM' if hour < 12 else 'PM'} IST"
    if schedule["kind"] == "daily":
        return f"Every day at {clock}"
    if schedule["kind"] == "weekdays":
        return f"Every weekday at {clock}"
    if schedule["kind"] == "weekly":
        return f"Every {WEEKDAYS[schedule['weekday']].title()} at {clock}"
    day = schedule["day"]
    suffix = "th" if 10 <= day % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return f"Monthly on the {day}{suffix} at {clock}"


def next_run(schedule, after=None):
    """Next run time (epoch seconds) for a schedule, evaluated in IST."""
    if not schedule:
        return None
    now = datetime.fromtimestamp(after if after is not None else time.time(), IST)
    if schedule["kind"] == "interval":
        step = schedule["minutes"] * 60
        return int((now.timestamp() // step + 1) * step)
    hour = schedule.get("hour", 9)
    candidate = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if schedule["kind"] in ("daily", "weekdays"):
        if candidate <= now:
            candidate += timedelta(days=1)
        while schedule["kind"] == "weekdays" and candidate.weekday() >= 5:
            candidate += timedelta(days=1)
    elif schedule["kind"] == "weekly":
        candidate += timedelta(days=(schedule["weekday"] - candidate.weekday()) % 7)
        if candidate <= now:
            candidate += timedelta(days=7)
    else:
        candidate = candidate.replace(day=schedule["day"])
        if candidate <= now:
            month = candidate.month % 12 + 1
            year = candidate.year + (candidate.month == 12)
            candidate = candidate.replace(year=year, month=month, day=min(schedule["day"], calendar.monthrange(year, month)[1]))
    return int(candidate.timestamp())


def _inr(value):
    if value < 0:
        return "-" + _inr(-value)
    whole = f"{int(round(value)):d}"
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        whole = head + "," + tail
    return "₹" + whole


# Words that say nothing about what the agent should actually do ("I have an existing application,
# I want to handle operations on a daily basis"). A custom request made only of these gets questions first.
GENERIC = set("""i we me my our us you your it its this that these those a an the and or but to of on in at for with by from as is are
am be have has had want wants need needs would like please can could should will help handle handles handling manage managing
managed run runs running do does doing make work works working things thing stuff tasks task activity activities operation
operations ops operational daily basis day days every each regular regularly routine automatically automate automation agent
agents ai existing current application applications app apps system systems software tool tools platform business company
process processes something everything all any some them they so also just now on-going ongoing support supports""".split())
OWN_APP = re.compile(r"\b(existing|our|my|own|current|in-house|internal)\s+(?:\w+\s+)?(application|app|system|software|tool|platform|portal|website)\b", re.I)


def clarify(text, template, schedule):
    """Questions to answer before a vague custom agent is deployed, so it does real work instead of
    replying with questions of its own on every run."""
    if template != "custom":
        return []
    words = [w for w in re.findall(r"[a-z][a-z'-]+", text.lower()) if w not in GENERIC and len(w) > 2]
    if len(words) >= 2:
        return []
    questions = []
    if OWN_APP.search(text) or not words:
        questions.append({"key": "app", "label": "Which application is it?",
                          "hint": "Its name, for example DeskFlow or our order portal. Connect it under Connect your systems "
                                  "(web app sign-in, API or MCP) so the agent can read it."})
    questions.append({"key": "task", "label": "What should the agent do each time it runs?",
                      "hint": "For example: check open tickets and flag the ones past their SLA, list failed orders, "
                              "or summarise yesterday's sign-ups."})
    questions.append({"key": "outcome", "label": "What should it flag, change or send you?",
                      "hint": "For example: flag anything older than 2 days and email me a summary. Changes always wait for your approval."})
    if schedule is None:
        questions.append({"key": "schedule", "label": "When should it run?", "hint": "For example: every day at 9 am, or every Monday."})
    return questions


def design(text, sample=None):
    """Turn a plain-language request into an agent blueprint. Deterministic, so it works without a model.
    With a sample (agent_samples), the example decides which agent it is and what it reads."""
    text = (text or "").strip()
    if not 10 <= len(text) <= MAX_PURPOSE:
        raise ValueError(f"Describe the agent in 10 to {MAX_PURPOSE} characters")
    if sample is not None:
        from . import agent_samples
        sample = agent_samples.validate(sample)
        if agent_samples.BY_ID[sample["id"]].get("live"):
            sample = None  # these agents read the internet from the request itself
    template = agent_samples.BY_ID[sample["id"]]["template"] if sample else classify(text)
    spec = TEMPLATES[template]
    autopilot = parse_autopilot(text) if template != "custom" else None
    limit = parse_limit(text, skip=autopilot)  # the autopilot amount is not a hold limit
    window = parse_window(text)
    schedule = parse_schedule(text)
    guardrails = [
        "Runs in the Aadhi sandbox: no real money moves and no message leaves the platform.",
        "Nothing happens until an owner or admin approves the specific items.",
        "Stops immediately when the organization-wide stop is on in the Control Tower.",
        "Every run, approval and action is written to the audit log.",
    ]
    settings = {}
    if template == "bill_pay":
        settings = {"categories": parse_categories(text), "due_within_days": window or 10, "per_item_limit": limit}
        guardrails.insert(1, "Duplicates, amount spikes over 25%, payee bank-detail changes and unmatched invoices are held, never paid.")
        if limit:
            guardrails.insert(2, f"Bills over {_inr(limit)} are held for a separate decision.")
    elif template == "collections":
        settings = {"min_days_overdue": window or 1, "escalate_after_days": 60}
    elif template == "procurement":
        settings = {"per_item_limit": limit}
        if limit:
            guardrails.insert(1, f"Requisitions over {_inr(limit)} are held for a separate decision.")
    elif template == "expense_audit":
        settings = {"unused_after_days": window or 45, "per_item_limit": limit}
    elif template in _more.TEMPLATES:
        settings, extra = _more.design_settings(template, limit, window)
        guardrails[1:1] = extra
    elif template == "email_report":
        settings = email_settings(text)
        content = {"weather": f"live weather for {settings.get('city')} from Open-Meteo", "offers": "e-commerce offers written by Aadhi AI",
                   "fx": "live ECB reference exchange rates", "website": "a live check of the web addresses you named",
                   "news": "the latest headlines from Google News",
                   "general": "records from your connected systems when the request names them, otherwise content written by Aadhi AI "
                              "(it never invents live figures)"}[settings["content"]]
        who = ", ".join(settings["recipients"] + (["you"] if _mail.wants_self(text) else []))
        guardrails = [f"Sends only to the addresses you named: {who}.",
                      f"Content: {content}. You can set your own subject and message instead.",
                      "Leaves through your connected mailbox, or Aadhi mail when none is connected. Each run shows whether delivery succeeded.",
                      "Stops immediately when the organization-wide stop is on in the Control Tower.",
                      "Every run and email is written to the audit log."]
        if _live_conditional(text):
            guardrails.insert(1, "Sends only when there is something to report; quiet runs are logged as nothing to report.")
        autopilot = None
    elif template in _live.TEMPLATES:
        settings, extra = _live.design_settings(template, text)
        guardrails[0] = "Works live on the public internet: it only reads public pages and data, and alerts only after your approval."
        guardrails[1:1] = extra
        autopilot = None
    if template == "custom":
        guardrails[:2] = ["Adds records only after your approval, and only from the list or details you give. It never makes them up.",
                          "Emails its result only to the addresses you set for it, if any."]
    if autopilot:
        settings["auto_approve_limit"] = autopilot
        guardrails.insert(1, f"Autopilot: routine items up to {_inr(autopilot)} are actioned by policy and reported; everything else waits for approval.")
    name = spec["name"]
    if template == "bill_pay" and settings["categories"] != sorted(BILL_CATEGORIES):
        name = " & ".join(CATEGORY_LABELS[c] for c in settings["categories"][:2]) + " Bill Agent"
    blueprint = {
        "template": template,
        "name": name,
        "purpose": text,
        "summary": spec["summary"],
        "sources": spec["sources"],
        "steps": [{"kind": k, "title": t, "detail": d} for k, t, d in spec["steps"]],
        "settings": settings,
        "schedule": schedule,
        "schedule_label": describe_schedule(schedule),
        "guardrails": guardrails,
        "action": spec["action"],
        "mode": "live" if spec.get("live") else MODE,
        "requirements": [{**{k: n[k] for k in ("key", "label", "why", "required", "templates")}, "connect": n["templates"][0]} for n in _live.REQUIREMENTS.get(template, [])],
        "preview": template == "custom",
        **_clarifications(text, template, schedule),
    }
    return agent_samples.apply(blueprint, sample) if sample else blueprint


def _clarifications(text, template, schedule):
    questions = clarify(text, template, schedule)
    extra = {"questions": questions, "needs_details": bool(questions)}
    if template == "custom" and OWN_APP.search(text):
        extra["requirements"] = [{"key": "app", "label": "Your application", "required": True, "connect": "webapp_forms",
                                        "why": "The agent reads (and, after your approval, updates) your application through its MCP "
                                               "server, REST API, or a sign-in for apps with no API.",
                                        "templates": ["mcp_custom", "rest_custom", "rest_odata", "webapp_forms"]}]
    return extra


def _live_conditional(text):
    from . import live_sources
    return live_sources.conditional(text)


def email_settings(text):
    settings = {"recipients": _mail.recipients(text), "content": _mail.kind_of(text)}
    if settings["content"] == "weather":
        settings["city"] = _mail.city_of(text) or _mail.DEFAULT_CITY
    return settings


def _validate_email_setting(key, value):
    if key == "recipients":
        if not isinstance(value, list) or not 1 <= len(value) <= _mail.MAX_RECIPIENTS or \
                not all(isinstance(v, str) and _mail.EMAIL.fullmatch(v.strip()) for v in value):
            raise ValueError(f"Give 1 to {_mail.MAX_RECIPIENTS} valid email addresses")
        return list(dict.fromkeys(v.strip() for v in value))
    if key == "city":
        if not isinstance(value, str) or not 2 <= len(value.strip()) <= 80:
            raise ValueError("City must be 2 to 80 characters")
        return value.strip()
    if key in ("subject", "message"):
        limit = 150 if key == "subject" else 5000
        if value is not None and (not isinstance(value, str) or len(value) > limit):
            raise ValueError(f"{key.title()} must be text under {limit} characters")
        return (value or "").strip() or None
    if key == "content":
        if value not in ("weather", "offers", "general", "fx", "website", "news"):
            raise ValueError("Content must be weather, offers, fx, website, news or general")
        return value
    raise ValueError(f"Unknown setting: {key}")


def _email_run(blueprint, uid, tenant, run_id, model_call=None):
    """Compose the email and send it to the named addresses. Returns summary, items, totals, status."""
    settings = blueprint.get("settings") or {}
    text = blueprint["purpose"]
    if settings.get("content") == "weather" and not _mail.WEATHER.search(text):
        text += " weather"
    app = (settings.get("app") or {})
    try:
        if app.get("connector_id") and not settings.get("message"):
            from . import app_agent
            content = app_agent.email(blueprint["name"], *app_agent.run(uid, tenant, text, app, model_call))
        else:
            content = _mail.compose(text, settings, model_call=model_call, uid=uid, tenant=tenant)
    except Exception as error:  # noqa: BLE001 - reported on the run, retried on the next schedule
        return f"Could not prepare the email: {str(error)[:200]}. Nothing was sent.", [], {"error": str(error)[:200]}, "failed"
    if content.get("alert") is False and _live_conditional(text):
        first = (content.get("paragraphs") or ["Nothing to report."])[0]
        return f"Nothing to report, so no email was sent. {first}", [], {"sent": 0, "checked": len(content.get("table") or [])}, "no_action"
    via = _mail.channel(uid, tenant)
    items = []
    for index, address in enumerate(settings.get("recipients") or _mail.addresses(text, uid)):
        result = _mail.send(uid, tenant, address, content, key=f"agent:{run_id}:{address.lower()}", via=via)
        items.append({"id": f"EMAIL-{index + 1}", "title": f"Email to {address}", "subtitle": content["subject"], "category": "Email",
                      "source": content.get("source", "Aadhi"), "amount": None, "currency": None, "due_label": "Sent now" if result["ok"] else "Not sent",
                      "recommendation": "auto" if result["ok"] else "hold", "reasons": [] if result["ok"] else [result["message"]],
                      "checks": [f"Via {via.get('connector', 'email')}"], "draft": _mail.as_text(content)[:6000], "to": address, "priority": "normal",
                      "outcome": {"status": "Sent" if result["ok"] else "Not sent", "confirmation": result["message"][:200], "live": True}})
    sent = sum(1 for i in items if i["recommendation"] == "auto")
    if not items:
        return "No email address is set for this agent. Add one in its settings.", [], {}, "failed"
    summary = (f"Sent “{content['subject']}” to {', '.join(i['to'] for i in items if i['recommendation'] == 'auto')} via {via.get('connector', 'email')}."
               if sent == len(items) else
               f"Sent {sent} of {len(items)} emails. " + "; ".join(i["reasons"][0] for i in items if i["recommendation"] != "auto")[:400])
    return summary, items, {"sent": sent, "recipients": len(items), "via": via.get("connector")}, "completed" if sent else "failed"


def channels(tenant, agent_id):
    """Where a deployed agent can be started from."""
    return [
        {"channel": "workspace", "label": "Aadhi workspace", "detail": "Run, review and approve from the Agent Builder page.", "path": f"/agent-builder?agent={agent_id}"},
        {"channel": "desktop", "label": "Aadhi Desktop (Windows, macOS)", "detail": "The same agent, in the desktop app's workspace."},
        {"channel": "mobile", "label": "Phone and tablet", "detail": "Run and approve from the mobile workspace in any browser."},
        {"channel": "api", "label": "REST API", "detail": "Start a run from any system with a signed-in session.", "path": f"/api/tenants/{tenant}/custom-agents/{agent_id}/runs"},
        {"channel": "mcp", "label": "AI assistants over MCP", "detail": "Claude, ChatGPT and other MCP clients call run_custom_agent. Approval still happens in Aadhi.", "path": "/mcp"},
        {"channel": "schedule", "label": "Schedule", "detail": "Runs on its own schedule and waits for your approval."},
    ]


# ---------------------------------------------------------------- sample sources (sandbox)

def sample_bills(as_of):
    """Open bills from the sandbox billers. Fictional payees; amounts are stable per day."""
    d = lambda n: (as_of + timedelta(days=n)).isoformat()
    return [
        {"id": "B-PWR-1225", "payee": "Metro Power Distribution", "category": "power", "source": "Utility biller",
         "reference": "Consumer 04-118-2231 · Dec", "amount": 184_350.0, "previous": 176_900.0, "due_date": d(3), "late_fee": 1_850.0, "payee_verified": True},
        {"id": "B-PWR-1226", "payee": "Metro Power Distribution", "category": "power", "source": "Utility biller",
         "reference": "Consumer 04-118-2231 · Dec (resent)", "amount": 184_350.0, "previous": 176_900.0, "due_date": d(3), "late_fee": 0.0, "payee_verified": True,
         "duplicate_of": "B-PWR-1225"},
        {"id": "B-WTR-1207", "payee": "City Water Board", "category": "water", "source": "Utility biller",
         "reference": "Connection W-22871 · Q4", "amount": 22_480.0, "previous": 13_150.0, "due_date": d(6), "late_fee": 250.0, "payee_verified": True},
        {"id": "B-NET-1219", "payee": "CityNet Fibre", "category": "telecom", "source": "Utility biller",
         "reference": "Leased line 1 Gbps · Dec", "amount": 41_300.0, "previous": 41_300.0, "due_date": d(2), "late_fee": 500.0, "payee_verified": True},
        {"id": "B-MOB-1220", "payee": "Skyline Mobile Business", "category": "telecom", "source": "Utility biller",
         "reference": "42 business lines · Dec", "amount": 18_640.0, "previous": 18_200.0, "due_date": d(8), "late_fee": 0.0, "payee_verified": True},
        {"id": "B-RNT-0101", "payee": "Greenfield Business Park LLP", "category": "rent", "source": "Lease schedule",
         "reference": "Unit 4B lease · January", "amount": 325_000.0, "previous": 325_000.0, "due_date": d(5), "late_fee": 9_750.0, "payee_verified": True},
        {"id": "B-SW-1231", "payee": "Northwind Cloud Suite", "category": "software", "source": "Software subscriptions",
         "reference": "120 seats · annual renewal", "amount": 214_800.0, "previous": 198_000.0, "due_date": d(9), "late_fee": 0.0, "payee_verified": True},
        {"id": "B-SW-1232", "payee": "PixelDesk Design Tools", "category": "software", "source": "Software subscriptions",
         "reference": "Team plan · Dec", "amount": 12_400.0, "previous": 12_400.0, "due_date": d(4), "late_fee": 0.0, "payee_verified": False,
         "bank_change": "Payee bank account changed 2 days ago"},
    ]


def _erp_bills(as_of):
    """Vendor invoices from the sample ERP, with their three-way match outcome."""
    from .erp_agent import analyse, validate_dataset
    from .erp_sample import sample_dataset
    data = validate_dataset(sample_dataset(as_of))
    review = analyse(data)
    terms = {v["vendor_id"]: v["payment_terms_days"] for v in data["vendors"]}
    bills = []
    for n, inv in enumerate(review["invoices"], 1):
        invoice_date = inv["invoice_date"] if isinstance(inv["invoice_date"], date) else date.fromisoformat(str(inv["invoice_date"]))
        due = invoice_date + timedelta(days=terms.get(inv["vendor_id"], 30))
        bills.append({"id": f"B-{inv['invoice_number']}-{n}", "payee": inv["vendor"], "category": "vendor", "source": "ERP vendor invoice",
                      "reference": f"Invoice {inv['invoice_number']} · {inv['po_number']}", "amount": inv["amount"], "previous": None,
                      "due_date": due.isoformat(), "late_fee": 0.0, "payee_verified": True,
                      "match_issues": inv["issues"] if inv["status"] == "exception" else []})
    return bills


def _bill_run(settings, as_of, live_bills=None):
    window = settings.get("due_within_days", 10)
    limit = settings.get("per_item_limit")
    categories = set(settings.get("categories") or BILL_CATEGORIES)
    bills = live_bills if live_bills is not None else [b for b in sample_bills(as_of) + _erp_bills(as_of) if b["category"] in categories]
    items = []
    for bill in bills:
        due = date.fromisoformat(bill["due_date"])
        days = (due - as_of).days
        if days > window:
            continue
        checks, holds = [], []
        if bill.get("duplicate_of"):
            holds.append(f"Duplicate of {bill['duplicate_of']}")
        else:
            checks.append("No duplicate")
        if bill.get("previous") and bill["amount"] > bill["previous"] * 1.25:
            holds.append(f"Amount is {round((bill['amount'] / bill['previous'] - 1) * 100)}% higher than last cycle")
        elif bill.get("previous"):
            checks.append("Amount in line with last cycle")
        if not bill["payee_verified"]:
            holds.append(bill.get("bank_change") or "Payee not verified")
        elif live_bills is None:
            checks.append("Payee verified")
        elif bill.get("fund_account_id"):
            checks.append("Payout account on file")
        else:
            checks.append("No payout account: will be approved for manual payment")
        if bill.get("match_issues"):
            holds.extend(bill["match_issues"])
        elif bill["category"] == "vendor":
            checks.append("Three-way match passed")
        over_limit = bool(limit and bill["amount"] > limit and not holds)
        if over_limit:
            holds.append(f"Over your {_inr(limit)} per-bill limit")
        overdue = days < 0
        items.append({
            "id": bill["id"], "title": bill["payee"], "subtitle": bill["reference"],
            "category": CATEGORY_LABELS[bill["category"]], "source": bill["source"],
            "amount": round(bill["amount"], 2), "currency": "INR",
            "due_date": bill["due_date"], "due_label": ("Overdue by %d days" % -days) if overdue else ("Due today" if days == 0 else f"Due in {days} days"),
            "late_fee": bill["late_fee"], "recommendation": "hold" if holds else "act",
            "reasons": holds, "checks": checks, "priority": "high" if days <= 3 else "normal",
            "overridable": over_limit, "fund_account_id": bill.get("fund_account_id"),
        })
    items.sort(key=lambda i: (i["recommendation"] != "act", i["due_date"], -i["amount"]))
    ready = [i for i in items if i["recommendation"] == "act"]
    held = [i for i in items if i["recommendation"] == "hold"]
    total = sum(i["amount"] for i in ready)
    fees = sum(i["late_fee"] for i in ready if i["priority"] == "high")
    summary = (f"{len(items)} bills due within {window} days across {len({i['source'] for i in items})} sources. "
               f"{len(ready)} are ready to pay ({_inr(total)}); {len(held)} are held for a reason."
               + (f" Paying the urgent ones avoids {_inr(fees)} in late fees." if fees else ""))
    return summary, items, {"ready_total": total, "held": len(held), "late_fees_avoided": fees}


def sample_receivables(as_of):
    d = lambda n: (as_of - timedelta(days=n)).isoformat()
    return [
        ("INV-30411", "Asha Retail Pvt Ltd", "accounts@asharetail.example", 148_200.0, d(12), None),
        ("INV-30388", "Kaveri Foods", "finance@kaverifoods.example", 86_500.0, d(34), None),
        ("INV-30352", "Deccan Motors", "ap@deccanmotors.example", 412_000.0, d(71), None),
        ("INV-30421", "Bluebay Hotels", "payables@bluebay.example", 54_900.0, d(4), None),
        ("INV-30390", "Lotus Pharma", "ap@lotuspharma.example", 233_750.0, d(27), "Disputed: short shipment on line 3"),
        ("INV-30437", "Orbit Electronics", "accounts@orbit.example", 61_250.0, d(-6), None),
    ]


def _collections_run(settings, as_of, live_rows=None, source=None):
    minimum = settings.get("min_days_overdue", 1)
    escalate = settings.get("escalate_after_days", 60)
    items = []
    for number, customer, contact, amount, due, dispute in (live_rows if live_rows is not None else sample_receivables(as_of)):
        days = (as_of - date.fromisoformat(due)).days
        if days < minimum:
            continue
        if dispute:
            tone, rec, reasons = "Hold", "hold", [dispute]
        elif days > escalate:
            tone, rec, reasons = "Final notice and escalation to finance", "act", []
        elif days > 30:
            tone, rec, reasons = "Firm reminder", "act", []
        else:
            tone, rec, reasons = "Friendly reminder", "act", []
        draft = (f"Dear {customer} team, invoice {number} for {_inr(amount)} was due on {due} and is now {days} days overdue. "
                 + ("Please arrange payment this week to avoid escalation." if days > 30 else "Could you let us know when we can expect payment?"))
        items.append({"id": number, "title": customer, "subtitle": f"Invoice {number} · {tone}", "category": "Receivable",
                      "source": source or "Accounts receivable", "amount": amount, "currency": "INR", "due_date": due,
                      "due_label": f"{days} days overdue", "recommendation": rec, "reasons": reasons,
                      "checks": (["Contact on file"] if contact else ["No email on file"]) + (["No dispute"] if not dispute else []), "draft": draft, "to": contact,
                      "priority": "high" if days > 30 else "normal"})
    items.sort(key=lambda i: (i["recommendation"] != "act", -i["amount"]))
    ready = [i for i in items if i["recommendation"] == "act"]
    total = sum(i["amount"] for i in ready)
    return (f"{len(items)} overdue invoices worth {_inr(sum(i['amount'] for i in items))}. "
            f"{len(ready)} reminders are drafted ({_inr(total)}); disputed invoices are held."), items, {"ready_total": total}


def _procurement_run(settings, as_of):
    from .erp_agent import analyse, validate_dataset
    from .erp_sample import sample_dataset
    review = analyse(validate_dataset(sample_dataset(as_of)))
    limit = settings.get("per_item_limit")
    items = []
    for r in review["reorders"]:
        reasons = [f"Over your {_inr(limit)} per-item limit"] if limit and r["estimated_value"] > limit else []
        over_limit = bool(reasons)
        if r["vendor"] == "Select vendor":
            reasons.append("No preferred vendor on file")
            over_limit = False
        items.append({"id": r["sku"], "title": r["description"], "subtitle": f"{r['quantity']} {r['unit']} from {r['vendor']}",
                      "category": "Requisition", "source": "ERP stock", "amount": r["estimated_value"], "currency": "INR",
                      "due_date": (as_of + timedelta(days=r["needed_by"])).isoformat(), "due_label": f"Lead time {r['needed_by']} days",
                      "recommendation": "hold" if reasons else "act", "reasons": reasons, "checks": [r["reason"]],
                      "priority": "high" if r["available"] <= 0 else "normal", "overridable": over_limit})
    ready = [i for i in items if i["recommendation"] == "act"]
    total = sum(i["amount"] for i in ready)
    return (f"{len(items)} items will run short before new stock arrives. "
            f"{len(ready)} requisitions are ready ({_inr(total)})."), items, {"ready_total": total}


def sample_spend(as_of):
    d = lambda n: (as_of - timedelta(days=n)).isoformat()
    return [
        ("SP-1", "Duplicate charge", "Skyroute Travel", "Card ••4421 charged twice for booking SR-88213", 38_600.0, d(3), "refund"),
        ("SP-2", "Unused seats", "Northwind Cloud Suite", "18 of 120 seats not used for 60+ days", 32_220.0, d(10), "reduce seats"),
        ("SP-3", "Out of policy", "Harbour View Hotel", "₹14,500 per night against a ₹9,000 policy limit", 16_500.0, d(6), "recover difference"),
        ("SP-4", "Unused subscription", "FormFlow Pro", "No sign-ins for 97 days", 7_080.0, d(14), "cancel"),
        ("SP-5", "Possible personal spend", "StreamMax Premium", "Consumer streaming plan on a company card", 1_499.0, d(9), "ask cardholder"),
    ]


def _expense_run(settings, as_of):
    limit = settings.get("per_item_limit")
    items = []
    for sid, kind, vendor, detail, saving, when, action in sample_spend(as_of):
        reasons = ["Needs the cardholder's explanation first"] if action == "ask cardholder" else []
        over_limit = bool(limit and saving > limit and not reasons)
        if over_limit:
            reasons.append(f"Over your {_inr(limit)} per-item limit")
        items.append({"id": sid, "title": f"{vendor}: {kind}", "subtitle": detail, "category": kind, "source": "Card and subscriptions",
                      "amount": saving, "currency": "INR", "due_date": when, "due_label": f"Proposed: {action}",
                      "recommendation": "hold" if reasons else "act", "reasons": reasons, "checks": [], "priority": "normal",
                      "overridable": over_limit})
    ready = [i for i in items if i["recommendation"] == "act"]
    total = sum(i["amount"] for i in ready)
    return (f"{len(items)} findings in this month's spend. Acting on {len(ready)} of them saves {_inr(total)}."), items, {"ready_total": total}


def _custom_run(blueprint, model_call=None, uid=None, tenant=None):
    """A custom agent does the task: live data when the request needs it (weather, rates, website status,
    news, records in a connected system), otherwise the organization's model writes the result itself."""
    from . import app_agent, live_sources
    purpose = blueprint["purpose"]
    app = app_agent.app_for(uid, tenant, blueprint)
    if app:
        return app_agent.run(uid, tenant, purpose, app, model_call, agent_id=blueprint.get("_agent"),
                             source=(blueprint.get("settings") or {}).get("list"))
    base = {"id": "RESULT-1", "subtitle": purpose[:140], "amount": None, "currency": None, "due_date": None,
            "reasons": [], "checks": [], "priority": "normal"}
    try:
        live = live_sources.fetch(purpose, uid, tenant)
    except Exception as error:  # noqa: BLE001 - reported, never replaced by invented figures
        _log.info("Live data unavailable for a custom agent", exc_info=True)
        return (f"Could not read the live data this agent needs: {str(error)[:200]}. It will try again on its next run.",
                [], {"error": str(error)[:200]})
    if live:
        item = {**base, "title": live["title"], "category": "Live data", "source": live.get("source", "Live data"),
                "due_label": "Ready", "recommendation": "info", "draft": live_sources.markdown(live)[:6000],
                "table": (live.get("table") or [])[:100]}
        first = (live.get("paragraphs") or [""])[0]
        return f"{live['title']}: {first}"[:400], [item], {"rows": len(live.get("table") or []), "source": live.get("source")}
    if live_sources.needs_records(purpose):
        # "List the X records from our system": without the records, a model can only make them up.
        return ("No connected system has a list that matches this request, so nothing was produced. Connect the application in "
                "Integrations & MCP, or name it (or its list, such as tickets or customers) in the request.",
                [], {"error": "no matching connected list"})
    from .ai_gateway import generate
    call = model_call or (lambda messages: generate(messages, timeout=180, max_tokens=3000))
    try:
        draft = call([{"role": "system", "content": "You are an Aadhi agent. Do the task the request describes and return the result itself "
                       "(the report, summary, list, message, analysis or plan it asks for), written for a business user in Markdown. "
                       "Do not write instructions on how someone could do it, and do not describe setup steps. Never invent live figures "
                       "(prices, exchange rates, weather, stock levels, news, company statistics): say when such figures were not available. "
                       "Do not claim to have taken actions in other systems, and never write placeholder or sample records "
                       "for data that was not given to you."},
                      {"role": "user", "content": purpose}])
        draft = str(draft).split("</think>")[-1].strip()
        if not draft:
            raise ValueError("empty answer")
        source = "model"
    except Exception:
        draft = ("The AI model did not answer in time, so no result was produced on this run. It will try again on the next run; "
                 "you can also press Run now.")
        source = "rules"
    item = {**base, "title": "Result" if source == "model" else "No result this run", "category": "Result",
            "source": "Aadhi AI" if source == "model" else "Aadhi rules", "due_label": "Ready" if source == "model" else "Retry",
            "recommendation": "info", "draft": draft[:6000]}
    if source != "model":
        return "The AI model did not answer in time. Nothing was produced; the agent will try again on its next run.", [item], {"error": "model unavailable"}
    return "The result is ready below.", [item], {}


RUNNERS = {"bill_pay": _bill_run, "collections": _collections_run, "procurement": _procurement_run, "expense_audit": _expense_run}
RUNNERS.update(_more.RUNNERS)


def _bill_number(item_id):
    """The bill's own number in an item id (LIVE-<row>-<number>), without the row, which moves; empty when the bill has none."""
    number = str(item_id).split("-", 2)[-1]
    return "" if re.fullmatch(r"Row\d+", number) else number


def _not_paid_twice(tenant, bills):
    """Hold bills this organization already approved while its own list still shows them as unpaid."""
    since = _now() - 90 * 86400
    with connection() as db:
        paid = [dict(r) for r in db.execute("""SELECT a.item_id,a.target,a.amount,a.confirmation,a.created_at FROM custom_agent_actions a
                                               JOIN custom_agents g ON g.id=a.agent_id
                                               WHERE a.tenant_id=? AND g.template='bill_pay' AND a.status='completed' AND a.created_at>=?""", (tenant, since)).fetchall()]
    for bill in bills:
        for done in paid:
            same = done["target"] == bill["payee"][:200] and abs((done["amount"] or 0) - bill["amount"]) < 0.01
            # Rows without a bill number are only recognised by payee and amount, within one billing month.
            number = _bill_number(bill["id"])
            if same and (number == _bill_number(done["item_id"]) if number else done["created_at"] > _now() - 25 * 86400):
                on = datetime.fromtimestamp(done["created_at"], IST).strftime("%d %b %Y")
                paid_by = f"Already sent for payment on {on} ({done['confirmation']})" if str(done["confirmation"]).startswith("pout_") \
                    else f"Already approved for manual payment on {on}; your list still shows it as unpaid"
                bill["match_issues"] = [paid_by, *(bill.get("match_issues") or [])]
                break
    return bills


def _live_prepare(blueprint, uid, tenant, source, as_of=None):
    from . import agent_sources
    as_of = as_of or datetime.now(IST).date()
    try:
        records = agent_sources.read(uid, tenant, source)
    except Exception as error:  # noqa: BLE001 - reported on the run, retried on the next schedule
        return f"Could not read {source['connector']} ({source['tool_title']}): {str(error)[:200]}. Nothing was prepared.", [], {"error": str(error)[:200]}
    settings = blueprint.get("settings") or {}
    label = f"{source['connector']} · {source['tool_title']}"
    if blueprint["template"] == "bill_pay":
        summary, items, totals = _bill_run(settings, as_of, _not_paid_twice(tenant, agent_sources.bills_from(records, as_of, label)))
    else:
        summary, items, totals = _collections_run(settings, as_of, agent_sources.receivables_from(records, as_of), label)
    return f"Read {len(records)} rows from {label}. " + summary, items, {**totals, "source_rows": len(records)}


def prepare(blueprint, as_of=None, model_call=None, uid=None, tenant=None):
    as_of = as_of or datetime.now(IST).date()
    sample = (blueprint.get("settings") or {}).get("sample")
    if sample:
        from . import agent_samples
        return agent_samples.run(sample, blueprint["purpose"], model_call)
    if blueprint["template"] == "custom":
        return _custom_run(blueprint, model_call, uid, tenant)
    if blueprint["template"] == "support_triage" and uid and tenant:
        from . import helpdesk_live
        app = (blueprint.get("settings") or {}).get("app") or {}
        target = helpdesk_live.find_target(uid, tenant, app.get("connector_id"))
        if app.get("connector_id") and not target:
            from . import app_agent
            return app_agent.run(uid, tenant, blueprint["purpose"], app, model_call)
        live = helpdesk_live.triage(uid, tenant, blueprint["purpose"], model_call, target=target) if target else None
        if live:
            return live  # the organization's own helpdesk; the sandbox tickets are only used when none is connected
    if blueprint["template"] == "web_monitor":
        return _live.web_monitor_run(blueprint.get("settings") or {}, as_of, blueprint.get("_previous"))
    if blueprint["template"] == "fx_watch":
        return _live.fx_watch_run(blueprint.get("settings") or {}, as_of)
    return RUNNERS[blueprint["template"]](blueprint.get("settings") or {}, as_of)


# ---------------------------------------------------------------- persistence

def _agent_view(row, tenant, stats=None):
    blueprint = json.loads(row["blueprint"])
    view = {"id": row["id"], "name": row["name"], "purpose": row["purpose"], "template": row["template"],
            "status": row["status"], "version": row["version"], "blueprint": blueprint,
            "schedule_label": describe_schedule(blueprint.get("schedule")), "next_run_at": row["next_run_at"],
            "created_at": row["created_at"], "updated_at": row["updated_at"], "channels": channels(tenant, row["id"])}
    try:
        with connection() as db:
            view["connections"] = _live.connections(db, tenant, row["template"])
    except Exception:  # noqa: BLE001 - the checklist is advisory
        view["connections"] = []
    if stats is not None:
        view.update(stats)
    return view


def _run_view(row, agent_name=None):
    proposals = json.loads(row["proposals"])
    view = {"id": row["id"], "agent_id": row["agent_id"], "status": row["status"], "trigger": row["trigger"],
            "summary": row["summary"], "items": proposals.get("items", []), "totals": proposals.get("totals", {}),
            "action": proposals.get("action"), "created_at": row["created_at"], "decided_at": row["decided_at"]}
    if agent_name:
        view["agent_name"] = agent_name
    return view


def _load_agent(db, tenant, agent_id):
    row = db.execute("SELECT * FROM custom_agents WHERE tenant_id=? AND id=?", (tenant, agent_id)).fetchone()
    if not row or row["status"] == "retired":
        raise LookupError("Agent not found")
    return dict(row)


def create(uid, tenant, purpose, name=None, schedule=None, settings=None, channel="workspace", background=False):
    settings = dict(settings or {})
    blueprint = design(purpose, settings.pop("sample", None))
    if blueprint.get("needs_details"):
        raise ValueError("Tell the agent a little more before it is deployed: "
                         + " ".join(q["label"] for q in blueprint["questions"]))
    if blueprint["template"] == "email_report" and _mail.wants_self(purpose):
        me = _mail.email_of(uid)
        if me and me.lower() not in {r.lower() for r in blueprint["settings"]["recipients"]}:
            blueprint["settings"]["recipients"].append(me)
    if name is not None:
        name = name.strip()
        if not 1 <= len(name) <= 80:
            raise ValueError("Agent name must be 1 to 80 characters")
        blueprint["name"] = name
    if schedule is not None:
        blueprint["schedule"] = _validate_schedule(schedule)
        blueprint["schedule_label"] = describe_schedule(blueprint["schedule"])
    if settings:
        settings, live = _split_live(uid, tenant, blueprint["template"], settings, bool(blueprint["settings"].get("sample")))
        blueprint["settings"] = _merge_settings(blueprint["template"], blueprint["settings"], settings)
        _apply_live(blueprint, live)
    now = _now()
    agent_id = str(uuid.uuid4())
    with connection() as db:
        _admin(db, uid, tenant)
        if db.execute("SELECT COUNT(*) AS n FROM custom_agents WHERE tenant_id=? AND status!='retired'", (tenant,)).fetchone()["n"] >= MAX_AGENTS:
            raise OverflowError("Agent limit reached")
        db.execute("""INSERT INTO custom_agents(id,tenant_id,name,purpose,template,blueprint,status,version,next_run_at,created_by,created_at,updated_at)
                      VALUES (?,?,?,?,?,?, 'active',1,?,?,?,?)""",
                   (agent_id, tenant, blueprint["name"], purpose.strip(), blueprint["template"], json.dumps(blueprint),
                    next_run(blueprint.get("schedule")), uid, now, now))
        _event(db, tenant, uid, channel, "agent.deployed", agent=agent_id, detail=f"{blueprint['name']} ({blueprint['template']})")
        row = db.execute("SELECT * FROM custom_agents WHERE id=?", (agent_id,)).fetchone()
        view = _agent_view(dict(row), tenant)
    if blueprint["template"] == "email_report" and SEND_NOW.search(_mail.EMAIL.sub(" ", purpose)):
        # "... send a test email now": the first run starts with the deploy.
        try:
            view["first_run"] = start_run(uid, tenant, agent_id, trigger="deploy", channel=channel, background=background)
        except PermissionError as error:
            view["first_run_error"] = str(error)
    return view


SEND_NOW = re.compile(r"\b(now|right away|immediately|test e-?mail|test mail|straight away)\b", re.I)


def _validate_schedule(schedule):
    if schedule in (None, {}):
        return None
    if not isinstance(schedule, dict) or schedule.get("kind") not in ("interval", "daily", "weekdays", "weekly", "monthly"):
        raise ValueError("Schedule must be an interval, daily, weekly or monthly")
    if schedule["kind"] == "interval":
        minutes = schedule.get("minutes")
        if type(minutes) is not int or not 5 <= minutes <= 720:
            raise ValueError("Interval schedules run every 5 to 720 minutes")
        return {"kind": "interval", "minutes": minutes}
    hour = schedule.get("hour", 9)
    if type(hour) is not int or not 0 <= hour <= 23:
        raise ValueError("Schedule hour must be 0 to 23")
    clean = {"kind": schedule["kind"], "hour": hour}
    if schedule["kind"] == "weekly":
        if type(schedule.get("weekday")) is not int or not 0 <= schedule["weekday"] <= 6:
            raise ValueError("Weekly schedules need a weekday from 0 (Monday) to 6")
        clean["weekday"] = schedule["weekday"]
    if schedule["kind"] == "monthly":
        if type(schedule.get("day")) is not int or not 1 <= schedule["day"] <= 28:
            raise ValueError("Monthly schedules need a day from 1 to 28")
        clean["day"] = schedule["day"]
    return clean


LIVE_KEYS = {"bill_pay": ("data_source", "payout"), "collections": ("data_source", "email"),
             "custom": ("app", "list"), "email_report": ("app",), "support_triage": ("app",)}


def _split_live(uid, tenant, template, changes, sampled=False):
    """Validate connection settings (data source, payout, email) against the organization's connections."""
    changes = dict(changes or {})
    live = {}
    if sampled and any(key in changes for key in ("data_source", "app", "list")):
        raise ValueError("This agent reads a public demo source. Build an agent of your own to work in your application")
    for key in ("data_source", "payout", "email", "app", "list"):
        if key in changes:
            if key not in LIVE_KEYS.get(template, ()):
                raise ValueError(f"This agent does not use {'an' if key[0] in 'aeiou' else 'a'} {key.replace('_', ' ')} setting")
            from . import agent_sources
            live[key] = agent_sources.validate(uid, tenant, key, changes.pop(key))
    return changes, live


def _apply_live(blueprint, live):
    settings = blueprint.setdefault("settings", {})
    for key, value in live.items():
        if value is None:
            settings.pop(key, None)
        else:
            settings[key] = value
    if settings.get("data_source"):
        blueprint["mode"] = "live"
        settings.pop("auto_approve_limit", None)  # live money and messages always wait for a person
    elif blueprint.get("template") in ("bill_pay", "collections"):
        blueprint["mode"] = MODE
    elif blueprint.get("template") == "custom" and "app" in live:
        blueprint["mode"] = "live" if (settings.get("app") or {}).get("connector_id") else MODE


def _merge_settings(template, current, changes):
    allowed = {"bill_pay": {"categories", "due_within_days", "per_item_limit"},
               "collections": {"min_days_overdue", "escalate_after_days"},
               "procurement": {"per_item_limit"}, "expense_audit": {"unused_after_days", "per_item_limit"},
               **_more.SETTINGS_KEYS, **_live.SETTINGS_KEYS}.get(template, set())
    if template == "email_report":
        allowed = {"recipients", "city", "subject", "message", "content"}
    if template == "custom":
        allowed = {"report_to"}
    if template not in ("custom", "email_report", *_live.TEMPLATES):
        allowed = set(allowed) | {"auto_approve_limit"}
    merged = dict(current)
    for key, value in (changes or {}).items():
        if key not in allowed:
            raise ValueError(f"Unknown setting: {key}")
        if key == "report_to":
            merged[key] = _validate_email_setting("recipients", value) if value else []
            continue
        if template == "email_report":
            merged[key] = _validate_email_setting(key, value)
            continue
        if template in _live.TEMPLATES:
            merged[key] = _live.validate_setting(key, value)
            continue
        if key == "categories":
            if not isinstance(value, list) or not value or any(v not in BILL_CATEGORIES for v in value):
                raise ValueError("Unknown bill category")
            value = sorted(set(value))
        elif key == "auto_approve_limit":
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1e10):
                raise ValueError("Autopilot limit must be between 0 and 10,000,000,000")
            value = value or None
        elif key in ("per_item_limit", "min_balance", "refund_limit"):
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not 100 <= value <= 1e10):
                raise ValueError("Per-item limit must be between 100 and 10,000,000,000")
        elif isinstance(value, bool) or type(value) is not int or not 1 <= value <= 365:
            raise ValueError(f"{key} must be a whole number of days from 1 to 365")
        merged[key] = value
    return merged


def update(uid, tenant, agent_id, changes, channel="workspace"):
    live = {}
    if changes.get("settings"):
        with connection() as db:
            _admin(db, uid, tenant)
            current = _load_agent(db, tenant, agent_id)
        settings, live = _split_live(uid, tenant, current["template"], changes["settings"],
                                     bool((json.loads(current["blueprint"]).get("settings") or {}).get("sample")))
        changes = {**changes, "settings": settings}
    with connection() as db:
        _admin(db, uid, tenant)
        agent = _load_agent(db, tenant, agent_id)
        blueprint = json.loads(agent["blueprint"])
        status = agent["status"]
        if "status" in changes and changes["status"] is not None:
            if changes["status"] not in ("active", "paused"):
                raise ValueError("Status must be active or paused")
            status = changes["status"]
        if changes.get("name") is not None:
            name = changes["name"].strip()
            if not 1 <= len(name) <= 80:
                raise ValueError("Agent name must be 1 to 80 characters")
            blueprint["name"] = name
        if "schedule" in changes:
            blueprint["schedule"] = _validate_schedule(changes["schedule"])
            blueprint["schedule_label"] = describe_schedule(blueprint["schedule"])
        if changes.get("settings"):
            blueprint["settings"] = _merge_settings(blueprint["template"], blueprint.get("settings") or {}, changes["settings"])
        if live:
            if (blueprint.get("settings") or {}).get("auto_approve_limit") and "auto_approve_limit" in (changes.get("settings") or {}) and \
                    (blueprint["settings"].get("data_source") or live.get("data_source")):
                raise ValueError("Autopilot is off for agents that work on your own systems; every item waits for approval")
            _apply_live(blueprint, live)
        elif (blueprint.get("settings") or {}).get("data_source") and (changes.get("settings") or {}).get("auto_approve_limit"):
            raise ValueError("Autopilot is off for agents that work on your own systems; every item waits for approval")
        next_at = next_run(blueprint.get("schedule")) if status == "active" else None
        db.execute("""UPDATE custom_agents SET name=?,blueprint=?,status=?,version=version+1,next_run_at=?,updated_at=?
                      WHERE tenant_id=? AND id=?""",
                   (blueprint["name"], json.dumps(blueprint), status, next_at, _now(), tenant, agent_id))
        action = "agent.paused" if status == "paused" and agent["status"] != "paused" else \
            "agent.resumed" if status == "active" and agent["status"] == "paused" else "agent.updated"
        _event(db, tenant, uid, channel, action, agent=agent_id)
        return _agent_view(dict(db.execute("SELECT * FROM custom_agents WHERE id=?", (agent_id,)).fetchone()), tenant)


def retire(uid, tenant, agent_id, channel="workspace"):
    with connection() as db:
        _admin(db, uid, tenant)
        _load_agent(db, tenant, agent_id)
        db.execute("UPDATE custom_agents SET status='retired',next_run_at=NULL,updated_at=? WHERE tenant_id=? AND id=?", (_now(), tenant, agent_id))
        db.execute("UPDATE custom_agent_runs SET status='cancelled',decided_at=? WHERE tenant_id=? AND agent_id=? AND status='awaiting_approval'",
                   (_now(), tenant, agent_id))
        _event(db, tenant, uid, channel, "agent.retired", agent=agent_id)


def _stats(db, tenant, agent_id):
    runs = db.execute("SELECT COUNT(*) AS n, MAX(created_at) AS last FROM custom_agent_runs WHERE tenant_id=? AND agent_id=?", (tenant, agent_id)).fetchone()
    pending = db.execute("SELECT COUNT(*) AS n FROM custom_agent_runs WHERE tenant_id=? AND agent_id=? AND status='awaiting_approval'", (tenant, agent_id)).fetchone()["n"]
    acted = db.execute("SELECT COUNT(*) AS n, COALESCE(SUM(amount),0) AS total FROM custom_agent_actions WHERE tenant_id=? AND agent_id=?", (tenant, agent_id)).fetchone()
    last = db.execute("SELECT status,summary FROM custom_agent_runs WHERE tenant_id=? AND agent_id=? ORDER BY created_at DESC LIMIT 1", (tenant, agent_id)).fetchone()
    return {"runs": runs["n"], "last_run_at": runs["last"], "last_run_status": last["status"] if last else None,
            "last_run_summary": last["summary"][:300] if last else None, "pending_approvals": pending, "actions": acted["n"], "actioned_value": float(acted["total"] or 0)}


def list_agents(uid, tenant):
    with connection() as db:
        require_membership(db, uid, tenant)
        rows = db.execute("SELECT * FROM custom_agents WHERE tenant_id=? AND status!='retired' ORDER BY created_at DESC", (tenant,)).fetchall()
        return [_agent_view(dict(r), tenant, _stats(db, tenant, r["id"])) for r in rows]


def get_agent(uid, tenant, agent_id):
    with connection() as db:
        require_membership(db, uid, tenant)
        agent = _load_agent(db, tenant, agent_id)
        return _agent_view(agent, tenant, _stats(db, tenant, agent_id))


def _stopped(db, tenant):
    try:
        return bool(db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?", (tenant,)).fetchone())
    except Exception:
        return False


def start_run(uid, tenant, agent_id, trigger="manual", channel="workspace", as_of=None, model_call=None, background=False):
    with connection() as db:
        if uid is not None:
            require_membership(db, uid, tenant)
        agent = _load_agent(db, tenant, agent_id)
        if _stopped(db, tenant):
            raise PermissionError("Automation is stopped for this organization in the Control Tower")
        if agent["status"] != "active":
            raise PermissionError("This agent is paused")
        blueprint = json.loads(agent["blueprint"])
        if blueprint["template"] != "email_report" and not (blueprint.get("settings") or {}).get("sample") and classify(agent["purpose"]) == "email_report":
            # Agents created before email agents existed only drafted (or were taken for a website monitor
            # because of the address's domain); they now send what was asked for.
            blueprint.update({k: v for k, v in design(agent["purpose"]).items() if k not in ("name", "schedule", "schedule_label")})
            db.execute("UPDATE custom_agents SET template=?,blueprint=?,updated_at=? WHERE id=?",
                       ("email_report", json.dumps(blueprint), _now(), agent_id))
            agent["template"] = "email_report"
        if blueprint["template"] == "web_monitor":
            last = db.execute("SELECT proposals FROM custom_agent_runs WHERE tenant_id=? AND agent_id=? ORDER BY created_at DESC LIMIT 1",
                              (tenant, agent_id)).fetchone()
            blueprint["_previous"] = (json.loads(last["proposals"]).get("totals") or {}).get("fingerprints") if last else None
    blueprint["_agent"] = agent_id
    if blueprint["template"] == "email_report":
        return _start_email_run(uid, tenant, agent, blueprint, trigger, channel, model_call, background)
    source = (blueprint.get("settings") or {}).get("data_source")
    if source and blueprint["template"] in LIVE_KEYS:
        summary, items, totals = _live_prepare(blueprint, uid or agent["created_by"], tenant, source, as_of)
    else:
        summary, items, totals = prepare(blueprint, as_of, model_call, uid or agent["created_by"], tenant)
    if blueprint["template"] == "custom" and (blueprint.get("settings") or {}).get("report_to"):
        run_id = str(uuid.uuid4())
        totals["emailed"] = _email_result(uid or agent["created_by"], tenant, agent["name"], blueprint, run_id, summary, items, totals)
    else:
        run_id = str(uuid.uuid4())
    limit = (blueprint.get("settings") or {}).get("auto_approve_limit") if not source else None
    auto = []
    if limit and blueprint["template"] != "custom":
        # Autopilot: routine items within the policy limit are approved by the agent's own policy.
        for item in items:
            if (item["recommendation"] == "act" and item.get("amount") is not None and item["amount"] <= limit
                    and item.get("priority") != "high"):
                item["recommendation"] = "auto"
                auto.append(item)
    if auto:
        summary += f" {len(auto)} routine item{'s' if len(auto) != 1 else ''} handled on autopilot."
    waiting = any(i["recommendation"] == "act" for i in items)
    report = blueprint["template"] == "custom" or totals.get("live_read")  # results to read, not items to approve
    status = "awaiting_approval" if waiting else "completed" if auto or (report and items and not totals.get("error")) \
        else "failed" if report and (totals.get("error") or blueprint["template"] == "custom") else "no_action"
    now = _now()
    action = TEMPLATES[blueprint["template"]]["action_done"]
    for item in auto:
        item["outcome"] = {"status": action, "confirmation": "SBX-" + uuid.uuid4().hex[:10].upper(), "policy": True}
    with connection() as db:
        db.execute("""INSERT INTO custom_agent_runs(id,tenant_id,agent_id,status,trigger,summary,proposals,started_by,created_at)
                      VALUES (?,?,?,?,?,?,?,?,?)""",
                   (run_id, tenant, agent_id, status, trigger, summary,
                    json.dumps({"items": items, "totals": totals, "action": blueprint["action"]}), uid, now))
        if not waiting and auto:
            db.execute("UPDATE custom_agent_runs SET decided_by=?,decided_at=? WHERE id=?", ("policy:autopilot", now, run_id))
        for item in auto:
            db.execute("""INSERT INTO custom_agent_actions(id,tenant_id,agent_id,run_id,item_id,action,target,amount,currency,status,confirmation,approved_by,created_at)
                          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (str(uuid.uuid4()), tenant, agent_id, run_id, item["id"], action, item["title"][:200], item.get("amount"),
                        item.get("currency"), "completed_in_sandbox", item["outcome"]["confirmation"], "policy:autopilot", now))
        _event(db, tenant, uid, channel, "run.started", agent=agent_id, run=run_id, detail=f"{trigger}: {len(items)} items")
        if auto:
            _event(db, tenant, None, "autopilot", "run.auto_approved", agent=agent_id, run=run_id,
                   detail=f"{len(auto)} items within the {_inr(limit)} autopilot limit")
        link = "/agent-builder?agent=" + agent_id
        if waiting:
            n = sum(1 for i in items if i["recommendation"] == "act")
            notifications.notify(db, tenant, "approval", f"{agent['name']} needs approval",
                                 f"{n} item{'s' if n != 1 else ''} ready" + (f"; {len(auto)} done on autopilot" if auto else "") + ". " + summary[:300], link)
        elif auto:
            notifications.notify(db, tenant, "success", f"{agent['name']} finished on autopilot",
                                 f"{len(auto)} items actioned within your {_inr(limit)} limit. " + summary[:300], link)
        elif report and status == "failed":
            notifications.notify(db, tenant, "failure", f"{agent['name']} was interrupted", summary[:500], link)
        elif report and trigger == "schedule":
            notifications.notify(db, tenant, "success", f"{agent['name']} finished", summary[:500], link)
        row = db.execute("SELECT * FROM custom_agent_runs WHERE id=?", (run_id,)).fetchone()
        return _run_view(dict(row), agent["name"])


def _email_result(uid, tenant, agent_name, blueprint, run_id, summary, items, totals):
    """Send a finished (or interrupted) run to the addresses the owner set. Never raises: the run itself stands."""
    from . import app_agent
    if totals.get("app_report"):
        content = app_agent.email(agent_name, summary, items, totals)
    else:
        text = next((i["draft"] for i in items if i.get("draft")), "")
        content = {"subject": f"{agent_name}: {'interrupted' if totals.get('error') else 'result'}, {datetime.now(IST).strftime('%d %b %Y')}",
                   "title": agent_name, "paragraphs": [summary] + [p for p in re.sub(r"[*#`]", "", text).split("\n\n") if p.strip()][:40], "source": "Aadhi"}
    results = []
    for address in blueprint["settings"]["report_to"]:
        try:
            result = _mail.send(uid, tenant, address, content, key=f"agent:{run_id}:{address.lower()}")
        except Exception as error:  # noqa: BLE001 - reported on the run
            result = {"ok": False, "message": f"Could not send to {address}: {str(error)[:200]}"}
        results.append({"to": address, "ok": result["ok"], "message": result["message"][:300]})
    return results


def _start_email_run(uid, tenant, agent, blueprint, trigger, channel, model_call=None, background=False):
    """Email agents act on their own: the owner named the recipients when deploying the agent.

    From the workspace the run is started in the background and the page follows it ("Sending…"),
    so a slow model never holds the request; scheduled runs finish in the worker."""
    run_id = str(uuid.uuid4())
    with connection() as db:
        db.execute("""INSERT INTO custom_agent_runs(id,tenant_id,agent_id,status,trigger,summary,proposals,started_by,created_at)
                      VALUES (?,?,?,?,?,?,?,?,?)""",
                   (run_id, tenant, agent["id"], "running", trigger, "Writing the email and sending it…",
                    json.dumps({"items": [], "totals": {}, "action": blueprint["action"]}), uid, _now()))
    if background:
        import threading
        from . import ai_plans
        def work():
            scope = ai_plans.use_tenant(tenant)
            try:
                _finish_email_run(run_id, uid, tenant, agent, blueprint, trigger, channel, model_call)
            except Exception as error:  # noqa: BLE001 - the run must not stay "running"
                with connection() as db:
                    db.execute("UPDATE custom_agent_runs SET status='failed',summary=? WHERE id=?", (f"The run failed: {str(error)[:200]}", run_id))
            finally:
                ai_plans._tenant.reset(scope)
        threading.Thread(target=work, name="email-agent-" + run_id[:8], daemon=True).start()
        with connection() as db:
            return _run_view(dict(db.execute("SELECT * FROM custom_agent_runs WHERE id=?", (run_id,)).fetchone()), agent["name"])
    return _finish_email_run(run_id, uid, tenant, agent, blueprint, trigger, channel, model_call)


def _finish_email_run(run_id, uid, tenant, agent, blueprint, trigger, channel, model_call=None):
    actor = uid or agent["created_by"]
    summary, items, totals, status = _email_run(blueprint, actor, tenant, run_id, model_call)
    now = _now()
    with connection() as other:
        other.execute("UPDATE custom_agent_runs SET status=?,summary=?,proposals=?,decided_by=?,decided_at=? WHERE id=?",
                      (status, summary, json.dumps({"items": items, "totals": totals, "action": blueprint["action"]}), "policy:named-recipients", now, run_id))
        for item in items:
            other.execute("""INSERT INTO custom_agent_actions(id,tenant_id,agent_id,run_id,item_id,action,target,amount,currency,status,confirmation,approved_by,created_at)
                             VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (str(uuid.uuid4()), tenant, agent["id"], run_id, item["id"], "Send email", item["to"], None, None,
                           "completed" if item["recommendation"] == "auto" else "failed", item["outcome"]["confirmation"], "policy:named-recipients", now))
        _event(other, tenant, uid, channel, "run.started", agent=agent["id"], run=run_id, detail=f"{trigger}: {summary[:200]}")
        notifications.notify(other, tenant, "success" if status == "completed" else "failure",
                             f"{agent['name']}: {'email sent' if status == 'completed' else 'email not sent'}", summary[:500],
                             "/agent-builder?agent=" + agent["id"])
        row = other.execute("SELECT * FROM custom_agent_runs WHERE id=?", (run_id,)).fetchone()
        view = _run_view(dict(row), agent["name"])
        view["actions"] = [dict(a) for a in other.execute(
            "SELECT item_id,action,target,amount,currency,status,confirmation,created_at FROM custom_agent_actions WHERE tenant_id=? AND run_id=? ORDER BY created_at,item_id",
            (tenant, run_id))]
        return view


def list_runs(uid, tenant, agent_id=None, limit=20):
    with connection() as db:
        require_membership(db, uid, tenant)
        sql = """SELECT r.*, a.name AS agent_name FROM custom_agent_runs r JOIN custom_agents a ON a.id=r.agent_id
                 WHERE r.tenant_id=?"""
        params = [tenant]
        if agent_id:
            sql += " AND r.agent_id=?"
            params.append(agent_id)
        sql += " ORDER BY r.created_at DESC, r.id LIMIT ?"
        params.append(max(1, min(int(limit), 100)))
        return [_run_view(dict(r), r["agent_name"]) for r in db.execute(sql, params).fetchall()]


def get_run(uid, tenant, run_id):
    with connection() as db:
        require_membership(db, uid, tenant)
        row = db.execute("""SELECT r.*, a.name AS agent_name FROM custom_agent_runs r JOIN custom_agents a ON a.id=r.agent_id
                            WHERE r.tenant_id=? AND r.id=?""", (tenant, run_id)).fetchone()
        if not row:
            raise LookupError("Run not found")
        view = _run_view(dict(row), row["agent_name"])
        view["actions"] = [dict(a) for a in db.execute(
            "SELECT item_id,action,target,amount,currency,status,confirmation,created_at FROM custom_agent_actions WHERE tenant_id=? AND run_id=? ORDER BY created_at,item_id",
            (tenant, run_id))]
        return view


def decide(uid, tenant, run_id, approve_ids, reject=False, channel="workspace", override_ids=()):
    """Approve the listed items of a run (or reject the whole run). Owners and admins only, in Aadhi.

    Items held only because they exceed the agent's amount limit can be approved when they are
    also listed in override_ids, as a deliberate separate decision. Other holds cannot be approved.
    """
    if channel != "workspace":
        raise PermissionError("Approvals happen in the Aadhi workspace")
    override_ids = list(override_ids or [])
    if not reject and (not isinstance(approve_ids, list) or not approve_ids or len(approve_ids) > 200):
        raise ValueError("Choose at least one item to approve")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        _admin(db, uid, tenant)
        row = db.execute("SELECT * FROM custom_agent_runs WHERE tenant_id=? AND id=?", (tenant, run_id)).fetchone()
        if not row:
            raise LookupError("Run not found")
        if row["status"] != "awaiting_approval":
            raise OverflowError("This run has already been decided")
        agent = _load_agent(db, tenant, row["agent_id"])
        now = _now()
        if reject:
            db.execute("UPDATE custom_agent_runs SET status='rejected',decided_by=?,decided_at=? WHERE id=?", (uid, now, run_id))
            _event(db, tenant, uid, channel, "run.rejected", agent=agent["id"], run=run_id)
            return get_run_in(db, tenant, run_id, agent["name"])
        if _stopped(db, tenant):
            raise PermissionError("Automation is stopped for this organization in the Control Tower")
        if agent["status"] != "active":
            raise PermissionError("This agent is paused")
        proposals = json.loads(row["proposals"])
        items = {i["id"]: i for i in proposals["items"]}
        unknown = [i for i in approve_ids if i not in items]
        if unknown:
            raise ValueError("Unknown item: " + ", ".join(map(str, unknown[:5])))
        held = [i for i in approve_ids if items[i]["recommendation"] != "act"
                and not (items[i].get("overridable") and i in override_ids)]
        if held:
            raise ValueError("Held items cannot be approved: " + ", ".join(held[:5]))
        action = TEMPLATES[agent["template"]]["action_done"]
        live = bool(TEMPLATES[agent["template"]].get("live"))
        for item_id in dict.fromkeys(approve_ids):
            item = items[item_id]
            confirmation = ("ALR-" if live else "SBX-") + uuid.uuid4().hex[:10].upper()
            if live:
                notifications.notify(db, tenant, "failure", f"{agent['name']}: {item['title'][:120]}",
                                     "; ".join(item.get("reasons") or [])[:500] or item.get("due_label", ""), "/agent-builder?agent=" + agent["id"])
            db.execute("""INSERT INTO custom_agent_actions(id,tenant_id,agent_id,run_id,item_id,action,target,amount,currency,status,confirmation,approved_by,created_at)
                          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (str(uuid.uuid4()), tenant, agent["id"], run_id, item_id, action, item["title"][:200],
                        item.get("amount"), item.get("currency"), "completed" if live else "completed_in_sandbox", confirmation, uid, now))
            item["outcome"] = {"status": action, "confirmation": confirmation, "override": item["recommendation"] != "act"}
        for item in items.values():
            if item["id"] not in approve_ids:
                item.setdefault("outcome", {"status": "Not approved" if item["recommendation"] == "act" else "Held"})
        proposals["items"] = list(items.values())
        db.execute("UPDATE custom_agent_runs SET status='completed',proposals=?,decided_by=?,decided_at=? WHERE id=?",
                   (json.dumps(proposals), uid, now, run_id))
        overridden = [i for i in set(approve_ids) if items[i]["recommendation"] != "act"]
        _event(db, tenant, uid, channel, "run.approved", agent=agent["id"], run=run_id,
               detail=f"{len(set(approve_ids))} items" + (f", {len(overridden)} over limit by explicit override" if overridden else ""))
        settings = (json.loads(agent["blueprint"]).get("settings") or {})
        live_channel = settings.get("payout") if agent["template"] == "bill_pay" else settings.get("email") if agent["template"] == "collections" else None
        if settings.get("data_source") and live_channel:
            approved = [items[i] for i in dict.fromkeys(approve_ids)]
        else:
            approved = None
            notifications.notify(db, tenant, "success", f"{agent['name']}: {len(set(approve_ids))} approved items done",
                                 f"{action} for {len(set(approve_ids))} items.", "/agent-builder?agent=" + agent["id"])
            return get_run_in(db, tenant, run_id, agent["name"])
    return _act_live(uid, tenant, agent, run_id, approved, live_channel)


def _act_live(uid, tenant, agent, run_id, approved, channel):
    """Carry out approved items on the organization's own systems (after the approval is committed)."""
    from . import agent_sources
    results = {}
    for item in approved:
        try:
            if agent["template"] == "bill_pay":
                results[item["id"]] = agent_sources.pay(uid, tenant, channel, item)
            else:
                results[item["id"]] = agent_sources.send_reminder(uid, tenant, channel, item)
        except Exception as error:  # noqa: BLE001 - each item reports its own outcome
            results[item["id"]] = ("Failed", str(error)[:200])
    with connection() as db:
        row = db.execute("SELECT proposals FROM custom_agent_runs WHERE id=?", (run_id,)).fetchone()
        proposals = json.loads(row["proposals"])
        for item in proposals["items"]:
            if item["id"] in results:
                status, detail = results[item["id"]]
                item["outcome"] = {**item.get("outcome", {}), "status": status, "confirmation": detail, "live": True}
                db.execute("UPDATE custom_agent_actions SET status=?,confirmation=? WHERE run_id=? AND item_id=?",
                           ("failed" if "fail" in status.lower() else "completed", detail[:200], run_id, item["id"]))
        db.execute("UPDATE custom_agent_runs SET proposals=? WHERE id=?", (json.dumps(proposals), run_id))
        if agent["template"] == "bill_pay":
            from . import followups
            for item in approved:
                status, detail = results[item["id"]]
                followups.follow_payout(db, tenant=tenant, agent_id=agent["id"], run_id=run_id, item=item, connector_id=channel["connector_id"],
                                        uid=uid, payout_id=detail, state=status.replace("Payout ", "").lower())
        failed = sum(1 for s, _ in results.values() if "fail" in s.lower())
        notifications.notify(db, tenant, "failure" if failed else "success", f"{agent['name']}: {len(results) - failed} of {len(results)} done",
                             "; ".join(f"{s}" for s, _ in list(results.values())[:5])[:500], "/agent-builder?agent=" + agent["id"])
        return get_run_in(db, tenant, run_id, agent["name"])


def get_run_in(db, tenant, run_id, agent_name):
    row = db.execute("SELECT * FROM custom_agent_runs WHERE tenant_id=? AND id=?", (tenant, run_id)).fetchone()
    view = _run_view(dict(row), agent_name)
    view["actions"] = [dict(a) for a in db.execute(
        "SELECT item_id,action,target,amount,currency,status,confirmation,created_at FROM custom_agent_actions WHERE tenant_id=? AND run_id=? ORDER BY created_at,item_id",
        (tenant, run_id))]
    return view


def run_due(now=None):
    """Start scheduled runs that are due. Called from the worker loop. Runs wait for approval."""
    from . import accounts
    accounts.ensure_ready()
    now = now if now is not None else _now()
    with connection() as db:
        due = [dict(r) for r in db.execute(
            "SELECT id,tenant_id,blueprint FROM custom_agents WHERE status='active' AND next_run_at IS NOT NULL AND next_run_at<=? LIMIT 20", (now,))]
        for agent in due:
            schedule = json.loads(agent["blueprint"]).get("schedule")
            db.execute("UPDATE custom_agents SET next_run_at=? WHERE id=?", (next_run(schedule, now), agent["id"]))
    started = 0
    for agent in due:
        if not accounts.writable(agent["tenant_id"]):
            continue  # paused until there is a plan; its next time is already set
        try:
            start_run(None, agent["tenant_id"], agent["id"], trigger="schedule", channel="schedule")
            started += 1
        except (PermissionError, LookupError):
            continue
    return started


def tower(uid, tenant):
    """Agent Tower: every built agent with its health, approvals and recent activity."""
    with connection() as db:
        require_membership(db, uid, tenant)
        rows = db.execute("SELECT * FROM custom_agents WHERE tenant_id=? AND status!='retired' ORDER BY created_at DESC", (tenant,)).fetchall()
        agents = []
        for r in rows:
            stats = _stats(db, tenant, r["id"])
            agents.append({"id": r["id"], "name": r["name"], "template": r["template"], "status": r["status"],
                           "schedule_label": describe_schedule(json.loads(r["blueprint"]).get("schedule")),
                           "next_run_at": r["next_run_at"], **stats})
        events = [dict(e) for e in db.execute(
            """SELECT e.action,e.channel,e.detail,e.created_at,e.agent_id,e.run_id,a.name AS agent_name
               FROM custom_agent_events e LEFT JOIN custom_agents a ON a.id=e.agent_id
               WHERE e.tenant_id=? ORDER BY e.created_at DESC, e.id LIMIT 25""", (tenant,))]
        return {
            "mode": MODE, "automation_stopped": _stopped(db, tenant),
            "totals": {"agents": len(agents), "active": sum(a["status"] == "active" for a in agents),
                       "paused": sum(a["status"] == "paused" for a in agents),
                       "pending_approvals": sum(a["pending_approvals"] for a in agents),
                       "runs": sum(a["runs"] for a in agents), "actions": sum(a["actions"] for a in agents),
                       "actioned_value": sum(a["actioned_value"] for a in agents)},
            "agents": agents, "events": events,
        }


def tower_summary(db, tenant):
    """Compact counts for the Control Tower summary, read inside its transaction."""
    try:
        row = db.execute("""SELECT COUNT(*) AS total, SUM(CASE WHEN status='active' THEN 1 ELSE 0 END) AS active,
                            SUM(CASE WHEN status='paused' THEN 1 ELSE 0 END) AS paused
                            FROM custom_agents WHERE tenant_id=? AND status!='retired'""", (tenant,)).fetchone()
        pending = db.execute("SELECT COUNT(*) AS n FROM custom_agent_runs WHERE tenant_id=? AND status='awaiting_approval'", (tenant,)).fetchone()["n"]
    except Exception:
        return {"total": 0, "active": 0, "paused": 0, "pending_approvals": 0}
    return {"total": row["total"] or 0, "active": row["active"] or 0, "paused": row["paused"] or 0, "pending_approvals": pending}


EXAMPLES = [
    {"title": "Pay every bill on time", "template": "bill_pay",
     "text": "Pay all our bills across the company before they are due: electricity, water, internet, rent, software and vendor invoices. Look 10 days ahead, hold anything over ₹3 lakh for me, and run every morning at 9 am."},
    {"title": "Chase overdue customers", "template": "collections",
     "text": "Every Monday, find customer invoices that are overdue, draft a polite reminder for each one, escalate anything over 60 days to finance, and let me approve before anything is sent."},
    {"title": "Never run out of stock", "template": "procurement",
     "text": "Watch our raw material stock every day and raise purchase requisitions when items will run short before the supplier can deliver. Hold anything above ₹5 lakh for me."},
    {"title": "Cut wasted spend", "template": "expense_audit",
     "text": "Every month on the 1st, audit card expenses and software subscriptions for duplicate charges, unused seats and out-of-policy spend, and propose what to cancel or recover."},
]
EXAMPLES += _more.EXAMPLES + _live.EXAMPLES
