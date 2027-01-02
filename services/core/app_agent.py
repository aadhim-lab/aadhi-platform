"""Agents that work in one of the organization's connected applications, chosen from a list.

The owner picks the application (a web app with no API, an MCP server or an API connection) and
describes the jobs in plain words: "Add book, list overdue books, check active issues". Each run takes
the jobs one by one, reads the list in that application that fits, works out which records need attention
(overdue, still active) from the records themselves, and says for every job what was read and found.

A job that adds records takes them from the list the owner shared (a Google Sheet or an Excel file on
Drive): new rows are prepared and wait for approval, or go in straight away when the owner always allows
that work. Reminders are prepared as emails that wait for approval. Without a list, adding is reported as
needing a person: the agent must never make a record up.
"""
import hashlib
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone

_log = logging.getLogger("aadhi.app_agent")
IST = timezone(timedelta(hours=5, minutes=30))
TEMPLATES = ("custom", "email_report", "support_triage")
MAX_JOBS = 8
MAX_REMINDERS = 100
REMIND_AGAIN_DAYS = 3
MAX_ROWS = 50

LABELS = r"(?:Application|Each run|Flag or send|Runs)"
EACH_RUN = re.compile(rf"\bEach run\s*:\s*(.+?)(?=\s*\b{LABELS}\s*:|$)", re.I | re.S)
APPLICATION = re.compile(rf"\bApplication\s*:\s*(.+?)(?=\s*\b{LABELS}\s*:|\n|$)", re.I | re.S)
VERBS = r"(?:add|create|register|enter|insert|update|delete|remove|change|list|show|check|find|read|get|count|review|summari[sz]e|report|flag|remind|send|email)"
SPLIT = re.compile(rf"[,;\n•]+|\.(?:\s+|$)|\s+(?:and then|then)\s+|\s+and\s+(?={VERBS}\b)", re.I)
WRITE = re.compile(r"^(?:add|create|register|enter|insert|update|delete|remove|change)\b", re.I)
READ = re.compile(r"\b(?:list|show|check|find|read|get|count|review|summari[sz]e|report|remind|reminders?|overdue|pending|open|active)\b", re.I)
OUTCOME = re.compile(r"^(?:flag|send|e-?mail|alert|notify|tell)\b", re.I)
OVERDUE = re.compile(r"\bover[\s-]?dues?\b|\bpast (?:their |its |the )?due\b|\blate\b", re.I)
ACTIVE = re.compile(r"\b(?:active|open|pending|current|outstanding|unreturned|unresolved)\b", re.I)
REMIND = re.compile(r"\bremind", re.I)

DUE = re.compile(r"\bdue\b|\bdeadline\b|\breturn by\b|\bexpected return\b", re.I)
RETURNED = re.compile(r"^(?:returned|returned (?:on|at|date)|actual return(?: date)?|date returned|return date|closed (?:on|at|date)|completed (?:on|at|date))$", re.I)
STATUS = re.compile(r"\b(?:status|state)\b", re.I)
FINISHED = re.compile(r"\b(?:returned|closed|resolved|done|completed|cancell?ed|paid|settled|inactive)\b", re.I)
NOT_FINISHED = re.compile(r"\b(?:not|un|yet to be)[\s-]?(?:returned|closed|resolved|done|completed|paid|settled)\b", re.I)
EMPTY = {"", "-", "—", "n/a", "na", "null", "none", "no", "false", "0000-00-00"}
STOP = set("""the our your this that these those from with into each every daily day run runs please check checks list lists show find read
get count review report reports reminder reminders remind add create new register enter insert update delete remove change active open
pending current overdue over due late past their its and for all any are who which what when have has been system application app
manage management view records record data details sample company solution""".split())


# ---------------------------------------------------------------- choosing the application

def apps(connectors):
    """The connections that are applications to work in (not mailboxes, payment accounts, chat channels or other agents)."""
    from . import agent_live
    from .connector_catalogue import OUTSIDE
    other = {*agent_live.EMAIL, *agent_live.PAYMENTS, *agent_live.CHAT, *OUTSIDE}
    return [c for c in connectors if c.get("status") == "active" and c.get("template") not in other]


