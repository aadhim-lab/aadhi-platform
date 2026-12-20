"""Live data for agent requests, so an agent's result is real data and never a how-to or invented figures.

One place answers "what does this request need from the outside world?" for every kind of agent:
Agent Builder email agents and custom agents, Tasks & schedules ("Let AI choose") and fetch-and-email.

- weather: Open-Meteo (no key)
- exchange rates: ECB reference rates through Frankfurter (no key)
- website status: a live HTTPS check of the addresses named
- news and headlines: Google News RSS for the topic
- records: a list page or list operation of a connected system (ERP, CRM, any web app) that matches the request

Each returns the same content shape as an email: {subject, title, paragraphs, table, source}, plus
"alert" (False when a conditional request such as "email me if the site is down" has nothing to report).
Live sources that fail raise, so a run reports the failure instead of sending made-up numbers.
"""
import html
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

_log = logging.getLogger("aadhi.live_sources")
IST = timezone(timedelta(hours=5, minutes=30))

FX = re.compile(r"\b(exchange rates?|forex|fx rates?|currency rates?|currency exchange|conversion rates?|dollar rate|euro rate|rupee rate|"
                r"(?:usd|eur|gbp|aed|dollar|euro|pound|dirham)\s+(?:to|vs|against)\s+(?:inr|rupees?))\b", re.I)
PAIR = re.compile(r"\b([A-Z]{3})\s*(?:to|/|-|vs\.?|versus|against|in)\s*([A-Z]{3})\b")
WEBSITE_WORDS = re.compile(r"\b(up|down|uptime|downtime|status|online|offline|reachable|unreachable|available|availability|"
                           r"monitor|monitoring|check|working|health|healthy|slow|outage|loads?|responding)\b", re.I)
NEWS = re.compile(r"\b(news|headlines?|top stories|latest articles|press coverage)\b", re.I)
CONDITIONAL = re.compile(r"\b(if|when|whenever|only if|in case)\b(?:[^.\n]|\.(?=\S)){0,80}?\b(down|fails?|failing|slow|errors?|wrong|unreachable|offline|"
                         r"breaks?|changes?|changed|moves?|crosses|above|below|drops?|rises?|problems?|issues?)\b", re.I)
FETCH_WORDS = re.compile(r"\b(fetch|get|list|show|pull|export|retrieve|read|send|e-?mail|mail|share|forward)\b", re.I)
SYSTEM_WORDS = re.compile(r"\b(erp|crm|system|database|records?|inventory|stock levels?|from our|in our)\b", re.I)
_NEWS_STOP = re.compile(r"(?i)\b(send|sends|email|e-mail|mail|share|forward|deliver|notify|daily|weekly|every\s+\w+|each\s+\w+|morning|evening|"
                        r"today'?s?|latest|top|the|a|an|me|us|to|with|on|of|about|for|and|news|headlines?|stories|articles|please|kindly|"
                        r"now|create|build|make|agent|that|which|by|via|from|in|summari[sz]e|summary|blogs?|websites?|sites?|sources?|industry|at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?|\d+)\b")


def _today():
    return datetime.now(IST)


def kind(text):
    """The live source a request needs, if any: weather, fx, website, news (records need the organization; see records())."""
    from . import email_delivery
    from .agent_live import CURRENCIES, _urls
    plain = email_delivery.EMAIL.sub(" ", text or "")
    if email_delivery.WEATHER.search(plain):
        return "weather"
    pair = PAIR.search(plain.upper())
    codes = set(re.findall(r"\b[A-Z]{3}\b", plain.upper())) & set(CURRENCIES)
    if FX.search(plain) or (codes and re.search(r"\brates?\b", plain, re.I)) or (pair and pair.group(1) in CURRENCIES and pair.group(2) in CURRENCIES and pair.group(1) != pair.group(2)):
        return "fx"
    if _urls(plain) and WEBSITE_WORDS.search(plain):
        return "website"
    if NEWS.search(plain):
        return "news"
    return None


def conditional(text):
    """'Email me if the site is down' only sends when there is something to report."""
    from . import email_delivery
    return bool(CONDITIONAL.search(email_delivery.EMAIL.sub(" ", text or "")))


# ---------------------------------------------------------------- sources

