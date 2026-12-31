"""Agents that actually send email: "send daily offers to a@b.com", "weather to x@y.com every morning".

Used by the Agent Builder (email agents), Agents in your systems (read a list and mail it to
someone) and Tasks & schedules (a task whose result is an email). One place decides:

- who it goes to: only addresses typed in the request (never addresses invented by a model);
- what it says: live data when the request names a live source (weather), otherwise the
  organization's model writes the content, with a rules-based fallback;
- how it leaves: the organization's own email connection (SMTP mailbox, Resend, Brevo,
  SendGrid, Microsoft 365) when one is enabled, else Aadhi's own mail server, else the
  sandbox outbox, which is reported as "not sent" so nobody is misled;
- that it is sent once: every delivery has a key, so a retried task step does not send twice.

Platform mail has a per-organization daily cap (AADHI_AGENT_MAIL_DAILY, default 200).
"""
import contextvars
import html
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from .storage import connection

_log = logging.getLogger("aadhi.email_delivery")
IST = timezone(timedelta(hours=5, minutes=30))
EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}(?![\w-])")
SEND_INTENT = re.compile(r"\b(e-?mails?|e-?mailed|mail|mails|send|sends|sent|deliver|notify|alert|forward|share|receive|receives|get|gets|cc)\b", re.I)
# "Email me the weather", "send it to my inbox": the person asking is the recipient.
SELF = re.compile(r"\b(e-?mail|mail)\s+(?:it\s+|this\s+|them\s+|that\s+)?(?:to\s+)?me\b|\b(?:send|forward|deliver|share)\b[^.]{0,80}\b(?:to\s+)?me\b[^.]{0,40}\b(?:by|via|over|on|through)\s+e-?mail\b|"
                  r"\b(?:to|in|into|on)\s+my\s+(?:e-?mail|inbox|mailbox|mail)\b|\b(?:send|forward|deliver)\s+me\b[^.]{0,80}\be-?mails?\b", re.I)
WEATHER = re.compile(r"\b(weather|forecast|temperature|rain|humidity|climate)\b", re.I)
OFFERS = re.compile(r"\b(offers?|promotions?|promotional|promo|deals?|discounts?|coupons?|sale|campaign|newsletter)\b", re.I)
MAX_RECIPIENTS = 10
DEFAULT_CITY = "Chennai"
CITY_ALIASES = {"bangalore": "Bengaluru", "bombay": "Mumbai", "madras": "Chennai", "calcutta": "Kolkata", "trivandrum": "Thiruvananthapuram",
                "pondicherry": "Puducherry", "gurgaon": "Gurugram", "baroda": "Vadodara", "cochin": "Kochi", "mysore": "Mysuru"}

# The task step being executed (set by the task runner): {"run": queue id, "uid": approving user, "job": description}.
current_run = contextvars.ContextVar("aadhi_current_run", default=None)


