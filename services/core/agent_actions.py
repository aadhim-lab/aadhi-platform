"""Agents acting in a customer's own systems (ERP, CRM, any connected application).

Flow, for every agent (ERP, CRM, sales, HR, procurement or a built agent):
1. A member describes the work ("Generate 5 manufacturing leads in Chennai") and picks a
   connected system and one of its write tools (an API operation or a discovered form).
2. The agent prepares the records with the organization's model, mapped to that tool's
   fields, and the batch waits for approval (Control Tower, Approvals, or the agent page).
3. After an owner or admin approves, the worker posts each record through the connector,
   with the connector's own permissions, rate limit and audit. A system that asks to slow
   down is waited for; the batch carries on by itself, also after a restart.
4. Everyone in the organization is notified when the batch finishes, and the result of
   every record is kept for Execution Monitoring.

Records are never made up for a customer's own system: details that were not given are asked
for. An owner or admin may allow one kind of work in one system from now on ("always allow");
payments, deletions and emails to people always ask.
"""
import contextvars
import json
import logging
import random
import re
import time
import uuid

from . import connectors, notifications
from .connector_catalogue import OUTSIDE
from .identity import require_membership
from .storage import connection

_log = logging.getLogger("aadhi.agent_actions")
MAX_RECORDS = 25  # records an agent writes itself, or emails in one batch
MAX_IMPORT = 1000  # records that come from the customer's own list
STANDING_LIMIT = 200  # a bigger batch asks even when this work is always allowed
STANDING_OWN = 10  # the same, for records an agent worked out itself
SLICE_RECORDS, SLICE_SECONDS = 25, 30  # then another organization's batch gets its turn
MAX_WAITS = 12  # times in a row a busy system is waited for before the batch stops
SAME_FAILURES = 5  # the same refusal this often in a row means the rest would fail too
STALE_MS = 10 * 60 * 1000

AGENTS = {
    "erp": {"name": "ERP Agent", "role": "an ERP operations agent for a manufacturing and trading business", "hints": ["product", "item", "customer", "supplier", "invoice", "order"],
            "suggestions": ["Add customer Vetri Automation in Chennai, email buy@vetri.example",
                            "Add supplier Shree Packaging in Ahmedabad, phone 9876543210",
                            "Add product Ball bearing 6204 in Bearings, price 120",
                            "List our customers and email each one about the new price list"]},
    "crm": {"name": "CRM Agent", "role": "a CRM and sales-development agent", "hints": ["lead", "contact", "customer", "opportunit", "deal", "account"],
            "suggestions": ["Add lead Coastal Polymers, contact Priya Nair, interested in automation",
                            "Add lead Metro Medicals in Bengaluru, interested in an ERP",
                            "List the existing leads and send each a follow-up email"]},
    "sales": {"name": "Sales Agent", "role": "a sales operations agent", "hints": ["quotation", "quote", "sale", "order", "invoice", "customer"],
              "suggestions": ["Add a quotation for Nova Packaging: 200 cartons at 45 each"]},
    "hr": {"name": "HR Agent", "role": "an HR operations agent", "hints": ["employee", "staff", "attendance", "leave", "payroll", "salary"],
           "suggestions": ["Add employee Karthik Rao, production team, joining next Monday"]},
    "ops": {"name": "IT & Operations Agent", "role": "an IT and business operations agent working in the customer's own applications "
            "(helpdesk, monitoring, internal tools and SaaS apps)", "hints": ["ticket", "incident", "alert", "task", "request", "issue", "job"],
            "suggestions": ["List the open tickets and tell me which have breached their SLA",
                            "Log an incident: mail server down since 9 pm",
                            "Add task: patch the web servers on Friday"]},
    "procurement": {"name": "Procurement Agent", "role": "a procurement agent", "hints": ["supplier", "vendor", "purchase", "product", "item"],
                    "suggestions": ["Add supplier Apex Industrial Supplies for MS round bar, Pune"]},
}


def initialize():
    with connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS agent_actions (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            agent TEXT NOT NULL,
            instruction TEXT NOT NULL,
            connector_id TEXT NOT NULL,
            connector_name TEXT NOT NULL,
            tool TEXT NOT NULL,
            tool_title TEXT NOT NULL,
            records TEXT NOT NULL,
            status TEXT NOT NULL,
            results TEXT NOT NULL DEFAULT '[]',
            generated_by TEXT NOT NULL,
            created_by TEXT NOT NULL,
            decided_by TEXT,
            created_at BIGINT NOT NULL,
            decided_at BIGINT,
            started_at BIGINT,
            finished_at BIGINT,
            error TEXT
        );
        CREATE INDEX IF NOT EXISTS agent_actions_tenant ON agent_actions(tenant_id, created_at);
        CREATE TABLE IF NOT EXISTS standing_approvals (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            connector_id TEXT NOT NULL,
            connector_name TEXT NOT NULL,
            tool TEXT NOT NULL,
            tool_title TEXT NOT NULL,
            granted_by TEXT NOT NULL,
            granted_at BIGINT NOT NULL,
            ended_by TEXT,
            ended_at BIGINT
        );
        CREATE INDEX IF NOT EXISTS standing_approvals_tenant ON standing_approvals(tenant_id, connector_id, tool)
        """)
        from .scheduling import add_columns
        add_columns(db, "agent_actions", {"kind": "TEXT NOT NULL DEFAULT 'write'", "channel": "TEXT", "answer": "TEXT", "source_total": "INTEGER",
                                          "available_at": "BIGINT", "heartbeat_at": "BIGINT", "current_index": "INTEGER", "waits": "INTEGER",
                                          "note": "TEXT", "invented": "INTEGER", "standing_id": "TEXT"})


def _now():
    return int(time.time() * 1000)


def _view(row, brief=False):
    """One batch for the API. In lists (brief) long batches carry only their first records and their problems."""
    item = dict(row)
    item["records"] = json.loads(item["records"])
    item["results"] = json.loads(item["results"])
    item["kind"] = item.get("kind") or "write"
    item["channel"] = json.loads(item["channel"]) if item.get("channel") else None
    item["agent_name"] = AGENTS.get(item["agent"], {}).get("name", item["agent"].title() + " Agent")
    done = [r for r in item["results"] if r.get("ok") and not r.get("unconfirmed")]
    item["posted"] = len(done)
    item["total"] = len(item["records"])
    item["attempted"] = len(item["results"])
    item["invented"] = bool(item.get("invented"))
    item["always_allowed"] = bool(item.get("standing_id"))
    item["can_always_allow"] = item["kind"] == "write" and not item["invented"] and not sensitive(item["tool"], item["tool_title"])
    item["can_retry"] = item["kind"] != "read" and item["status"] in ("partial", "failed") and len(_settled(item["results"])) < item["total"]
    item["unsure"] = sum(bool(r.get("uncertain")) for r in item["results"])
    item["waiting_until"] = item.get("available_at") if item["status"] == "queued" and (item.get("available_at") or 0) > _now() else None
    if item["status"] == "queued" and (item["results"] or item["waiting_until"]):
        item["status"] = "running"  # between two slices, or waiting for a busy system
    for key in ("heartbeat_at", "current_index", "waits", "standing_id", "available_at"):
        item.pop(key, None)
    if brief and item["total"] > 50:
        item["records"], item["shortened"] = item["records"][:50], True
        item["results"] = [r for r in item["results"] if not r.get("ok")][:50]
    return item


def _settled(results):
    """Results that must not be repeated: saved, or possibly saved."""
    return [r for r in results if r.get("ok") or r.get("uncertain")]


def catalogue():
    return [{"id": key, "name": a["name"], "suggestions": a["suggestions"], "hints": a.get("hints", [])} for key, a in AGENTS.items()]


def targets(uid, tenant, enabled_only=True):
    """Connected systems with write tools an agent can post through."""
    result = []
    for connector in connectors.list_connectors(uid, tenant):
        if connector["status"] != "active" or connector["template"] in OUTSIDE:
            continue
        detail = connectors.get(uid, tenant, connector["id"])
        for tool in detail["tools"]:
            if enabled_only and not tool["enabled"]:
                continue
            if tool["access"] == "write" and _is_email_tool(connector, tool):
                continue  # email tools are used to send follow-ups, not as a record form
            if tool["access"] == "read" and not _is_list_tool(tool):
                continue
            schema = tool.get("input_schema", {})
            result.append({"connector_id": connector["id"], "connector": connector["name"], "category": connector["category"],
                           "sample": connector.get("template") == "sample_erp",
                           "tool": tool["name"], "title": tool.get("title") or tool["name"], "enabled": tool["enabled"],
                           "access": tool["access"], "fields": schema.get("properties", {}) if tool["access"] == "write" else {},
                           "columns": (tool.get("list") or {}).get("columns", []), "required": schema.get("required", [])})
    return result


def _is_list_tool(tool):
    """Read tools that return records without needing arguments (web app list pages, list_* REST operations)."""
    schema = tool.get("input_schema", {})
    return bool(tool.get("list")) or (tool["name"].startswith(("list_", "search_")) and not schema.get("required"))


EMAIL_TOOLS = {("smtp_email", "send_email"), ("rest_resend", "send_email"), ("rest_brevo", "send_email"),
               ("rest_sendgrid", "send_email"), ("rest_microsoft_graph", "send_mail")}


def _is_email_tool(connector, tool):
    return (connector.get("template"), tool["name"]) in EMAIL_TOOLS


def email_channels(uid, tenant):
    """Enabled tools that can send an email, from the organization's connected providers."""
    found = []
    for connector in connectors.list_connectors(uid, tenant):
        if connector["status"] != "active":
            continue
        for tool in connectors.get(uid, tenant, connector["id"])["tools"]:
            if _is_email_tool(connector, tool):
                sender = re.search(r"[^@\s<>()]+@[^@\s<>()]+\.[A-Za-z]{2,}", connector["name"])
                found.append({"connector_id": connector["id"], "connector": connector["name"], "template": connector["template"],
                              "tool": tool["name"], "enabled": tool["enabled"], "from": sender.group(0) if sender else None})
    return found