def suggest(text, connectors):
    """The connected application a request names, or the only one when it speaks of "our application"."""
    from .agent_builder import OWN_APP
    choices = apps(connectors)
    spoken = re.findall(r"[a-z0-9]+", (text or "").lower())
    words = set(spoken)
    for connector in choices:  # the full name first, so "Sample company" or "CRM" is found too
        name = " ".join(re.findall(r"[a-z0-9]+", connector["name"].lower()))
        if len(name) >= 3 and f" {name} " in f" {' '.join(spoken)} ":
            return connector
    for connector in choices:
        tokens = [w for w in re.findall(r"[a-z0-9]+", connector["name"].lower()) if len(w) >= 4 and w not in STOP]
        if tokens and all(w in words for w in tokens):
            return connector
    named = APPLICATION.search(text or "")
    if len(choices) == 1 and not named and OWN_APP.search(text or ""):
        return choices[0]
    return None


def app_for(uid, tenant, blueprint):
    """The application an agent works in: the one chosen for it, else the one its request names."""
    chosen = (blueprint.get("settings") or {}).get("app")
    if chosen is not None:
        return chosen if chosen.get("connector_id") else None
    if blueprint["template"] != "custom" or not uid or not tenant:
        return None
    from . import connectors, live_sources
    if live_sources.kind(blueprint["purpose"]):
        return None
    try:
        found = suggest(blueprint["purpose"], connectors.list_connectors(uid, tenant))
    except Exception:  # noqa: BLE001 - no connections for this person
        return None
    return {"connector_id": found["id"], "connector": found["name"]} if found else None


# ---------------------------------------------------------------- the jobs in a request

def jobs(text):
    """The separate jobs in a request, in order: "Each run: add book, list overdue books" is two jobs."""
    from .email_delivery import EMAIL
    plain = EMAIL.sub(" ", text or "")
    labelled = EACH_RUN.search(plain)
    parts = [re.sub(r"\s+", " ", p).strip(" .:-") for p in SPLIT.split(labelled.group(1) if labelled else plain)]
    joined = []
    for part in parts:  # "list overdue books and remind the members" is one job, not a list called "members"
        if joined and re.match(r"remind\b", part, re.I) and not WRITE.match(joined[-1]):
            joined[-1] += " and " + part
        else:
            joined.append(part)
    parts = [p for p in joined if len(p) >= 3 and not OUTCOME.match(p)]
    if not labelled:
        parts = [p for p in parts if WRITE.match(p) or READ.search(p)]
    return list(dict.fromkeys(parts))[:MAX_JOBS]


def _stem(word):
    return word[:-3] + "y" if word.endswith("ies") else word[:-1] if word.endswith("s") and not word.endswith("ss") else word


def _nouns(text):
    return {_stem(w) for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2 and w not in STOP}


def _like(a, b):
    """The same word in another form: "issue" and "issued"."""
    short, long = sorted((a, b), key=len)
    return short == long or (len(short) >= 4 and long.startswith(short[:max(4, len(short) - 1)]) and len(long) - len(short) <= 3)


def _pick(job, lists):
    """The list that fits a job, or None: titles count most, then the list's column names."""
    nouns = _nouns(job)
    best, score = None, 0
    for target in lists:
        title = _nouns(target["title"] + " " + target["tool"].replace("_", " "))
        columns = " ".join(str(c) for c in target.get("columns") or [])
        value = sum(3 for n in nouns if any(_like(n, t) for t in title)) + sum(1 for n in nouns if any(_like(n, c) for c in _nouns(columns)))
        if value and OVERDUE.search(job):
            value += 4 if OVERDUE.search(target["title"]) else 2 if DUE.search(columns.replace("_", " ")) else 0
        if value > score:
            best, score = target, value
    return best


# ---------------------------------------------------------------- what the records say

def _column(rows, pattern):
    return next((k for k in rows[0] if pattern.search(re.sub(r"[\s_\-]+", " ", str(k)).strip())), None)


def _blank(value):
    return value is None or str(value).strip().lower() in EMPTY


def _finished(row, status, returned):
    if status and not _blank(row.get(status)):
        text = str(row[status])
        return bool(FINISHED.search(text)) and not NOT_FINISHED.search(text)
    return bool(returned) and not _blank(row.get(returned))