def fx(text, request=None):
    from .agent_live import design_settings, fx_watch_run
    settings, _ = design_settings("fx_watch", text)
    summary, items, totals = fx_watch_run(settings, _today().date(), request)
    if not items:
        raise RuntimeError(summary)
    base = settings["base"]
    rows = [{"Currency": i["id"][3:6], f"Rate in {base}": f"{i['rate']:,.4f}", "Previous": f"{i['previous_rate']:,.4f}",
             "Change %": f"{i['change_percent']:+.2f}"} for i in items]
    moved = [i for i in items if i["recommendation"] == "act"]
    pegged = [i["id"][3:6] for i in items if "peg" in i.get("source", "")]
    paragraphs = [summary, f"Reference rates published on {totals.get('as_of')}, compared with {totals.get('previous')}."]
    if pegged:
        from .agent_live import USD_PEGS
        paragraphs.append("The ECB does not publish " + ", ".join(pegged) + "; " + ", ".join(f"{c} is worked out from its official US dollar peg "
                          f"({USD_PEGS[c]} per USD)" for c in pegged if c in USD_PEGS) + ".")
    return {"subject": f"Exchange rates against {base}, {_today().strftime('%d %b %Y')}", "title": f"Exchange rates against {base}",
            "paragraphs": paragraphs, "table": rows,
            "source": "ECB reference rates (Frankfurter)" + (", with dollar pegs" if pegged else ""), "alert": bool(moved)}


def website(text, request=None):
    from .agent_live import design_settings, web_monitor_run
    settings, _ = design_settings("web_monitor", text)
    summary, items, _ = web_monitor_run(settings, _today().date(), None, request)
    rows = [{"Address": i["title"], "Status": "Needs attention" if i["recommendation"] == "act" else "Healthy",
             "HTTP": i.get("http_status") or "—", "Response": i["due_label"], "Details": "; ".join(i["reasons"] or i["checks"])[:200]}
            for i in items]
    bad = [i for i in items if i["recommendation"] == "act"]
    return {"subject": (f"Website alert: {len(bad)} of {len(items)} need attention" if bad else f"Websites healthy: {len(items)} checked") +
                       f", {_today().strftime('%d %b %Y %H:%M')} IST",
            "title": "Website check", "paragraphs": [summary], "table": rows, "source": "Live HTTPS check", "alert": bool(bad)}


def news_topic(text):
    """What the news is about: the words right before "news"/"headlines" ("top tech news" -> "tech"), else what is left."""
    from . import email_delivery
    plain = email_delivery.EMAIL.sub(" ", text or "")
    near = re.search(r"((?:[\w&-]+\s+){0,3})(?:news|headlines?|top stories)\b", plain, re.I)
    if near:
        words = " ".join(_NEWS_STOP.sub(" ", near.group(1)).split()).strip(" .,:;-")
        if words:
            return words[:80]
    about = re.search(r"(?:news|headlines?)\s+(?:about|on|for|regarding|from)\s+([\w&\- ]{3,60})", plain, re.I)
    if about:
        words = " ".join(_NEWS_STOP.sub(" ", about.group(1)).split()).strip(" .,:;-")
        if words:
            return words[:80]
    words = " ".join(_NEWS_STOP.sub(" ", email_delivery.EMAIL.sub(" ", text or "")).split()).strip(" .,:;-")
    return words[:80] or "India business"


def news(text, request=None, limit=10):
    from . import connector_http
    request = request or connector_http.request
    subject = news_topic(text)
    url = "https://news.google.com/rss/search?hl=en-IN&gl=IN&ceid=IN:en&q=" + quote(subject + " when:2d")
    status, _, body = request("GET", url, headers={"Accept": "application/rss+xml, application/xml", "User-Agent": "AadhiAgent/1.0 (+https://aadhi.io)"},
                              timeout=15)
    if status != 200:
        raise RuntimeError(f"the news service answered HTTP {status}")
    root = ET.fromstring(body)
    rows = []
    for item in root.iter("item"):
        title = html.unescape(item.findtext("title") or "").strip()
        source = (item.findtext("source") or "").strip()
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3]
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "").astimezone(IST).strftime("%d %b, %H:%M")
        except (TypeError, ValueError):
            published = ""
        rows.append({"Headline": title[:200], "Source": source[:60], "Published (IST)": published, "Link": (item.findtext("link") or "")[:400]})
        if len(rows) >= limit:
            break
    if not rows:
        raise RuntimeError(f"no recent news was found for '{subject}'")
    return {"subject": f"{subject[:1].upper() + subject[1:]}: top {len(rows)} headlines, {_today().strftime('%d %b %Y')}",
            "title": f"Latest news: {subject}", "paragraphs": [f"The {len(rows)} most recent headlines for “{subject}” from the last two days."],
            "table": rows, "source": "Google News", "alert": True}