# ---------------------------------------------------------------- record preparation

FIRST = ["Arun", "Priya", "Karthik", "Divya", "Rahul", "Meena", "Suresh", "Anita", "Vikram", "Lakshmi", "Rohan", "Kavya"]
LAST = ["Kumar", "Sharma", "Iyer", "Reddy", "Nair", "Patel", "Menon", "Rao", "Gupta", "Pillai"]
COMPANY = ["Sri Balaji Engineering", "Precision Forge Works", "Coastal Polymers", "Vetri Automation", "Nova Packaging",
           "Kaveri Textiles", "Apex Industrial Supplies", "Greenline Agro Foods", "Metro Medicals", "Sunrise Electricals"]
CITIES = [("Chennai", "Tamil Nadu", "600032"), ("Coimbatore", "Tamil Nadu", "641014"), ("Bengaluru", "Karnataka", "560058"),
          ("Pune", "Maharashtra", "411026"), ("Ahmedabad", "Gujarat", "380015"), ("Hyderabad", "Telangana", "500032")]


def _fallback_value(name, spec, index, rnd, place=None):
    key = name.lower().strip("[]")
    city, state, zip_code = place or CITIES[index % len(CITIES)]
    company = COMPANY[(index * 3) % len(COMPANY)]
    person = f"{FIRST[index % len(FIRST)]} {LAST[(index * 7) % len(LAST)]}"
    if "enum" in spec:
        options = [o for o in spec["enum"] if o not in ("", None)]
        return options[0] if options else ""
    if "email" in key:
        return re.sub(r"[^a-z]", "", company.lower())[:14] + "@example.com"
    if any(k in key for k in ("mobile", "phone", "contact_no", "tel")):
        return "9" + "".join(str(rnd.randint(0, 9)) for _ in range(9))
    if "city" in key:
        return city
    if "state" in key or "province" in key:
        return state
    if "zip" in key or "postal" in key or "pin" in key:
        return zip_code
    if "country" in key:
        return "India"
    if "address" in key:
        return f"{rnd.randint(4, 180)}, Industrial Estate Road, {city}"
    if key in ("contact", "contact_person", "first_name", "contact_name"):
        return person.split()[0] if key == "first_name" else person
    if key == "last_name":
        return person.split()[1]
    if any(k in key for k in ("company", "customer_name", "supplier_name", "account", "organization", "organisation")) or key == "name":
        return company
    if "price" in key or "rate" in key or "amount" in key or "charge" in key:
        return str(rnd.randint(120, 4800))
    if "date" in key:
        return time.strftime("%Y-%m-%d")
    if any(k in key for k in ("note", "description", "details", "remark")):
        return "Created by the AADHI agent after approval."
    return ""


def _required_default(name, spec, index):
    key = name.lower().strip("[]")
    options = [o for o in spec.get("enum", []) if o not in ("", None)]
    if options:
        return options[min(index, len(options) - 1)] if "id" not in key else options[0]
    if any(k in key for k in ("qty", "quantity", "count", "number", "_no", "rate", "price", "total", "amount", "discount", "vat", "tax", "percent")):
        return "1"
    if "date" in key:
        return time.strftime("%Y-%m-%d")
    return key.replace("_", " ").strip().title() + f" {index + 1}"


BUSINESS = re.compile(r"customer|supplier|vendor|lead|compan|client|account|dealer|distributor|partner", re.I)


def _fallback(fields, count, seed, required=(), title=""):
    noun = re.sub(r"^(?:add|create|new)\s+|s$", "", title.strip().lower())
    rnd = random.Random(seed)
    text = str(seed).lower()
    place = next((c for c in CITIES if c[0].lower() in text), None) or next((c for c in CITIES if c[1].lower() in text), None)
    rows = []
    for i in range(count):
        row = {name: _fallback_value(name, spec, i, rnd, place) for name, spec in fields.items()}
        if noun and "name" in row and "enum" not in fields["name"] and not BUSINESS.search(title):
            row["name"] = f"Sample {noun} {i + 1}"  # a book is not called like a company
        for name in required:
            if not row.get(name) and name in fields:
                row[name] = _required_default(name, fields[name], i)
        rows.append({k: v for k, v in row.items() if v != ""})
    return rows


INVENT = re.compile(r"\b(?:sample|dummy|demo|example|made[- ]?up|fake|placeholder|imaginary|realistic)\s+((?:[A-Za-z][\w-]*\s*){1,3})", re.I)
INVENT_PLAIN = re.compile(r"\b(?:(?:some|few|\d+)\s+(?:examples|samples)|test\s+(?:data|records)|generate\s+(?:some|a few|\d+))\b", re.I)
DAY_WORDS = re.compile(r"\b(today|tomorrow|yesterday|next|this|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|\d", re.I)
NUMBER_WORDS = re.compile(r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|dozen|single|an?|free)\b", re.I)
DATE_VALUE = re.compile(r"\d{4}-\d{2}-\d{2}.*|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}")


def _stated(value, name, spec, instruction):
    """Whether a value really comes from the request. A model fills gaps with plausible names; those never reach a customer's system."""
    text = str(value)
    if "enum" not in spec and DATE_VALUE.fullmatch(text):
        return bool(DAY_WORDS.search(instruction))
    if "enum" not in spec and re.fullmatch(r"[-+]?[\d,]+(?:\.\d+)?", text):
        digits = re.sub(r"[^\d.]", "", text).rstrip("0").rstrip(".") if "." in text else re.sub(r"\D", "", text)
        given = re.sub(r"(?<=\d)[,\s-](?=\d)", "", instruction)
        return digits in given if len(digits) > 2 else bool(NUMBER_WORDS.search(instruction))
    said = set(re.findall(r"\w+", instruction.lower()))
    choices = [text]
    if "enum" in spec:
        from .bulk_import import labels
        choices = [label for label, option in labels(spec).items() if option == text] or [text]
    return any(words and words <= said for words in (set(re.findall(r"\w+", c.lower())) for c in choices))


def _only_stated(records, fields, instruction):
    return [{k: v for k, v in r.items() if k in fields and v not in (None, "") and _stated(v, k, fields[k], instruction)}
            for r in records if isinstance(r, dict)]


def _needed(target):
    from .bulk_import import label_of
    fields = target["fields"]
    names = target["required"] or list(fields)[:4]
    return ", ".join(label_of(n, fields.get(n, {})) for n in names)


def sensitive(tool, title):
    """Work that always asks: money leaving, and records removed."""
    return bool(SENSITIVE.search((tool + " " + title).replace("_", " ")))


SENSITIVE = re.compile(r"\b(pay|pays|payouts?|payments?|refunds?|transfers?|withdraw\w*|salary|salaries|payroll|disburse\w*|delete|remove|cancel|void|"
                       r"close account|bank|wallet)\b", re.I)