def narrow(job, target, rows, today):
    """(rows that match the job, what they are called, a note) worked out from the records, never by the model."""
    from .agent_sources import day
    if not rows:
        return rows, "records", ""
    status, due, returned = _column(rows, STATUS), _column(rows, DUE), _column(rows, RETURNED)
    if returned == due:
        returned = None
    if OVERDUE.search(job):
        if OVERDUE.search(target["title"]):
            return rows, "overdue", ""
        if not due:
            return rows, "records", f"This list has no due date column, so Aadhi could not tell which are overdue. All {len(rows)} are shown."
        dates = [(row, day(str(row.get(due) or ""), None)) for row in rows]
        unclear = sum(1 for row, date in dates if date is None and not _finished(row, status, returned))
        late = [row for row, date in dates if date and date < today and not _finished(row, status, returned)]
        return late, "overdue", f"{unclear} had no readable due date, so check those yourself." if unclear else ""
    if ACTIVE.search(job):
        if not status and not returned:
            return rows, "records", f"This list does not show which are still active. All {len(rows)} are shown."
        return [row for row in rows if not _finished(row, status, returned)], "still active", ""
    return rows, "records", ""


def _table(rows):
    columns = list(dict.fromkeys(k for r in rows for k in r))[:8]
    clean = lambda v: ("Yes" if v else "No") if isinstance(v, bool) else str("" if v is None else v).replace("|", "/").replace("\n", " ")[:120]
    return "\n".join(["| " + " | ".join(clean(c).replace("_", " ") for c in columns) + " |", "|" + "---|" * len(columns)]
                     + ["| " + " | ".join(clean(r.get(c)) for c in columns) + " |" for r in rows])


def _item(n, job, state, did, draft="", source="", flagged=0):
    return {"id": f"JOB-{n}", "title": job[:1].upper() + job[1:], "subtitle": did, "category": "Job", "source": source, "amount": None,
            "currency": None, "due_date": None, "due_label": {"done": "Done", "needs_you": "Needs you", "failed": "Could not finish"}[state],
            "recommendation": "info", "reasons": [], "checks": [], "priority": "high" if flagged or state != "done" else "normal",
            "state": state, "flagged": flagged, "draft": draft[:20000]}


def _advice(purpose, app, items, model_call):
    from .ai_gateway import generate
    from .ai_plans import model_for
    call = model_call or (lambda messages: generate(messages, model_for(None), timeout=90, max_tokens=700))
    found = [{"job": i["title"], "state": i["due_label"], "found": i["subtitle"], "records": i["draft"][:3000]} for i in items]
    text = call([{"role": "system", "content": "You are an operations agent. From the job results given (read from the customer's own application), "
                  "tell a business user in 1-3 short sentences what needs their attention first and why. Use only the results given, keep every "
                  "count exactly as stated, never invent records, and do not claim that anything was changed or sent."},
                 {"role": "user", "content": json.dumps({"request": purpose, "application": app, "results": found}, ensure_ascii=False)}])
    return str(text).split("</think>")[-1].strip()[:1500]


# ---------------------------------------------------------------- work that changes something