def records(uid, tenant, text):
    """Rows from the connected system's list that the request names ("products", "customers"...), or None."""
    if not uid or not tenant:
        return None
    from . import agent_actions, email_delivery
    plain = email_delivery.EMAIL.sub(" ", text or "")
    if not (FETCH_WORDS.search(plain) or SYSTEM_WORDS.search(plain)):
        return None  # "send birthday wishes to ..." is written, not read from a system
    try:
        available = agent_actions.targets(uid, tenant)
    except Exception:  # noqa: BLE001 - no connected systems for this person
        return None
    target = _named_target(text, available) or agent_actions._best_read(text, {"connector_id": None}, available)
    if not target:
        return None
    rows = agent_actions.read_rows(uid, tenant, target)
    content = email_delivery.records_email(target, rows)
    content["alert"] = True
    content["target"] = {k: target[k] for k in ("connector_id", "connector", "tool", "title")}
    return content


NAME_STOP = {"the", "our", "app", "api", "apis", "mcp", "server", "custom", "system", "systems", "service", "tool", "tools", "data", "rest", "connector"}
OWN_SYSTEM = re.compile(r"\b(?:from|in|out of)\s+(?:our|my|the)\s+(?:[\w-]+\s+){0,2}(?:system|application|app|database|erp|crm|helpdesk|help desk|"
                        r"portal|tool|software)\b|\bconnected (?:system|application|app)\b", re.I)


def _named_target(text, available):
    """A list in the connected system the request names ("list the DeskFlow records"), when it has one."""
    from . import agent_actions
    words = set(re.findall(r"[a-z0-9]+", (text or "").lower()))
    for connector_id in dict.fromkeys(t["connector_id"] for t in available):
        name = next(t["connector"] for t in available if t["connector_id"] == connector_id)
        tokens = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if len(w) >= 3 and w not in NAME_STOP]
        if not tokens or not any(w in words for w in tokens):
            continue
        own = [t for t in available if t["connector_id"] == connector_id and t["access"] == "read" and t["enabled"]]
        found = agent_actions._best_read(text, {"connector_id": connector_id}, own) or (own[0] if len(own) == 1 else None)
        if found:
            return found
    return None


def needs_records(text):
    """The request asks for data held in the organization's own systems ("list ... from our system")."""
    from . import email_delivery
    plain = email_delivery.EMAIL.sub(" ", text or "")
    return bool(FETCH_WORDS.search(plain) and OWN_SYSTEM.search(plain))


def catalogue(uid, tenant, limit=40):
    """Products (or items, services) from a connected system, so promotions feature what the business really sells."""
    if not uid or not tenant:
        return None
    from . import agent_actions
    try:
        available = agent_actions.targets(uid, tenant)
        target = agent_actions._best_read("products product items catalog catalogue", {"connector_id": None}, available)
        if not target:
            return None
        rows = agent_actions.read_rows(uid, tenant, target)
    except Exception:  # noqa: BLE001 - the email is still written without the catalogue
        _log.info("Could not read the product catalogue for offers", exc_info=True)
        return None
    return rows[:limit] or None


def fetch(text, uid=None, tenant=None, settings=None, request=None):
    """Live content for the request, or None when it needs no live data (the model writes it)."""
    from . import email_delivery
    found = kind(text)
    if found == "weather":
        return {**email_delivery.weather(text, settings, request), "alert": True}
    if found == "fx":
        return fx(text, request)
    if found == "website":
        return website(text, request)
    rows = records(uid, tenant, text)
    if rows:
        return rows
    if found == "news":
        return news(text, request)
    return None


def markdown(content):
    """The same content as Markdown, for task results and agent run previews."""
    parts = [f"## {content['title']}"] + [str(p) for p in content.get("paragraphs") or []]
    table = content.get("table") or []
    if table:
        columns = list(dict.fromkeys(k for r in table for k in r))
        parts.append("\n".join(["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)] +
                               ["| " + " | ".join(str(r.get(c, "")).replace("|", "/").replace("\n", " ") for c in columns) + " |" for r in table[:100]]))
    parts.append(f"_Source: {content.get('source', 'live data')}, {_today().strftime('%d %b %Y, %H:%M')} IST._")
    return "\n\n".join(parts)