def _generate(agent, instruction, fields, required, count, model_call=None, invent=False):
    from .ai_gateway import generate
    from .application_factory import parse_json
    from .ai_plans import model_for
    premium = model_for(None)
    call = model_call or (lambda messages: generate(messages, premium, timeout=240, json_output=True, max_tokens=8000))
    described = {name: {**{k: v for k, v in spec.items() if k in ("title", "description")}, **({"options": (spec.get("x-labels") or spec["enum"])[:200]} if "enum" in spec else {})}
                 for name, spec in fields.items()}
    system = (f"You are {AGENTS.get(agent, {}).get('role', 'a business operations agent')} preparing records to be posted into the "
              "customer's own business system. Return only a JSON object {\"records\": [...]}. Each record is an object whose keys are "
              "taken only from the field list given; keep values short, never invent fields, and use only the listed option values for "
              "fields that have options. " +
              ("The customer asked for made-up example data: return exactly the number of records requested, fill every field and "
               "use realistic Indian business data." if invent else
               "Copy only details that are written in the instruction, one record for each item it describes. Never make up or guess a "
               "value: leave a field out when the instruction does not give it. When it describes no item, return {\"records\": []}. "
               "A part headed 'Details found by earlier steps' is background: take values from it for the records asked for above it, but "
               "never add a record only because something is mentioned there. Never repeat a record. "
               f"Today is {time.strftime('%Y-%m-%d')}."))
    user = json.dumps({"instruction": instruction, **({"count": count} if invent else {}), "fields": described, "required": required}, ensure_ascii=False)
    data = parse_json(call([{"role": "system", "content": system}, {"role": "user", "content": user}]))
    records = data.get("records") if isinstance(data, dict) else data
    if not isinstance(records, list) or (invent and not records):
        raise ValueError("No records returned")
    return records[:count]


def _number(value, kind):
    """The number in a field that needs one ("1,200" is 1200), or None when it holds no number."""
    try:
        number = float(str(value).replace(",", "").strip())
        return int(number) if kind == "integer" else number if abs(number) != float("inf") and number == number else None
    except (ValueError, OverflowError):
        return None


def _completed(record, fields):
    """A made-up record with a choice in every list, so that the application has no reason to refuse it."""
    if not isinstance(record, dict):
        return record
    done = {k: v for k, v in record.items() if v not in (None, "")}
    for name, spec in fields.items():
        options = [o for o in spec.get("enum", []) if o]
        known = {str(x).strip().lower() for x in [*options, *spec.get("x-labels", [])]}
        if options and str(done.get(name, "")).strip().lower() not in known:
            done[name] = options[0]
    return done


def _clean(records, fields, required):
    cleaned = []
    for record in records:
        if not isinstance(record, dict):
            continue
        row = {}
        for name, spec in fields.items():
            value = record.get(name)
            if value in (None, ""):
                continue
            value = str(value)[:500]
            if "enum" in spec and value not in spec["enum"]:
                shown = {str(label).strip().lower(): option for label, option in zip(spec.get("x-labels", []), spec["enum"])}
                value = shown.get(value.strip().lower())  # the choice as the person reads it
                if not value:
                    continue
            if spec.get("type") in ("integer", "number"):
                value = _number(value, spec["type"])
                if value is None:
                    continue
            row[name] = value
        if all(row.get(r) for r in required) and row:
            cleaned.append(row)
    return cleaned


EMAIL_INTENT = re.compile(r"\b(e-?mail|mail|send (?:them|each|every|a message|an? (?:note|reminder|update))|notify|remind)\b", re.I)
EMAIL_COLUMN = re.compile(r"e-?mail", re.I)
NAME_COLUMN = re.compile(r"(customer|supplier|vendor|lead|contact|company|client)?\s*name|^name$", re.I)


COUNTED = {"record", "row", "entry", "entrie", "item", "example", "sample", "one", "customer", "supplier", "vendor", "member", "client", "contact",
           "lead", "people", "person", "company", "companie", "student", "employee"}
NOT_COUNTED = re.compile(r"(units?|pcs|pieces?|kgs?|days?|weeks?|months?|hours?|minutes?|percent|of|for|each|at|from|to|in|and|per)", re.I)