def initialize():
    from .storage import connection
    with connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS agent_seen (
            agent_id TEXT NOT NULL,
            mark TEXT NOT NULL,
            seen_at BIGINT NOT NULL,
            PRIMARY KEY (agent_id, mark)
        )
        """)


def _mark(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _seen(agent_id, since=0):
    from .storage import connection
    with connection() as db:
        return {r["mark"] for r in db.execute("SELECT mark FROM agent_seen WHERE agent_id=? AND seen_at>=?", (agent_id, since)).fetchall()}


def _remember(agent_id, marks):
    from .storage import connection
    now = int(time.time())
    with connection() as db:
        for mark in marks:
            db.execute("INSERT INTO agent_seen(agent_id,mark,seen_at) VALUES (?,?,?) ON CONFLICT(agent_id,mark) DO UPDATE SET seen_at=excluded.seen_at",
                       (agent_id, mark, now))


def _add_new_rows(uid, tenant, agent_id, source, forms, n, job):
    """Prepare the rows of the owner's shared list that were not handled before."""
    from . import agent_actions, bulk_import
    name = source["connector"]
    form = next((f for f in forms if f["tool"] == source["tool"]), None)
    if form is None:
        return _item(n, job, "failed", f"“{source['tool_title']}” is no longer available in {name}. Test the connection, then choose the list again.")
    if not form["enabled"]:
        return _item(n, job, "needs_you", f"Agents are not allowed to use “{form['title']}” yet.",
                     f"Open [Give an agent work](/actions), choose “{form['title']}” and press Allow.", name)
    try:
        found = bulk_import.preview(form, {"url": source["url"]})
    except Exception as error:  # noqa: BLE001 - reported on the run
        return _item(n, job, "failed", f"Could not read your list: {str(error)[:250]}")
    seen, new, marks = _seen(agent_id), [], []
    for record in found["records"]:
        mark = _mark("row", source["connector_id"], source["tool"], record)
        if mark not in seen and mark not in marks:
            new.append(record)
            marks.append(mark)
    total = f"{found['total']} row{'s' if found['total'] != 1 else ''}"
    problems = "\n".join(f"- Row {p['row']}: {p['problem']}" for p in found["problems"][:20])
    problems = f"Rows to correct in your list:\n\n{problems}" if problems else ""
    already = 0
    if new:
        try:
            listed = agent_actions.list_for(uid, tenant, source["connector_id"], form["title"])
            rows = agent_actions.read_rows(uid, tenant, listed) if listed else []
            there = [agent_actions.is_listed(r, rows, form["required"]) for r in new]
            already = sum(there)
            _remember(agent_id, [m for m, is_there in zip(marks, there) if is_there])
            new, marks = [r for r, t in zip(new, there) if not t], [m for m, t in zip(marks, there) if not t]
        except Exception:  # noqa: BLE001 - the person still sees every row before it is added
            _log.info("Could not compare the list with the application", exc_info=True)
    if not new:
        return _item(n, job, "needs_you" if problems else "done",
                     f"Read your list ({total}): nothing new to add." + (f" {already} already in {name}." if already else ""), problems, "Your list")
    batch = agent_actions.store_write(uid, tenant, "ops", f"{job}: {len(new)} new row{'s' if len(new) != 1 else ''} from your list", form, new, "provided")
    _remember(agent_id, marks)
    waiting = batch["status"] == "awaiting_approval"
    did = (f"Read your list ({total}): {len(new)} new" + (f", {already} already in {name}" if already else "") + ". "
           + ("They wait for your approval." if waiting else f"Adding them to {name} now, as you always allow."))
    link = f"[{'Check and approve them' if waiting else 'Follow the progress'}](/actions?open={batch['id']})"
    return _item(n, job, "needs_you" if waiting else "done", did, "\n\n".join(x for x in (link, _table(new[:MAX_ROWS]), problems) if x), "Your list")