def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS agent_deliveries (
            key TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            recipient TEXT NOT NULL,
            subject TEXT NOT NULL,
            via TEXT NOT NULL,
            status TEXT NOT NULL,
            detail TEXT,
            created_at BIGINT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS agent_deliveries_tenant ON agent_deliveries(tenant_id, created_at)")


# ---------------------------------------------------------------- reading the request

def recipients(text):
    found, seen = [], set()
    for match in EMAIL.findall(text or ""):
        address = match.strip(".")
        if address.lower() not in seen:
            seen.add(address.lower())
            found.append(address)
    return found[:MAX_RECIPIENTS]


def wants_email(text):
    """True when the request asks for something to be emailed to an address it names."""
    return bool(recipients(text)) and bool(SEND_INTENT.search(EMAIL.sub(" ", text or "")))


def wants_self(text):
    """True when the request asks for an email to the person asking ("email me the weather")."""
    return bool(SELF.search(EMAIL.sub(" ", text or "")))


def wants_any(text):
    return wants_email(text) or wants_self(text)


def email_of(uid):
    if not uid:
        return None
    try:
        with connection() as db:
            row = db.execute("SELECT email FROM users WHERE id=?", (uid,)).fetchone()
            return row["email"] if row and EMAIL.fullmatch(row["email"] or "") else None
    except Exception:  # noqa: BLE001
        return None


def addresses(text, uid=None):
    """Who the request goes to: the addresses typed, plus the person asking when they said "email me"."""
    found = recipients(text)
    me = email_of(uid) if wants_self(text) else None
    if me and me.lower() not in {a.lower() for a in found}:
        found.append(me)
    return found[:MAX_RECIPIENTS]


def kind_of(text):
    from . import live_sources
    plain = EMAIL.sub(" ", text or "")
    live = live_sources.kind(plain)
    if live:
        return live
    if OFFERS.search(plain):
        return "offers"
    return "general"


def topic(text):
    """The subject of the request without addresses, schedule and delivery words."""
    plain = EMAIL.sub(" ", text or "")
    plain = re.sub(r"(?i)\b(create|build|make|set ?up|an?|the|agent|automation|that|which|to|please|kindly|now|immediately|right away|"
                   r"send(?:s|ing)?|e-?mail(?:s|ed)?|mail|this|id|address|need|needs|daily|every\s+\w+|each\s+\w+|weekly|monthly|hourly|"
                   r"at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?|test|and|then|also|me|us|via|on)\b", " ", plain)
    plain = re.sub(r"[-–>:;,]+", " ", plain)
    words = " ".join(plain.split()).strip(" .")
    return (words[:1].upper() + words[1:])[:90] if words else "Update"


def city_of(text):
    plain = EMAIL.sub(" ", text or "")
    match = re.search(r"\b(?:in|for|at|of)\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)", plain)
    if match and match.group(1).lower() not in {"the", "our", "my", "india", "daily", "every"}:
        return match.group(1)
    return None


# ---------------------------------------------------------------- content

WEATHER_CODES = {0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog", 51: "Light drizzle",
                 53: "Drizzle", 55: "Heavy drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
                 71: "Light snow", 73: "Snow", 75: "Heavy snow", 80: "Rain showers", 81: "Rain showers", 82: "Violent rain showers",
                 95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with hail"}


def _get_json(url, request=None):
    from . import connector_http
    request = request or connector_http.request
    status, _, body = request("GET", url, headers={"Accept": "application/json", "User-Agent": "AadhiAgent/1.0 (+https://aadhi.io)"}, timeout=15)
    if status != 200:
        raise RuntimeError(f"the weather service answered HTTP {status}")
    return json.loads(body.decode())


def weather(text, settings=None, request=None):
    """Live weather from Open-Meteo (no key needed): current conditions and the next 3 days."""
    city = (settings or {}).get("city") or city_of(text) or DEFAULT_CITY
    lookup = CITY_ALIASES.get(city.strip().lower(), city)
    places = _get_json("https://geocoding-api.open-meteo.com/v1/search?count=10&language=en&format=json&name=" + quote(lookup), request)
    if not places.get("results"):
        raise ValueError(f"Could not find the place '{city}'")
    # The city itself, not a neighbourhood that shares its name ("Bangalore Town"): prefer capitals, then the largest place.
    rank = {"PPLC": 3, "PPLA": 2, "PPLA2": 1}
    place = max(places["results"], key=lambda p: (rank.get(p.get("feature_code"), 0), p.get("population") or 0))
    data = _get_json("https://api.open-meteo.com/v1/forecast?timezone=auto&forecast_days=3"
                     f"&latitude={place['latitude']}&longitude={place['longitude']}"
                     "&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,precipitation"
                     "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,sunrise,sunset", request)
    now, daily = data.get("current") or {}, data.get("daily") or {}
    name = ", ".join(x for x in (place.get("name"), place.get("admin1"), place.get("country")) if x)
    rows = []
    for i, day in enumerate(daily.get("time") or []):
        rows.append({"Date": datetime.fromisoformat(day).strftime("%a %d %b"),
                     "Conditions": WEATHER_CODES.get((daily.get("weather_code") or [None])[i], "—"),
                     "High °C": daily["temperature_2m_max"][i], "Low °C": daily["temperature_2m_min"][i],
                     "Rain chance %": (daily.get("precipitation_probability_max") or [None] * 3)[i],
                     "Rain mm": (daily.get("precipitation_sum") or [None] * 3)[i]})
    today = datetime.now(IST).strftime("%A, %d %B %Y")
    lines = [f"Weather for {name} on {today}.",
             f"Now: {WEATHER_CODES.get(now.get('weather_code'), 'Conditions unavailable')}, {now.get('temperature_2m')}°C "
             f"(feels like {now.get('apparent_temperature')}°C), humidity {now.get('relative_humidity_2m')}%, wind {now.get('wind_speed_10m')} km/h."]
    if daily.get("sunrise"):
        lines.append(f"Sunrise {daily['sunrise'][0][-5:]}, sunset {daily['sunset'][0][-5:]} (local time).")
    return {"subject": f"Daily weather: {place.get('name', city)}, {datetime.now(IST).strftime('%d %b %Y')}", "title": f"Weather for {name}",
            "paragraphs": lines, "table": rows, "source": "Open-Meteo live weather", "city": place.get("name", city)}


def _fast(messages, max_tokens):
    """A short email is a quick job: use the fastest configured model, with a time limit."""
    from . import ai_router
    from .ai_gateway import generate, _strip_fences
    if ai_router.cloud_configured():
        answer, _ = ai_router.complete(list(messages) + [{"role": "system", "content": "Respond with only valid JSON. No prose, no Markdown, no code fences."}],
                                       mode="auto", task="quick", max_tokens=max_tokens)
        if not answer.strip():
            raise ValueError("Invalid model response")
        return _strip_fences(answer.split("</think>")[-1])
    from .ai_plans import model_for
    return generate(messages, model_for(None), timeout=float(os.environ.get("AADHI_EMAIL_MODEL_TIMEOUT", "150")), json_output=True,
                    max_tokens=max_tokens, think=False).split("</think>")[-1]


def _model(messages, model_call=None, max_tokens=1500):
    from .application_factory import parse_json
    call = model_call or (lambda m: _fast(m, max_tokens))
    return parse_json(call(messages))


def _clean_text(value, limit):
    return html.unescape(re.sub(r"<[^>]+>", "", str(value))).replace("**", "").strip()[:limit]


def written(text, kind, data=None, model_call=None):
    """Content written by the organization's model for the request (offers, summaries, updates)."""
    brief = {"offers": "Write a short promotional email listing 6 current e-commerce offers. Each offer: product or category, the deal "
                       "(discount or price), and a short reason to buy. Group them in a list; add a short intro and a clear call to action. "
                       "When product records are given, feature those products with their real prices and do not invent discounts "
                       "the request does not state.",
             "general": "Write the email the request asks for, with the actual content (not instructions on how to produce it)."}[kind if kind in ("offers", "general") else "general"]
    system = ("You are an Aadhi agent that writes the email a business asked to be sent. " + brief +
              " Return only JSON {\"subject\": str, \"title\": str, \"paragraphs\": [str], \"table\": [object] | null}. Plain text in "
              "paragraphs (no Markdown, no HTML), each paragraph under 80 words, at most 10 paragraphs. Use table rows (objects with the "
              "same keys) for lists of items or records. Never write code, setup steps or say you cannot send email: the platform sends it. "
              "When records are given, use only those records and do not invent any. Never invent live figures (prices, exchange rates, "
              "stock levels, scores, news, statistics about named companies): when the request needs figures that are not in the records, "
              "write the email without them and say in one sentence that live figures were not available today.")
    payload = {"request": EMAIL.sub("the recipient", text), "today": datetime.now(IST).strftime("%A, %d %B %Y")}
    if data is not None:
        payload["records"] = data[:80]
    out = _model([{"role": "system", "content": system}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}], model_call)
    if not isinstance(out, dict) or not out.get("subject") or not isinstance(out.get("paragraphs"), list):
        raise ValueError("The model did not return an email")
    table = out.get("table") if isinstance(out.get("table"), list) else None
    table = [r for r in (table or []) if isinstance(r, dict)][:60] or None
    table = [{_clean_text(k, 60): _clean_text(v, 300) for k, v in r.items()} for r in table] if table else None
    return {"subject": _clean_text(out["subject"], 150), "title": _clean_text(out.get("title") or out["subject"], 150),
            "paragraphs": [_clean_text(p, 1200) for p in out["paragraphs"] if str(p).strip()][:12], "table": table, "source": "Aadhi AI"}


def fallback(text, kind, data=None):
    subject = topic(text)
    paragraphs = [f"Here is your {subject[:1].lower() + subject[1:]} for {datetime.now(IST).strftime('%A, %d %B %Y')}."]
    if kind == "offers":
        paragraphs.append("Today's highlights from our store are below. Reply to this email to know more or to place an order.")
    if data:
        paragraphs.append(f"{len(data)} records are listed below.")
    return {"subject": subject, "title": subject, "paragraphs": paragraphs, "table": (data or None) and data[:60], "source": "Aadhi rules (model unavailable)"}


def compose(text, settings=None, data=None, model_call=None, request=None, uid=None, tenant=None):
    """Subject, title, paragraphs and an optional table for the email the request describes."""
    settings = settings or {}
    kind = kind_of(text)
    if settings.get("message"):  # the owner wrote the content themselves
        return {"subject": settings.get("subject") or topic(text), "title": settings.get("subject") or topic(text),
                "paragraphs": [p for p in str(settings["message"]).split("\n\n") if p.strip()], "table": data, "source": "Your message"}
    if data is None:
        from . import live_sources
        live = live_sources.fetch(text, uid, tenant, settings, request)  # live sources raise rather than invent figures
        if live:
            return live
    if kind == "offers" and data is None:
        from . import live_sources
        data = live_sources.catalogue(uid, tenant)  # feature the products the business really sells
    content = None
    for attempt in range(2):  # one retry: a slow or malformed model answer should not turn into a template email
        try:
            content = written(text, kind, data, model_call)
            break
        except Exception:  # noqa: BLE001
            _log.info("Model could not write the email (attempt %s)", attempt + 1, exc_info=True)
    try:
        if content is None:
            raise ValueError("model unavailable")
        if data and not content.get("table") and kind != "offers":
            content["table"] = data[:60]
        return content
    except Exception:  # noqa: BLE001 - the email still goes out with the facts
        _log.info("Model unavailable for the email; using the rules-based content", exc_info=True)
        return fallback(text, kind, data)


def records_email(target, rows, limit=100):
    """Records read from a connected system, as an email. No model: it is instant and shows exactly what was read."""
    title = re.sub(r"(?i)^(manage|list of|all|view)\s+|\s+(list|report)$", "", target["title"]).strip() or target["title"]
    day = datetime.now(IST).strftime("%d %b %Y")
    shown = rows[:limit]
    paragraphs = [f"{len(rows)} {title.lower()} records read from {target['connector']} ({target['title']}) on {day}."]
    if len(rows) > len(shown):
        paragraphs.append(f"The first {len(shown)} are listed below.")
    return {"subject": f"{title}: {len(rows)} records from {target['connector']}, {day}", "title": f"{title} from {target['connector']}",
            "paragraphs": paragraphs, "table": shown, "source": target["connector"]}


def as_text(content):
    lines = list(content.get("paragraphs") or [])
    table = content.get("table") or []
    if table:
        columns = list(dict.fromkeys(k for r in table for k in r))
        lines.append("\n".join(" | ".join(str(r.get(c, "")) for c in columns) for r in [dict(zip(columns, columns))] + table))
    return "\n\n".join(lines)


# ---------------------------------------------------------------- delivery

def channel(uid, tenant):
    """How mail leaves: the organization's own provider, Aadhi mail, or the sandbox outbox."""
    from . import accounts, agent_actions, mailer
    try:
        own = [c for c in agent_actions.email_channels(uid, tenant) if c["enabled"]] if uid else []
    except Exception:  # noqa: BLE001 - fall back to platform mail
        own = []
    if own:
        return own[0]
    if mailer.configured() and not accounts.owner_confirmed(tenant):
        return {"connector": "Aadhi outbox (sandbox)", "tool": "outbox", "template": "outbox", "reason": "unconfirmed"}
    if mailer.configured():
        return {"connector": "Aadhi mail", "tool": "platform", "template": "platform"}
    return {"connector": "Aadhi outbox (sandbox)", "tool": "outbox", "template": "outbox"}


def platform():
    """Aadhi's own mailbox, for messages from Aadhi to the person."""
    return {"connector": "Aadhi mail", "tool": "platform", "template": "platform"}


def _daily_limit():
    try:
        return max(1, int(os.environ.get("AADHI_AGENT_MAIL_DAILY", "200")))
    except ValueError:
        return 200


def _sent_today(db, tenant):
    since = int(time.time() * 1000) - 86_400_000
    return db.execute("SELECT COUNT(*) AS n FROM agent_deliveries WHERE tenant_id=? AND via='platform' AND created_at>=? AND status='sent'",
                      (tenant, since)).fetchone()["n"]


def _org_name(tenant):
    try:
        with connection() as db:
            row = db.execute("SELECT name FROM tenants WHERE id=?", (tenant,)).fetchone()
            return row["name"] if row else "your organization"
    except Exception:  # noqa: BLE001
        return "your organization"


def send(uid, tenant, to, content, *, key=None, via=None):
    """Send one email. Returns {"ok", "status", "message", "via"}; never raises for delivery problems."""
    from . import agent_actions, mailer
    key = key or str(uuid.uuid4())
    via = via or channel(uid, tenant)
    subject = content["subject"]
    with connection() as db:
        done = db.execute("SELECT status,detail,via FROM agent_deliveries WHERE key=?", (key,)).fetchone()
        if done and done["status"] == "sent":
            return {"ok": True, "status": "sent", "message": f"Already sent to {to} in this run", "via": done["via"], "duplicate": True}
        if via["template"] == "platform" and _sent_today(db, tenant) >= _daily_limit():
            via = {"connector": "Aadhi outbox (sandbox)", "tool": "outbox", "template": "outbox", "reason": "daily limit"}
    template = via["template"]
    if template == "outbox":
        reason = "the daily email limit for Aadhi mail was reached" if via.get("reason") else "no email provider is connected and Aadhi mail is not set up"
        message = f"Not sent to {to}: {reason}. Connect Gmail, Zoho or any mailbox in Integrations."
        if via.get("reason") == "unconfirmed":
            message = f"Not sent to {to}: confirm your own email address first, with the link Aadhi sent you. Then run this again."
        result = {"ok": False, "status": "not_sent", "message": message, "via": "outbox"}
    elif template == "platform":
        tables = content.get("table")
        status = mailer.send(to, subject, content.get("title") or subject, [html.escape(p) for p in content.get("paragraphs") or []],
                             kind="agent", tenant=tenant, table=tables,
                             footer=f"Sent by an Aadhi agent on behalf of {_org_name(tenant)}. Replies to this email go to the Aadhi team.")
        ok = status == "sent"
        result = {"ok": ok, "status": "sent" if ok else "failed", "via": "platform",
                  "message": f"Sent to {to} via Aadhi mail" if ok else f"Could not send to {to}: the mail server refused it"}
    else:
        try:
            outcome = agent_actions._send_email(uid, tenant, via, {"to": to, "subject": subject, "body": as_text(content)})
            ok = not outcome.get("is_error")
            detail = (outcome.get("structured") or {}).get("message") if isinstance(outcome.get("structured"), dict) else None
            result = {"ok": ok, "status": "sent" if ok else "failed", "via": via.get("connector", "email"),
                      "message": f"Sent to {to} via {via.get('connector')}" if ok else f"Could not send to {to}: {detail or 'the provider refused it'}"}
        except Exception as error:  # noqa: BLE001 - reported on the run
            result = {"ok": False, "status": "failed", "via": via.get("connector", "email"), "message": f"Could not send to {to}: {str(error)[:200]}"}
    with connection() as db:
        db.execute("DELETE FROM agent_deliveries WHERE key=? AND status!='sent'", (key,))
        db.execute("INSERT INTO agent_deliveries(key,tenant_id,recipient,subject,via,status,detail,created_at) VALUES (?,?,?,?,?,?,?,?)",
                   (key, tenant, to, subject[:200], result["via"][:80] if template != "platform" else "platform", result["status"], result["message"][:300],
                    int(time.time() * 1000)))
    return result


def deliver(uid, tenant, text, *, settings=None, data=None, key_prefix=None, model_call=None, request=None, to=None):
    """Compose and send the email a request describes to every address it names.

    A conditional request ("email me if the site is down") sends nothing when there is nothing to report:
    the results then carry status "skipped"."""
    targets = to or addresses(text, uid)
    if not targets:
        raise ValueError("Name the email address to send to")
    content = compose(text, settings, data, model_call, request, uid, tenant)
    if content.get("alert") is False and _conditional(text):
        note = f"No email needed: {(content.get('paragraphs') or ['nothing to report'])[0]}"
        return content, [{"to": address, "ok": True, "status": "skipped", "message": note, "via": "none"} for address in targets]
    prefix = key_prefix or str(uuid.uuid4())
    results = [{"to": address, **send(uid, tenant, address, content, key=f"{prefix}:{address.lower()}")} for address in targets]
    return content, results


def _conditional(text):
    from . import live_sources
    return live_sources.conditional(text)


# ---------------------------------------------------------------- tasks

def task_step(task):
    """A task step whose request is "send ... to someone@example.com": do it, and report what was sent."""
    from .erp_agent import current_tenant
    tenant = current_tenant.get()
    run = current_run.get() or {}
    job = run.get("job") or ""
    request = job if wants_any(job) and set(map(str.lower, recipients(task))) <= set(map(str.lower, recipients(job))) else task
    if tenant is None:
        raise ValueError("Emails are sent from scheduled or approved runs only")
    content, results = deliver(run.get("uid"), tenant, request, key_prefix=f"task:{run.get('run') or uuid.uuid4()}")
    sent = [r for r in results if r["ok"]]
    lines = [f"**{'No email needed' if r.get('status') == 'skipped' else 'Sent' if r['ok'] else 'Not sent'}** to {r['to']}: {r['message']}" for r in results]
    preview = "\n\n".join(f"> {p}" for p in content.get("paragraphs") or [])
    table = content.get("table") or []
    if table:
        columns = list(dict.fromkeys(k for r in table for k in r))
        preview += "\n\n| " + " | ".join(columns) + " |\n|" + "---|" * len(columns) + "\n" + "\n".join(
            "| " + " | ".join(str(r.get(c, "")).replace("|", "/") for c in columns) + " |" for r in table[:30])
    skipped = all(r.get("status") == "skipped" for r in results)
    output = (f"## {'Nothing to report' if skipped else 'Email sent' if len(sent) == len(results) else 'Email not sent' if not sent else 'Email partly sent'}\n\n" + "\n".join(f"- {l}" for l in lines) +
              f"\n\n**Subject:** {content['subject']}  \n**Source:** {content.get('source', 'Aadhi')}\n\n{preview}")
    if not sent:
        raise ValueError(results[0]["message"])
    return {"output": output, "format": "markdown", "agent": "Email delivery", "delivered": results, "subject": content["subject"]}