def _nouns(title):
    """What this work's records may be called, without a plural s."""
    return COUNTED | {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", title.lower())} - {"create", "list", "make", "save"}


def _requested_count(instruction, title):
    """How many records the request asks for: "add 20 books", "the first 5". Any other number (a quantity, a price,
    a number of days) says nothing about how many records there should be."""
    first = re.search(r"\b(?:first|top|only|just)\s+(\d{1,2})\b(?!\s*(?:units?|days?|weeks?|months?|%))", instruction, re.I)
    if first:
        return max(1, min(MAX_RECORDS, int(first.group(1))))
    nouns = _nouns(title)
    for match in re.finditer(r"(?<![\w.,/-])(\d{1,2})((?:\s+[A-Za-z][\w-]*){1,4})", instruction):
        for word in match.group(2).split():
            if NOT_COUNTED.fullmatch(word):
                break
            if word.lower().rstrip("s") in nouns:
                return max(1, min(MAX_RECORDS, int(match.group(1))))
    return None


def _wants_examples(text, target):
    """Whether made-up records are asked for ("add 20 sample books"). "For example" or a system called "Sample company" is not that."""
    text = re.sub(r"\bfor example\b|\be\.g\.|\bsample company\b", " ", text, flags=re.I)
    if (target.get("connector") or "").strip():
        text = re.sub(re.escape(target["connector"].strip()), " ", text, flags=re.I)
    if INVENT_PLAIN.search(text):
        return True
    nouns = _nouns(target["title"]) | {"data", "detail", "value"}
    return any(w.lower().rstrip("s") in nouns for m in INVENT.finditer(text) for w in m.group(1).split())


def _distinct(records):
    """An agent that repeats itself must not add the same record twice."""
    seen, kept = set(), []
    for record in records:
        key = json.dumps(record, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            kept.append(record)
    return kept


def _facts(records):
    """Exact figures a small model gets wrong when counting by eye: for ticket-like records, which are
    open, closed and past their SLA; for any yes/no column, how many records have it set."""
    from . import helpdesk_live
    if not records:
        return {}
    facts = {}
    first = records[0]
    if helpdesk_live._column(first, "id") and helpdesk_live._column(first, "status") and any(
            helpdesk_live._column(first, k) for k in ("breached", "made_sla", "sla", "age", "opened")):
        now = helpdesk_live.datetime.now(helpdesk_live.IST)
        tickets = [helpdesk_live.ticket(r, now) for r in records]
        open_ = [t for t in tickets if not helpdesk_live.CLOSED.search(t["status"])]
        facts["tickets"] = {"open": [t["id"] for t in open_][:100],
                            "closed_or_resolved": [t["id"] for t in tickets if helpdesk_live.CLOSED.search(t["status"])][:100],
                            "open_and_past_sla": [t["id"] for t in open_ if t["breached"]][:100]}
    id_key = helpdesk_live._column(first, "id")
    for key in first:
        values = [r.get(key) for r in records]
        if all(isinstance(v, bool) for v in values):
            facts.setdefault("yes_no_columns", {})[key] = {"true": sum(values), "false": len(values) - sum(values),
                                                           **({"true_ids": [r[id_key] for r in records if r.get(key)][:50]} if id_key else {})}
    return facts


def _fallback_answer(rows, target):
    """The answer when the model is unavailable or too slow: the count, plus the exact ticket facts
    (open, past their SLA) so a breach is never hidden behind a bare record count."""
    answer = f"Read {len(rows)} records from '{target['title']}' in {target['connector']}."
    try:
        tickets = _facts(rows).get("tickets")
    except Exception:
        tickets = None
    if tickets:
        breached = tickets["open_and_past_sla"]
        answer += f" {len(tickets['open'])} open, {len(breached)} past their SLA"
        answer += f": {', '.join(map(str, breached[:20]))}." if breached else "."
        answer += " The AI summary was not available, so these figures were computed directly from the records."
    return answer


def _answer(agent, instruction, records, columns, model_call=None):
    """A short analysis of the records that were read, for the question that was asked."""
    from .ai_gateway import generate
    from .ai_plans import model_for
    call = model_call or (lambda messages: generate(messages, model_for(None), timeout=180, max_tokens=1500))
    sample = records[:80]
    payload = {"request": instruction, "columns": columns, "total_records": len(records), "records": sample}
    facts = _facts(records)
    if facts:
        payload = {"facts": facts, **payload}
    text = call([{"role": "system", "content": f"You are {AGENTS.get(agent, {}).get('role', 'a business operations agent')}. Answer the user's request "
                  "from the records read from their own system. Be concise: a 2-4 sentence answer, then up to 6 bullet points with numbers. "
                  "Use only the records given; say when something cannot be answered from them. When \"facts\" are given they were "
                  "computed exactly from every record: use them for counts and for which records are open, closed or past their SLA, "
                  "and do not contradict them."},
                 {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}])
    return text.split("</think>")[-1].strip()[:6000]


def _recipient(record):
    email_key = next((k for k in record if EMAIL_COLUMN.search(k)), None)
    if not email_key:
        email_key = next((k for k, v in record.items() if isinstance(v, str) and re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", v.strip(), re.I)), None)
    if not email_key or not re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[A-Za-z]{2,}", str(record[email_key]).strip()):
        return None
    name_key = next((k for k in record if NAME_COLUMN.search(k) and k != email_key), None)
    return {"to": str(record[email_key]).strip(), "name": str(record.get(name_key) or "").strip()[:120]}


def _draft_emails(agent, instruction, recipients, model_call=None):
    """One email per recipient; the model personalises it, the rules engine is the fallback."""
    from .ai_gateway import generate
    from .application_factory import parse_json
    from .ai_plans import model_for
    drafts = []
    try:
        call = model_call or (lambda messages: generate(messages, model_for(None), timeout=180, json_output=True, max_tokens=6000))
        data = parse_json(call([{"role": "system", "content": f"You are {AGENTS.get(agent, {}).get('role', 'a business operations agent')} writing business emails. "
                                 "Return only JSON {\"emails\": [{\"to\", \"subject\", \"body\"}]} with one email per recipient, in the same order. "
                                 "Plain text, polite, under 150 words, addressed by name when known, signed 'Team'. Never invent prices, dates or facts "
                                 "that are not in the request."},
                                {"role": "user", "content": json.dumps({"request": instruction, "recipients": recipients}, ensure_ascii=False)}]))
        for draft, person in zip(data.get("emails", []), recipients):
            if isinstance(draft, dict) and draft.get("subject") and draft.get("body"):
                drafts.append({"to": person["to"], "name": person["name"], "subject": str(draft["subject"])[:200], "body": str(draft["body"])[:5000]})
    except Exception:
        _log.info("Model unavailable for email drafts; using the template", exc_info=True)
    topic = re.sub(r"^.*?\b(?:about|regarding|on|for)\b\s+", "", instruction, flags=re.I).strip(" .") or instruction
    topic = topic[:1].upper() + topic[1:]
    for person in recipients[len(drafts):]:
        greeting = f"Dear {person['name']}," if person["name"] else "Hello,"
        drafts.append({"to": person["to"], "name": person["name"], "subject": topic[:120],
                       "body": f"{greeting}\n\nWe are writing to you regarding: {topic}.\n\nPlease reply to this email if you have any questions.\n\nRegards,\nTeam", "_template": True})
    return drafts


def start(uid, tenant, body):
    """Prepare work in the background: the batch exists at once and can be followed in Activity while the
    system is read or the records are written, also when the person leaves the page."""
    import threading
    agent, instruction = body.get("agent") or "erp", (body.get("instruction") or "").strip()
    if agent not in AGENTS:
        raise ValueError("Unknown agent")
    if not 3 <= len(instruction) <= 2000:
        raise ValueError("Describe what the agent should do")
    target = next((t for t in targets(uid, tenant, enabled_only=False)
                   if t["connector_id"] == body.get("connector_id") and t["tool"] == body.get("tool")), None)
    if target is None:
        raise LookupError("Choose a connected system and an enabled action")
    with connection() as db:
        db.execute("UPDATE agent_actions SET status='failed',finished_at=?,error=? WHERE status='preparing' AND created_at<?",
                   (_now(), "Interrupted by a restart. Please ask again.", _now() - STALE_MS))
    pending = _store(uid, tenant, agent, instruction, target, [], "preparing", "model", kind="read" if target["access"] == "read" else "write")

    def work():
        from . import ai_plans
        scope = ai_plans.use_tenant(tenant)
        try:
            create(uid, tenant, {**body, "_replaces": pending["id"]})
        except Exception as error:  # noqa: BLE001 - shown on the batch; it must not stay "preparing"
            expected = isinstance(error, (ValueError, LookupError, PermissionError, OverflowError, connectors.ConnectorError))
            if not expected:
                _log.exception("Preparing agent work failed")
            with connection() as db:
                db.execute("UPDATE agent_actions SET status='failed',finished_at=?,error=? WHERE id=? AND status='preparing'",
                           (_now(), str(error)[:600] if expected else "Something went wrong on our side. Please try again.", pending["id"]))
                notifications.notify(db, tenant, "failure", f"{AGENTS[agent]['name']} could not prepare the work",
                                     f"{instruction[:120]}: {str(error)[:300] if expected else 'please try again'}", "/actions?open=" + pending["id"])
        finally:
            ai_plans._tenant.reset(scope)
    threading.Thread(target=work, name="agent-work-" + pending["id"][:8], daemon=True).start()
    return pending


_replaces = contextvars.ContextVar("agent_action_replaces", default=None)


def create(uid, tenant, body, model_call=None):
    from . import ai_plans
    ai_plans.use_tenant(tenant)
    scope = _replaces.set(body.get("_replaces"))
    try:
        return _create(uid, tenant, body, model_call)
    finally:
        _replaces.reset(scope)


def _create(uid, tenant, body, model_call=None):
    agent = body.get("agent") or "erp"
    if agent not in AGENTS:
        raise ValueError("Unknown agent")
    instruction = (body.get("instruction") or "").strip()
    if not 3 <= len(instruction) <= 2000:
        raise ValueError("Describe what the agent should do")
    available = targets(uid, tenant)
    target = next((t for t in available if t["connector_id"] == body.get("connector_id") and t["tool"] == body.get("tool")), None)
    if target is None and wants_read(instruction) and not body.get("_exact"):
        # A form that is not enabled yet still tells us which system the person means.
        target = next((t for t in targets(uid, tenant, enabled_only=False) if t["connector_id"] == body.get("connector_id") and t["tool"] == body.get("tool")), None)
    if target is None and not body.get("connector_id") and available:
        target = available[0]  # "auto": the agent picks the action below
    if target is None:
        raise LookupError("Choose a connected system and an enabled action")
    if wants_read(instruction) and target["access"] == "write" and not body.get("_exact"):
        # "Fetch products and email them to ..." is a read, whichever form was selected.
        target = _read_target(uid, tenant, instruction, target, available)
    if target["access"] == "read":
        return _read(uid, tenant, agent, instruction, target, body, model_call)
    if connectors.refresh_form(uid, tenant, target["connector_id"], target["tool"]):
        target = next((t for t in targets(uid, tenant) if (t["connector_id"], t["tool"]) == (target["connector_id"], target["tool"])), target)
    return _write(uid, tenant, agent, instruction, target, body, model_call)


def _write(uid, tenant, agent, instruction, target, body, model_call=None):
    """Prepare records for a form or API operation: the customer's own list, the details in the request,
    or made-up examples, but only when examples were asked for or the system holds sample data."""
    fields, required = target["fields"], target["required"]
    supplied, note = body.get("records"), None
    invent = False
    if isinstance(supplied, list) and supplied:
        records, generated_by, incomplete = _clean(supplied[:MAX_IMPORT], fields, required), "provided", False
        if len(records) < len(supplied):
            note = f"{len(supplied) - len(records)} of {len(supplied)} rows were left out because required details are missing."
    else:
        generated_by, records, unavailable, incomplete = "model", [], False, False
        asked_in = body.get("_said") or instruction  # in a goal, only the person's own words decide this, not what earlier steps found
        invent = _wants_examples(asked_in, target)
        if not invent:
            try:
                raw = _only_stated(_generate(agent, instruction, fields, required, MAX_RECORDS, model_call), fields, instruction)
                clean = _clean(raw, fields, required)
                records = _distinct(clean)
                count = str(_requested_count(asked_in, target["title"]) or 1)
                # Words always tell something. In the sample company a figure does too, unless it only says how many records.
                started = [] if body.get("_exact") else _distinct([r for r in _clean(raw, fields, []) if any(
                    re.search(r"[^\W\d_]{2}", str(v)) or (target.get("sample") and str(v) != count and re.search(rf"\b{re.escape(str(v))}\b", asked_in)) for v in r.values())])
                if len(started) > len(records):
                    # Keep what the person wrote and ask for the rest where they check it, instead of sending them back.
                    records, incomplete = started, True
                elif records and len(clean) < len(raw):
                    note = f"{len(raw) - len(clean)} left out because details are missing. Needed for each: {_needed(target)}."
                elif len(records) < len(clean):
                    note = f"{len(clean) - len(records)} left out because they were the same as another record."
            except Exception:
                _log.info("Model unavailable for agent action", exc_info=True)
                unavailable = True
            # In the built-in sample company a short request may be filled with examples, but never as a step of a goal.
            # Nor when the AI could not read a request that names figures or codes: other details would then look like the answer.
            invent = bool(not records and target.get("sample") and not body.get("_exact") and not (unavailable and re.search(r"\d{2}", instruction)))
        if invent:
            count = max(1, min(MAX_RECORDS, int(body.get("count") or _requested_count(asked_in, target["title"]) or 3)))
            try:
                made_up = [] if unavailable else _generate(agent, instruction, fields, required, count, model_call, invent=True)
                records = _distinct(_clean(made_up if target.get("sample") else [_completed(r, fields) for r in made_up], fields, required))
            except Exception:
                _log.info("Model unavailable for agent action", exc_info=True)
            if len(records) < count:
                generated_by = "rules" if not records else "model"
                records += _clean(_fallback(fields, count - len(records), seed=instruction, required=required, title=target["title"]), fields, required)
        if not records and not invent:
            raise ValueError(("The AI is busy, so your text could not be read just now. Try again in a minute, or" if unavailable else
                              f"Nothing was prepared, because the details are not in your request and Aadhi does not make them up. "
                              f"For each record, write: {_needed(target)}. Or") + " add a list from Excel or Google Drive.")
    if not records:
        raise ValueError("The agent could not prepare records for this form")
    return store_write(uid, tenant, agent, instruction, target, records, generated_by, note=note,
                       invented=invent and not target.get("sample"), incomplete=incomplete)


def store_write(uid, tenant, agent, instruction, target, records, generated_by, *, note=None, invented=False, incomplete=False):
    """Keep a batch: it starts now when this work is always allowed here, otherwise it waits for approval."""
    limit = STANDING_LIMIT if generated_by == "provided" else STANDING_OWN  # what an agent worked out itself is checked sooner
    allowed = None if invented or incomplete or len(records) > limit else standing_for(tenant, target["connector_id"], target["tool"], target["title"])
    name = AGENTS.get(agent, {}).get("name", "Agent")
    count = f"{len(records)} record{'s' if len(records) != 1 else ''}"
    return _store(uid, tenant, agent, instruction, target, records, "queued" if allowed else "awaiting_approval", generated_by, kind="write",
                  note=note, invented=invented, allowed=allowed,
                  notify=("info", f"{name} is adding {count} to {target['connector']}", f"You always allow “{target['title']}” there: {instruction[:120]}") if allowed
                  else ("approval", f"{name} needs approval", f"{count} for '{target['title']}' in {target['connector']}: {instruction[:120]}"))


# ---------------------------------------------------------------- always allowed work

def standing_for(tenant, connector_id, tool, title):
    """The owner's or admin's lasting permission for this work, while that person still has the right to give it."""
    if sensitive(tool, title):
        return None
    with connection() as db:
        for row in db.execute("""SELECT * FROM standing_approvals WHERE tenant_id=? AND connector_id=? AND tool=? AND ended_at IS NULL
                                 ORDER BY granted_at DESC""", (tenant, connector_id, tool)).fetchall():
            try:
                if require_membership(db, row["granted_by"], tenant) in ("owner", "admin"):
                    return dict(row)
            except (PermissionError, LookupError):
                continue
    return None


def grant_standing(db, uid, tenant, connector_id, connector_name, tool, title):
    """From now on this work no longer asks. The caller has checked that `uid` is an owner or admin."""
    if sensitive(tool, title):
        raise ValueError("Payments and deletions always ask for approval")
    if not db.execute("SELECT 1 FROM standing_approvals WHERE tenant_id=? AND connector_id=? AND tool=? AND granted_by=? AND ended_at IS NULL",
                      (tenant, connector_id, tool, uid)).fetchone():
        db.execute("""INSERT INTO standing_approvals(id,tenant_id,connector_id,connector_name,tool,tool_title,granted_by,granted_at)
                      VALUES (?,?,?,?,?,?,?,?)""", (str(uuid.uuid4()), tenant, connector_id, connector_name, tool, title, uid, _now()))


def list_standing(uid, tenant):
    with connection() as db:
        require_membership(db, uid, tenant)
        return [dict(r) for r in db.execute("""SELECT id,connector_name,tool_title,granted_at FROM standing_approvals
                                               WHERE tenant_id=? AND ended_at IS NULL ORDER BY granted_at DESC""", (tenant,)).fetchall()]


def end_standing(uid, tenant, sid):
    with connection() as db:
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Owner or admin only")
        if not db.execute("SELECT 1 FROM standing_approvals WHERE tenant_id=? AND id=? AND ended_at IS NULL", (tenant, sid)).fetchone():
            raise LookupError("Not found")
        db.execute("UPDATE standing_approvals SET ended_by=?,ended_at=? WHERE tenant_id=? AND id=?", (uid, _now(), tenant, sid))
    return list_standing(uid, tenant)


def preview_import(uid, tenant, body):
    """Read a list and show what would be added from it. Nothing is stored or sent."""
    from . import bulk_import
    target = next((t for t in targets(uid, tenant, enabled_only=False) if t["connector_id"] == body.get("connector_id") and t["tool"] == body.get("tool")
                   and t["access"] == "write"), None)
    if target is None:
        raise LookupError("Choose what to add first, for example “Add book”")
    return bulk_import.preview(target, body)


READ_INTENT = re.compile(r"\b(fetch|get|list|lists|show|find|read|pull|export|retrieve|view|report|how many|which|existing|all our|all the|"
                         r"summari[sz]e|summary|analy[sz]e|analysis|count|top)\b", re.I)
WRITE_WORDS = re.compile(r"\b(add|create|register|enter|insert|generate|new)\b", re.I)


def wants_read(instruction):
    from . import email_delivery
    plain = email_delivery.EMAIL.sub(" ", instruction)
    return bool(READ_INTENT.search(plain) or email_delivery.wants_email(instruction)) and not WRITE_WORDS.search(plain)


def _stems(text):
    from .email_delivery import EMAIL
    words = [w for w in re.findall(r"[a-z]+", EMAIL.sub(" ", text).lower()) if len(w) > 3 and w not in
             {"fetch", "from", "system", "send", "email", "mail", "list", "show", "with", "this", "that", "them", "each", "every", "please",
              "kindly", "read", "data", "details", "records", "report", "manage", "view", "today", "daily", "their", "there"}]
    return {w[:-3] + "y" if w.endswith("ies") else w[:-1] if w.endswith("s") and not w.endswith("ss") else w for w in words}


def _best_read(instruction, chosen, candidates):
    stems = _stems(instruction)
    best, score = None, 0
    for t in candidates:
        if t["access"] != "read" or not t["enabled"]:
            continue
        title = (t["title"] + " " + t["tool"]).lower()
        value = sum(2 for w in stems if w[:max(4, len(w) - 1)] in title) + (0.5 if t["connector_id"] == chosen["connector_id"] else 0)
        if value > score:
            best, score = t, value
    return best if score >= 2 else None


def _read_target(uid, tenant, instruction, chosen, available):
    found = _best_read(instruction, chosen, available)
    if found:
        return found
    connector = next((c for c in connectors.list_connectors(uid, tenant) if c["id"] == chosen["connector_id"]), None)
    if connector and connector.get("template") == "webapp_forms":
        # Systems connected before list pages were discovered only have forms: look again once.
        try:
            connectors.test(uid, tenant, chosen["connector_id"])
            found = _best_read(instruction, chosen, targets(uid, tenant))
        except Exception:  # noqa: BLE001 - explained below
            _log.info("Could not refresh the connected system's lists", exc_info=True)
    if found:
        return found
    lists = [t["title"] for t in targets(uid, tenant) if t["access"] == "read" and t["connector_id"] == chosen["connector_id"] and t["tool"] != "read_page"]
    wanted = ", ".join(sorted(_stems(instruction))) or "that data"
    raise LookupError(f"{chosen['connector']} has no list page for {wanted}. " +
                      (f"Lists it has: {', '.join(lists[:10])}." if lists else
                       "No list pages were found; test the connection in Integrations, or connect its API so the agent can read records."))


def _store(uid, tenant, agent, instruction, target, records, status, generated_by, *, kind, channel=None, answer=None, source_total=None,
           results=None, notify=None, note=None, invented=False, allowed=None):
    aid = _replaces.get() or str(uuid.uuid4())
    now = _now()
    with connection() as db:
        role = require_membership(db, uid, tenant)
        if role not in ("owner", "admin", "member"):
            raise PermissionError("Not allowed")
        if _replaces.get():  # the work that was being prepared in the background is now ready
            db.execute("DELETE FROM agent_actions WHERE tenant_id=? AND id=? AND status='preparing'", (tenant, aid))
        db.execute("""INSERT INTO agent_actions(id,tenant_id,agent,instruction,connector_id,connector_name,tool,tool_title,records,status,
                      generated_by,created_by,created_at,kind,channel,answer,source_total,results,finished_at,
                      note,invented,decided_by,decided_at,standing_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (aid, tenant, agent, instruction, target["connector_id"], target["connector"], target["tool"], target["title"],
                    json.dumps(records), status, generated_by, uid, now, kind, json.dumps(channel) if channel else None, answer, source_total,
                    json.dumps(results or []), now if status == "succeeded" else None, note, int(invented),
                    allowed["granted_by"] if allowed else None, now if allowed else None, allowed["id"] if allowed else None))
        if notify:
            notifications.notify(db, tenant, notify[0], notify[1], notify[2], "/control-tower" if notify[0] == "approval" else "/actions?open=" + aid)
        elif _replaces.get() and kind == "read":
            notifications.notify(db, tenant, "success", f"{AGENTS.get(agent, {}).get('name', 'Agent')} read {source_total} records in {target['connector']}",
                                 instruction[:200], "/actions?open=" + aid)
    return get(uid, tenant, aid)


def read_rows(uid, tenant, target, with_columns=False):
    """Every record a list tool returns, as flat rows (reads change nothing in the system)."""
    outcome = connectors.call_tool(uid, tenant, target["connector_id"], target["tool"], {}, channel="agent")
    data = outcome.get("structured") if isinstance(outcome.get("structured"), dict) else None
    if data is None and outcome.get("content"):
        try:
            data = json.loads(outcome["content"][0]["text"])
        except (ValueError, KeyError, TypeError):
            data = {}
    data = data or {}
    rows = data.get("records")
    if rows is None:
        found = data.get("data") if isinstance(data.get("data"), list) else data.get("results") if isinstance(data.get("results"), list) else \
            data.get("items") if isinstance(data.get("items"), list) else data.get("value") if isinstance(data.get("value"), list) else None
        if found is None:
            # Many APIs name the list after its contents ({"suppliers": [...]}): use it when it is the only list.
            lists = [v for v in data.values() if isinstance(v, list)]
            found = lists[0] if len(lists) == 1 else []
        rows = [r for r in found if isinstance(r, dict)]
    rows = [{str(k)[:80]: (v if isinstance(v, (str, int, float, bool)) or v is None else json.dumps(v)[:300]) for k, v in r.items()} for r in rows[:500]]
    columns = data.get("columns") or list(dict.fromkeys(k for r in rows for k in r))
    if outcome.get("is_error"):
        raise ValueError(data.get("message") or "The system did not return the list")
    return (rows, columns) if with_columns else rows


def _read(uid, tenant, agent, instruction, target, body, model_call=None):
    """Read records from the connected system now (reads change nothing), answer the request,
    and when the request asks to email the people listed, prepare one email each for approval."""
    rows, columns = read_rows(uid, tenant, target, with_columns=True)
    from . import email_delivery
    named = email_delivery.recipients(instruction)
    if named and email_delivery.wants_email(instruction):
        return _mail_list(uid, tenant, agent, instruction, target, rows, columns, named, model_call)
    if EMAIL_INTENT.search(instruction):
        recipients, seen = [], set()
        for row in rows:
            person = _recipient(row)
            if person and person["to"].lower() not in seen:
                seen.add(person["to"].lower())
                recipients.append(person)
        limit = _requested_count(instruction, target["title"])
        recipients = recipients[:min(MAX_RECORDS, limit or MAX_RECORDS)]
        if not recipients:
            raise ValueError(f"Read {len(rows)} records from '{target['title']}', but none has an email address to write to")
        channels = [c for c in email_channels(uid, tenant) if c["enabled"]]
        channel = channels[0] if channels else {"connector": "Aadhi outbox (sandbox)", "tool": "outbox", "template": "outbox"}
        drafts = _draft_emails(agent, instruction, recipients, model_call)
        by = "rules" if all(d.get("_template") for d in drafts) else "model"
        drafts = [{k: v for k, v in d.items() if k != "_template"} for d in drafts]
        return _store(uid, tenant, agent, instruction, target, drafts, "awaiting_approval", by, kind="email", channel=channel,
                      source_total=len(rows),
                      notify=("approval", f"{AGENTS[agent]['name']} needs approval",
                              f"{len(drafts)} emails to people in '{target['title']}' ({target['connector']}): {instruction[:120]}"))
    answer = None
    try:
        answer = _answer(agent, instruction, rows, columns, model_call)
    except Exception:
        _log.info("Model unavailable for the read summary", exc_info=True)
        answer = _fallback_answer(rows, target)
    return _store(uid, tenant, agent, instruction, target, rows, "succeeded", "read", kind="read", answer=answer, source_total=len(rows),
                  results=[{"index": 0, "ok": True, "message": f"Read {len(rows)} records"}])


def _mail_list(uid, tenant, agent, instruction, target, rows, columns, named, model_call=None):
    """"Fetch products and send them to a@b.com": one email to the named addresses with the records read.

    The addresses were typed by the person asking, so an owner's or admin's request is its own approval
    and goes out straight away; anyone else's waits for an owner or admin like every other batch."""
    from . import email_delivery
    if not rows:
        raise ValueError(f"Read '{target['title']}' in {target['connector']}, but it has no records to send")
    content = email_delivery.records_email(target, rows)
    body = email_delivery.as_text(content)
    drafts = [{"to": address, "name": "", "subject": content["subject"], "body": body[:5000], "table": rows[:60],
               "paragraphs": content.get("paragraphs") or []} for address in named]
    via = email_delivery.channel(uid, tenant)
    with connection() as db:
        role = require_membership(db, uid, tenant)
    approved = role in ("owner", "admin")
    item = _store(uid, tenant, agent, instruction, target, drafts, "queued" if approved else "awaiting_approval", "model" if "AI" in content.get("source", "") else "rules",
                  kind="email", channel={**via, "mode": "named"}, source_total=len(rows),
                  notify=None if approved else ("approval", f"{AGENTS[agent]['name']} needs approval",
                                                 f"Email {len(rows)} records from '{target['title']}' to {', '.join(named)}"))
    if approved:
        with connection() as db:
            db.execute("UPDATE agent_actions SET decided_by=?,decided_at=? WHERE id=?", (uid, _now(), item["id"]))
        item = get(uid, tenant, item["id"])
    return item


def get(uid, tenant, aid):
    with connection() as db:
        require_membership(db, uid, tenant)
        row = db.execute("SELECT * FROM agent_actions WHERE tenant_id=? AND id=?", (tenant, aid)).fetchone()
    if not row:
        raise LookupError("Not found")
    return _view(row)


def list_actions(uid, tenant, limit=50):
    with connection() as db:
        require_membership(db, uid, tenant)
        rows = db.execute("SELECT * FROM agent_actions WHERE tenant_id=? ORDER BY created_at DESC LIMIT ?", (tenant, limit)).fetchall()
    return [_view(r, brief=True) for r in rows]


def update_records(uid, tenant, aid, records):
    item = get(uid, tenant, aid)
    if item["status"] != "awaiting_approval":
        raise ValueError("Only batches waiting for approval can be edited")
    if item["kind"] == "email":
        cleaned = [{"to": str(r.get("to", "")).strip(), "name": str(r.get("name", ""))[:120], "subject": str(r.get("subject", "")).strip()[:200],
                    "body": str(r.get("body", "")).strip()[:5000]} for r in (records if isinstance(records, list) else [])[:STANDING_LIMIT] if isinstance(r, dict)]
        cleaned = [r for r in cleaned if re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[A-Za-z]{2,}", r["to"]) and r["subject"] and r["body"]]
        if not cleaned:
            raise ValueError("Keep at least one email with an address, subject and message")
        with connection() as db:
            db.execute("UPDATE agent_actions SET records=? WHERE tenant_id=? AND id=? AND status='awaiting_approval'", (json.dumps(cleaned), tenant, aid))
        return get(uid, tenant, aid)
    target = next((t for t in targets(uid, tenant) if t["connector_id"] == item["connector_id"] and t["tool"] == item["tool"]), None)
    if target is None:
        raise LookupError("The connected action is no longer available")
    records = records[:MAX_IMPORT] if isinstance(records, list) else []
    cleaned = _clean(records, target["fields"], target["required"])
    if not cleaned:
        raise ValueError("Keep at least one complete record")
    if len(cleaned) < len(records):
        raise ValueError(f"{len(records) - len(cleaned)} of the records miss a required detail or have a value the application does not accept. "
                         f"Needed for each: {_needed(target)}. Fill it in, or remove the record.")
    with connection() as db:
        db.execute("UPDATE agent_actions SET records=? WHERE tenant_id=? AND id=? AND status='awaiting_approval'", (json.dumps(cleaned), tenant, aid))
    return get(uid, tenant, aid)


def decide(uid, tenant, aid, approve, always=False):
    """Approve or reject a batch. With always, the same work in the same system no longer asks."""
    if approve:
        item = get(uid, tenant, aid)
        target = next((t for t in targets(uid, tenant) if t["connector_id"] == item["connector_id"] and t["tool"] == item["tool"]), None) if item["kind"] == "write" else None
        missing = [n for n in (target or {}).get("required") or [] if any(not str(r.get(n) or "").strip() for r in item["records"])]
        if missing:
            from .bulk_import import label_of
            raise ValueError(f"Open this work and fill in {', '.join(label_of(n, target['fields'].get(n, {})) for n in missing)} first. The application needs it.")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Owner or admin approval required")
        row = db.execute("SELECT * FROM agent_actions WHERE tenant_id=? AND id=?", (tenant, aid)).fetchone()
        if not row:
            raise LookupError("Not found")
        if row["status"] != "awaiting_approval":
            raise ValueError("Already decided")
        if approve and always:
            if not _view(row)["can_always_allow"]:
                raise ValueError("Payments, deletions, emails and example data always ask for approval")
            grant_standing(db, uid, tenant, row["connector_id"], row["connector_name"], row["tool"], row["tool_title"])
        db.execute("UPDATE agent_actions SET status=?,decided_by=?,decided_at=? WHERE tenant_id=? AND id=?",
                   ("queued" if approve else "rejected", uid, _now(), tenant, aid))
    return get(uid, tenant, aid)


def retry(uid, tenant, aid, unsure=False):
    """Try the records that were not saved again. Saved ones are never repeated; ones that may have been
    saved only with unsure, after a person looked in the application and did not find them."""
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Owner or admin approval required")
        row = db.execute("SELECT * FROM agent_actions WHERE tenant_id=? AND id=?", (tenant, aid)).fetchone()
        if not row:
            raise LookupError("Not found")
        view = _view(row)
        if not (view["can_retry"] or unsure and view["unsure"] and view["status"] in ("partial", "failed")):
            raise ValueError("There is nothing left to try again in this batch")
        db.execute("""UPDATE agent_actions SET status='queued',results=?,decided_by=?,decided_at=?,available_at=NULL,waits=0,note=NULL,error=NULL,finished_at=NULL
                      WHERE id=?""", (json.dumps([r for r in _settled(json.loads(row["results"])) if r.get("ok") or not unsure]), uid, _now(), aid))
    return get(uid, tenant, aid)


def _recover(db):
    """Batches whose worker stopped half-way (a restart or a deploy) carry on. The record that was being
    saved at that moment is reported instead of sent twice."""
    for row in db.execute("SELECT * FROM agent_actions WHERE status='running' AND COALESCE(heartbeat_at,started_at,0)<?", (_now() - STALE_MS,)).fetchall():
        results = json.loads(row["results"])
        if row["heartbeat_at"] is None:
            # Stopped before interrupted work was tracked: old work must not start again unasked.
            db.execute("UPDATE agent_actions SET status=?,finished_at=?,error=? WHERE id=?",
                       ("partial" if any(r.get("ok") for r in results) else "failed", _now(), "Interrupted by a restart.", row["id"]))
            continue
        index = row["current_index"]
        if index is not None and all(r["index"] != index for r in results):
            results.append({"index": index, "ok": False, "uncertain": True,
                            "message": f"Aadhi restarted while saving this one. Check in {row['connector_name']} whether it was added."})
        db.execute("UPDATE agent_actions SET status='queued',results=?,current_index=NULL WHERE id=? AND status='running'", (json.dumps(results), row["id"]))


def run_due(limit=1):
    """Worker: post approved batches record by record through the connector, one slice at a time."""
    from . import accounts
    ended_plans = accounts.paused_tenants()
    now = _now()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        _recover(db)
        row = db.execute(f"""SELECT * FROM agent_actions WHERE status='queued' AND COALESCE(available_at,0)<=? AND tenant_id NOT IN (SELECT tenant_id FROM tenant_stop) AND tenant_id NOT IN {ended_plans}
                            ORDER BY COALESCE(available_at,decided_at) LIMIT 1""", (now,)).fetchone()
        if not row:
            return False
        db.execute("UPDATE agent_actions SET status='running',started_at=COALESCE(started_at,?),heartbeat_at=?,current_index=NULL,note=NULL WHERE id=? AND status='queued'",
                   (now, now, row["id"]))
    records, results = json.loads(row["records"]), json.loads(row["results"])
    done = {r["index"] for r in results}
    todo = [i for i in range(len(records)) if i not in done]
    waits, ended, slice_started = row["waits"] or 0, None, time.monotonic()
    for count, index in enumerate(todo):
        if count >= SLICE_RECORDS or time.monotonic() - slice_started > SLICE_SECONDS or not accounts.writable(row["tenant_id"]):
            _pause(row["id"], results, _now(), 0, None)
            return True
        with connection() as db:
            db.execute("UPDATE agent_actions SET heartbeat_at=?,current_index=? WHERE id=?", (_now(), index, row["id"]))
        started = time.monotonic()
        try:
            result = _post(row, records[index])
        except (connectors.Busy, OverflowError) as exc:
            # Refused before anything was saved: carry on from this record later.
            waits += 1
            wait = max(getattr(exc, "retry_after", 60), min(900, 15 * 2 ** (waits - 1)))
            if waits <= MAX_WAITS:
                _pause(row["id"], results, _now() + wait * 1000, waits,
                       f"{row['connector_name']} asked Aadhi to slow down. The rest continues by itself; nothing to do.")
                return True
            ended = f"{row['connector_name']} kept asking to slow down. Try the rest again later."
            break
        except connectors.SignInFailed as exc:
            ended = f"{str(exc)[:200]} Update the sign-in under Connect your systems, then try the rest again."
            break
        except connectors.Uncertain as exc:
            result = {"ok": False, "uncertain": True, "message": str(exc)[:300]}
        except Exception as exc:  # noqa: BLE001 - reported on the record
            result = {"ok": False, "message": str(exc)[:300] or "Failed"}
        waits = 0
        results.append({"index": index, **result, "ms": int((time.monotonic() - started) * 1000)})
        with connection() as db:
            db.execute("UPDATE agent_actions SET results=?,heartbeat_at=? WHERE id=?", (json.dumps(results), _now(), row["id"]))
            stopped = db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?", (row["tenant_id"],)).fetchone()
        if stopped:
            ended = "Stopped, because all agents were stopped."
            break
        last = results[-SAME_FAILURES:]
        if len(last) == SAME_FAILURES and (not any(r["ok"] for r in last) or all(r.get("unconfirmed") for r in last) and _none_listed(row, records, results)) and len({r["message"] for r in last}) == 1 and count + 1 < len(todo):
            ended = f"Stopped after {SAME_FAILURES} records were refused for the same reason: {last[0]['message'][:200]}"
            break
    _finish(row, records, results, ended)
    return True


def _none_listed(row, records, results):
    """After a few records without a confirmation: if none of them arrived, stop instead of sending the rest."""
    trial = [dict(r) for r in results]
    try:
        _verify(row, records, trial)
    except Exception:  # noqa: BLE001 - checked again at the end
        return False
    return not any(r["ok"] for r in trial[-SAME_FAILURES:])


def _pause(aid, results, available_at, waits, note):
    with connection() as db:
        db.execute("UPDATE agent_actions SET status='queued',results=?,available_at=?,waits=?,note=?,current_index=NULL WHERE id=?",
                   (json.dumps(results), available_at, waits, note, aid))


def _post(row, record):
    """Save one record (or send one email); the result as the application reported it."""
    if (row["kind"] or "write") == "email":
        outcome = _send_email(row["decided_by"], row["tenant_id"], json.loads(row["channel"]) if row["channel"] else {}, record)
    else:
        outcome = connectors.call_tool(row["decided_by"], row["tenant_id"], row["connector_id"], row["tool"], record, channel="agent")
    structured = outcome.get("structured") or {}
    text = outcome["content"][0]["text"] if outcome.get("content") else ""
    message = structured.get("message") if isinstance(structured, dict) else None
    result = {"ok": not outcome["is_error"], "message": str(message or text or "Done")[:500]}
    if result["ok"] and isinstance(structured, dict) and structured.get("confirmed") is False:
        result["unconfirmed"] = True  # looked up in the application's own list before the batch is called done
    return result


def _words_of(value):
    return " ".join(re.findall(r"\w+", str(value).lower()))


def is_listed(record, rows, required):
    """Whether a record is in a list read from the application, by its required (else its first two) details."""
    keys = [k for k in required if record.get(k) not in (None, "")][:3] or list(record)[:2]
    wanted = [_words_of(record[k]) for k in keys if _words_of(record[k])]
    if not wanted:
        return False
    for row in rows:
        shown = [_words_of(v) for v in row.values()]
        hits = sum(w in shown for w in wanted)
        # Lists rarely show every field: the first detail must be there, and no more than the others may be hidden.
        if wanted[0] in shown and (hits == len(wanted) or hits >= 1 and len(row) <= len(wanted)):
            return True
    return False


def _nearly(record, rows, title):
    first = _words_of(next(iter(record.values()), ""))
    if len(first) > 3 and any(first in _words_of(v) for row in rows for v in row.values()):
        return f" A record with that name is in “{title}”, so it may have been saved."
    if not rows:
        return f" “{title}” shows no records either."
    return f" It is not among the {len(rows)} rows Aadhi read from “{title}” either."


def list_for(uid, tenant, connector_id, title):
    """The list in the same application where records of a form appear ("Add book" and "Books")."""
    from .app_agent import _like, _nouns
    nouns = _nouns(title)
    best, score = None, 0
    for target in targets(uid, tenant):
        if target["connector_id"] != connector_id or target["access"] != "read" or target["tool"] == "read_page":
            continue
        names = _nouns(target["title"])
        value = sum(any(_like(n, t) for t in names) for n in nouns) - 0.1 * len(names)
        if value > score:
            best, score = target, value
    return best


def _verify(row, records, results):
    """Look for the records in the application's own list. What the application did not confirm and what is not
    in its list is never reported as saved."""
    open_ = [r for r in results if r.get("unconfirmed")]
    if not open_:
        return
    rows, listed = [], None
    try:
        listed = list_for(row["decided_by"], row["tenant_id"], row["connector_id"], row["tool_title"])
        if listed:
            rows = read_rows(row["decided_by"], row["tenant_id"], listed)
    except Exception:  # noqa: BLE001 - then nothing is confirmed
        _log.info("Could not read the list back to check saved records", exc_info=True)
        listed = None
    required = next((t["required"] for t in targets(row["decided_by"], row["tenant_id"], enabled_only=False)
                     if t["connector_id"] == row["connector_id"] and t["tool"] == row["tool"]), [])
    for result in open_:
        result.pop("unconfirmed")
        if listed and is_listed(records[result["index"]], rows, required):
            result["message"] = f"Saved. Found in “{listed['title']}”."
            continue
        result.update(ok=False, uncertain=True, message=(result["message"] + (
            _nearly(records[result["index"]], rows, listed["title"]) if listed else " Aadhi found no list to check it in.")
            + f" Please check in {row['connector_name']}.")[:500])


def _finish(row, records, results, ended):
    try:
        _verify(row, records, results)
    except Exception:  # noqa: BLE001 - an unchecked record must not look saved
        _log.warning("Saved records could not be checked", exc_info=True)
        for result in results:
            if result.pop("unconfirmed", None):
                result.update(ok=False, uncertain=True, message=result["message"][:200] + " Aadhi could not check it.")
    item = _view(row)
    posted = sum(r["ok"] for r in results)
    status = "succeeded" if posted == len(records) else ("partial" if posted else "failed")
    problem = ended or next((r["message"] for r in results if not r["ok"]), None)
    with connection() as db:
        db.execute("UPDATE agent_actions SET status=?,results=?,finished_at=?,error=?,note=NULL,current_index=NULL WHERE id=?",
                   (status, json.dumps(results), _now(), problem, row["id"]))
        title = (f"{item['agent_name']} sent {posted} of {len(records)} emails via {(item['channel'] or {}).get('connector', 'email')}"
                 if item["kind"] == "email" else f"{item['agent_name']} posted {posted} of {len(records)} records to {item['connector_name']}")
        body = f"{item['tool_title']}: {item['instruction'][:120]}" + (f" First problem: {problem}" if problem else "")
        notifications.notify(db, row["tenant_id"], "success" if status == "succeeded" else "failure", title, body, "/actions?open=" + row["id"])


def _send_email(uid, tenant, channel, record):
    """Send one approved email through the organization's provider, Aadhi mail, or the sandbox outbox."""
    template, tool = channel.get("template"), channel.get("tool")
    if template in ("platform", "outbox") or channel.get("mode") == "named":
        from . import email_delivery
        if template == "outbox" or not channel.get("connector_id"):
            channel = email_delivery.channel(uid, tenant)  # a provider or Aadhi mail may have been set up since
        if channel.get("template") in ("platform", "outbox"):
            content = {"subject": record["subject"], "title": record["subject"],
                       "paragraphs": record.get("paragraphs") or [p for p in record["body"].split("\n\n") if p.strip()][:12],
                       "table": record.get("table")}
            if not record.get("table"):
                content["paragraphs"] = [p for p in record["body"].split("\n\n") if p.strip()]
            result = email_delivery.send(uid, tenant, record["to"], content, key=f"action:{uuid.uuid4()}", via=channel)
            return {"is_error": not result["ok"], "structured": {"message": result["message"]}}
    if template == "outbox" or not channel.get("connector_id"):
        return {"is_error": False, "structured": {"message": f"Placed in the Aadhi outbox (sandbox) for {record['to']}. Connect an email provider in Integrations to send for real."}}
    if template == "smtp_email":
        arguments = {"to": record["to"], "subject": record["subject"], "body": record["body"]}
    elif template == "rest_resend":
        arguments = {"email": {"from": channel.get("from") or "onboarding@resend.dev", "to": [record["to"]], "subject": record["subject"], "text": record["body"]}}
    elif template == "rest_brevo":
        arguments = {"email": {"sender": {"email": channel.get("from") or "no-reply@example.com"}, "to": [{"email": record["to"], "name": record.get("name") or record["to"]}],
                               "subject": record["subject"], "textContent": record["body"]}}
    elif template == "rest_sendgrid":
        arguments = {"email": {"personalizations": [{"to": [{"email": record["to"]}]}], "from": {"email": channel.get("from") or "no-reply@example.com"},
                               "subject": record["subject"], "content": [{"type": "text/plain", "value": record["body"]}]}}
    elif template == "rest_microsoft_graph":
        arguments = {"message": {"message": {"subject": record["subject"], "body": {"contentType": "Text", "content": record["body"]},
                                             "toRecipients": [{"emailAddress": {"address": record["to"]}}]}, "saveToSentItems": True}}
    else:
        raise ValueError("This email channel is not supported")
    outcome = connectors.call_tool(uid, tenant, channel["connector_id"], tool, arguments, channel="agent")
    if not outcome["is_error"]:
        outcome = {**outcome, "structured": {"message": f"Sent to {record['to']}"}}
    return outcome