def _prepare_reminders(uid, tenant, agent_id, target, found, called):
    """One email per person with exactly their records, waiting for approval. (sentence, link) or (sentence, "")."""
    from . import agent_actions
    seen = _seen(agent_id, int(time.time()) - REMIND_AGAIN_DAYS * 86400)
    people, marks, without, recent = {}, [], 0, 0
    for row in found:
        person = agent_actions._recipient(row)
        if not person:
            without += 1
            continue
        mark = _mark("remind", person["to"].lower(), row)
        if mark in seen:
            recent += 1
            continue
        if person["to"].lower() not in people and len(people) >= MAX_REMINDERS:
            continue
        people.setdefault(person["to"].lower(), {**person, "name": person["name"] or _person_name(row), "rows": []})["rows"].append(row)
        marks.append(mark)
    notes = ([f"{recent} reminded in the last {REMIND_AGAIN_DAYS} days"] if recent else []) + ([f"{without} without an email address"] if without else [])
    if not people:
        return ("No reminders were prepared: " + ", ".join(notes) + ".") if notes else "", ""
    word = called if called != "records" else "open"
    drafts = []
    for person in people.values():
        lines = [", ".join(f"{str(k).replace('_', ' ')}: {v}" for k, v in row.items() if v not in (None, "") and not agent_actions.EMAIL_COLUMN.search(str(k))
                           and str(v) != person["name"])[:600] for row in person["rows"][:20]]
        drafts.append({"to": person["to"], "name": person["name"], "subject": f"Reminder: {len(lines)} {word} in {target['connector']}"[:200],
                       "body": (f"Dear {person['name']}," if person["name"] else "Hello,") + f"\n\nOur records show the following as {word}:\n\n"
                       + "\n".join(f"- {line}" for line in lines) + f"\n\nPlease take care of it, or reply to this email if it is already done.\n\nRegards,\n{target['connector']}"})
    channels = [c for c in agent_actions.email_channels(uid, tenant) if c["enabled"]]
    batch = agent_actions._store(uid, tenant, "ops", f"Remind {len(drafts)} people: {word} in “{target['title']}”", target, drafts, "awaiting_approval", "rules",
                                 kind="email", channel=channels[0] if channels else {"connector": "Aadhi mail", "tool": "outbox", "template": "outbox"},
                                 source_total=len(found), notify=("approval", "Reminders need approval", f"{len(drafts)} emails about {word} records in {target['connector']}"))
    _remember(agent_id, marks)
    return (f"{len(drafts)} reminder email{'s' if len(drafts) != 1 else ''} wait{'s' if len(drafts) == 1 else ''} for your approval."
            + (f" Left out: {', '.join(notes)}." if notes else "")), f"[Check and send the reminders](/actions?open={batch['id']})"


PERSON = re.compile(r"\b(member|customer|student|patient|guest|tenant|borrower|employee|client|contact|person|parent)\b", re.I)


def _person_name(row):
    return next((str(v)[:120] for k, v in row.items() if PERSON.search(str(k).replace("_", " ")) and v and "@" not in str(v) and not str(v).isdigit()), "")


def run(uid, tenant, purpose, app, model_call=None, now=None, agent_id=None, source=None):
    """(summary, items, totals): one item per job, each saying what was read and what was found."""
    from . import agent_actions
    name = app["connector"]
    today = (now or datetime.now(IST)).date()
    base = {"app_report": True, "source": name}
    try:
        available = [t for t in agent_actions.targets(uid, tenant) if t["connector_id"] == app["connector_id"]]
        forms = [t for t in agent_actions.targets(uid, tenant, enabled_only=False)
                 if t["connector_id"] == app["connector_id"] and t["access"] == "write"]
    except Exception as error:  # noqa: BLE001 - reported on the run
        return f"Interrupted: could not open {name}. {str(error)[:200]}", [], {**base, "error": str(error)[:200]}
    lists = [t for t in available if t["access"] == "read"]
    if not lists and not forms:
        return (f"Interrupted: {name} is not connected, is turned off, or has no lists Aadhi can read. "
                "Open Connect your systems and test the connection.", [], {**base, "error": "no readable lists"})
    offered = ", ".join(t["title"] for t in lists[:10])
    todo = jobs(purpose) or [re.sub(r"\s+", " ", purpose).strip()[:140]]
    if source and source.get("connector_id") != app["connector_id"]:
        source = None  # the agent was moved to another application
    added = False
    if source and not any(WRITE.match(job) for job in todo):
        todo.insert(0, source["tool_title"])
    items, cache, needs_help = [], {}, "Its lists are: " + offered + "." if offered else "Aadhi found no lists in it."
    for n, job in enumerate(todo, 1):
        if source and not added and (WRITE.match(job) or job == source["tool_title"]) and (
                sum(bool(WRITE.match(j)) for j in todo) < 2 or any(_like(a, b) for a in _nouns(job) for b in _nouns(source["tool_title"]))):
            added = True
            items.append(_add_new_rows(uid, tenant, agent_id, source, forms, n, job))
            continue
        if WRITE.match(job):
            nouns = _nouns(job)
            form = next((f for f in forms if any(_like(a, b) for a in nouns for b in _nouns(f["title"]))), None)
            items.append(_item(n, job, "needs_you", "Nothing was added: the agent does not know which records you mean, and it does not make them up.",
                               (f"{name} has a form for this: **{form['title']}**. " if form else "") +
                               "To let this agent add records by itself, share a list: open the agent, and under “Your application” paste a "
                               "Google Sheets or Drive link. To add some once, open [Give an agent work](/actions) and type the details or upload an Excel file.", name))
            continue
        target = _pick(job, lists)
        if not target:
            items.append(_item(n, job, "needs_you", f"No list in {name} matches this job, so nothing was read.",
                               needs_help + " Use one of these names in the request.", name))
            continue
        label = f"{name} · {target['title']}"
        try:
            if target["tool"] not in cache:
                cache[target["tool"]] = agent_actions.read_rows(uid, tenant, target)
            rows = cache[target["tool"]]
        except Exception as error:  # noqa: BLE001 - one job failing must not hide the others
            items.append(_item(n, job, "failed", f"Could not read “{target['title']}”: {str(error)[:200]}", "", label))
            continue
        found, called, note = narrow(job, target, rows, today)
        flagged = len(found) if called == "overdue" else 0
        count = f"{len(found)} {called}" if called != "records" else f"{len(rows)} record{'s' if len(rows) != 1 else ''}"
        did = f"Read “{target['title']}” ({len(rows)} record{'s' if len(rows) != 1 else ''}): {count}." if called != "records" \
            else f"Read “{target['title']}”: {count}."
        draft = _table(found[:MAX_ROWS]) if found else "Nothing to show."
        if len(found) > MAX_ROWS:
            draft += f"\n\nThe first {MAX_ROWS} of {len(found)} are shown."
        if note:
            draft = note + "\n\n" + draft
        state = "done"
        if REMIND.search(job) and found and agent_id:
            try:
                told, link = _prepare_reminders(uid, tenant, agent_id, target, found, called)
            except Exception as error:  # noqa: BLE001 - the list itself was read and stands
                _log.info("Reminders could not be prepared", exc_info=True)
                told, link = f"The reminders could not be prepared: {str(error)[:150]}", ""
            did += " " + told if told else ""
            if link:
                state, draft = "needs_you", link + "\n\n" + draft
        items.append(_item(n, job, state, did, draft, label, flagged))
    count = {state: sum(i["state"] == state for i in items) for state in ("done", "needs_you", "failed")}
    flagged = [i for i in items if i["flagged"]]
    parts = [f"{count['done']} of {len(items)} jobs done in {name}"]
    if count["needs_you"]:
        parts.append(f"{count['needs_you']} need{'s' if count['needs_you'] == 1 else ''} you")
    if count["failed"]:
        parts.append(f"{count['failed']} could not finish")
    summary = ("Interrupted: " if count["failed"] else "") + ", ".join(parts) + "."
    if flagged:
        summary += " Needs attention: " + "; ".join(f"{i['flagged']} overdue in “{i['title']}”" for i in flagged) + "."
    totals = {**base, **count}
    if count["failed"]:
        totals["error"] = "; ".join(i["subtitle"] for i in items if i["state"] == "failed")[:300]
    if count["done"]:
        try:
            totals["advice"] = _advice(purpose, name, items, model_call)
        except Exception:  # noqa: BLE001 - the counts and records above stand on their own
            _log.info("Model unavailable for the application report", exc_info=True)
    return summary, items, totals


def email(agent_name, summary, items, totals):
    """The same report as an email."""
    lines = [summary] + ([totals["advice"]] if totals.get("advice") else [])
    for item in items:
        lines.append(f"{item['title']} ({item['due_label']}): {item['subtitle']}")
    first = next((i for i in items if i.get("flagged")), None)
    table = []
    if first:
        rows = [[c.strip() for c in line.strip("| ").split(" | ")] for line in first["draft"].split("\n") if line.startswith("| ")]
        table = [dict(zip(rows[0], row)) for row in rows[1:]]
        lines.append(f"The records for “{first['title']}” are below.")
    day = datetime.now(IST).strftime("%d %b %Y")
    state = "interrupted" if totals.get("error") else "daily report" if not first else f"{first['flagged']} overdue"
    return {"subject": f"{agent_name}: {state}, {day}", "title": agent_name, "paragraphs": lines, "table": table,
            "source": totals.get("source") or "Aadhi", "alert": True}
