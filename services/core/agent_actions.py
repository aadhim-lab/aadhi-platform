"""Agents acting in a customer's own systems (ERP, CRM, any connected application).

Flow, for every agent (ERP, CRM, sales, HR, procurement or a built agent):
1. A member describes the work ("Generate 5 manufacturing leads in Chennai") and picks a
   connected system and one of its write tools (an API operation or a discovered form).
2. The agent prepares the records with the organization's model, mapped to that tool's
   fields, and the batch waits for approval (Control Tower, Approvals, or the agent page).
3. After an owner or admin approves, the worker posts each record through the connector,
   with the connector's own permissions, rate limit and audit.
4. Everyone in the organization is notified when the batch finishes, and the result of
   every record is kept for Execution Monitoring.
"""
import json
import logging
import random
import re
import time
import uuid

from . import connectors, notifications
from .identity import require_membership
from .storage import connection

_log = logging.getLogger("aadhi.agent_actions")
MAX_RECORDS = 25

AGENTS = {
    "erp": {"name": "ERP Agent", "role": "an ERP operations agent for a manufacturing and trading business", "hints": ["product", "item", "customer", "supplier", "invoice", "order"],
            "suggestions": ["Create 5 new customers from this week's trade-show contacts in Chennai",
                            "Add 3 new suppliers for packaging material in Gujarat",
                            "Create 5 products for the bearings category with realistic prices",
                            "List our customers and email each one about the new price list"]},
    "crm": {"name": "CRM Agent", "role": "a CRM and sales-development agent", "hints": ["lead", "contact", "customer", "opportunit", "deal", "account"],
            "suggestions": ["Generate 5 qualified leads for industrial automation buyers in Tamil Nadu",
                            "Create 3 leads for hospitals in Bengaluru interested in an ERP",
                            "List the existing leads and send each a follow-up email"]},
    "sales": {"name": "Sales Agent", "role": "a sales operations agent", "hints": ["quotation", "quote", "sale", "order", "invoice", "customer"],
              "suggestions": ["Prepare 3 quotations for repeat customers"]},
    "hr": {"name": "HR Agent", "role": "an HR operations agent", "hints": ["employee", "staff", "attendance", "leave", "payroll", "salary"],
           "suggestions": ["Add 2 new employees joining the production team next Monday"]},
    "ops": {"name": "IT & Operations Agent", "role": "an IT and business operations agent working in the customer's own applications "
            "(helpdesk, monitoring, internal tools and SaaS apps)", "hints": ["ticket", "incident", "alert", "task", "request", "issue", "job"],
            "suggestions": ["List the open tickets and tell me which have breached their SLA",
                            "Log incidents for last night's monitoring alerts",
                            "Create 3 tasks for this week's server patching"]},
    "procurement": {"name": "Procurement Agent", "role": "a procurement agent", "hints": ["supplier", "vendor", "purchase", "product", "item"],
                    "suggestions": ["Register 3 alternative suppliers for MS round bar"]},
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
        CREATE INDEX IF NOT EXISTS agent_actions_tenant ON agent_actions(tenant_id, created_at)
        """)
        from .scheduling import add_columns
        add_columns(db, "agent_actions", {"kind": "TEXT NOT NULL DEFAULT 'write'", "channel": "TEXT", "answer": "TEXT", "source_total": "INTEGER"})


def _now():
    return int(time.time() * 1000)


def _view(row):
    item = dict(row)
    item["records"] = json.loads(item["records"])
    item["results"] = json.loads(item["results"])
    item["kind"] = item.get("kind") or "write"
    item["channel"] = json.loads(item["channel"]) if item.get("channel") else None
    item["agent_name"] = AGENTS.get(item["agent"], {}).get("name", item["agent"].title() + " Agent")
    done = [r for r in item["results"] if r.get("ok")]
    item["posted"] = len(done)
    item["total"] = len(item["records"])
    return item


def catalogue():
    return [{"id": key, "name": a["name"], "suggestions": a["suggestions"], "hints": a.get("hints", [])} for key, a in AGENTS.items()]


def targets(uid, tenant, enabled_only=True):
    """Connected systems with write tools an agent can post through."""
    result = []
    for connector in connectors.list_connectors(uid, tenant):
        if connector["status"] != "active":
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


def _fallback(fields, count, seed, required=()):
    rnd = random.Random(seed)
    text = str(seed).lower()
    place = next((c for c in CITIES if c[0].lower() in text), None) or next((c for c in CITIES if c[1].lower() in text), None)
    rows = []
    for i in range(count):
        row = {name: _fallback_value(name, spec, i, rnd, place) for name, spec in fields.items()}
        for name in required:
            if not row.get(name) and name in fields:
                row[name] = _required_default(name, fields[name], i)
        rows.append({k: v for k, v in row.items() if v != ""})
    return rows


def _requested_count(instruction, default=5):
    match = re.search(r"\b(\d{1,2})\b", instruction)
    return max(1, min(MAX_RECORDS, int(match.group(1)))) if match else default


def _generate(agent, instruction, fields, required, count, model_call=None):
    from .ai_gateway import generate
    from .application_factory import parse_json
    from .ai_plans import model_for
    premium = model_for(None)
    call = model_call or (lambda messages: generate(messages, premium, timeout=240, json_output=True, max_tokens=8000))
    described = {name: {k: v for k, v in spec.items() if k in ("description", "enum")} for name, spec in fields.items()}
    system = (f"You are {AGENTS.get(agent, {}).get('role', 'a business operations agent')} preparing records to be posted into the "
              "customer's own business system. Return only a JSON object {\"records\": [...]} with exactly the number of records "
              "requested. Each record is an object whose keys are taken only from the field list given; fill every required field, "
              "use realistic Indian business data unless told otherwise, keep values short, never invent fields, and use only the "
              "listed option values for fields that have options.")
    user = json.dumps({"instruction": instruction, "count": count, "fields": described, "required": required})
    data = parse_json(call([{"role": "system", "content": system}, {"role": "user", "content": user}]))
    records = data.get("records") if isinstance(data, dict) else data
    if not isinstance(records, list) or not records:
        raise ValueError("No records returned")
    return records[:count]


def _number(value, kind):
    """The number in a field that needs one ("1,200" is 1200), or None when it holds no number."""
    try:
        number = float(str(value).replace(",", "").strip())
        return int(number) if kind == "integer" else number if abs(number) != float("inf") and number == number else None
    except (ValueError, OverflowError):
        return None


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


def _requested_count_or_none(instruction):
    match = re.search(r"\b(\d{1,2})\b", instruction)
    return max(1, min(MAX_RECORDS, int(match.group(1)))) if match else None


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


def create(uid, tenant, body, model_call=None):
    from . import ai_plans
    ai_plans.use_tenant(tenant)
    agent = body.get("agent") or "erp"
    if agent not in AGENTS:
        raise ValueError("Unknown agent")
    instruction = (body.get("instruction") or "").strip()
    if not 3 <= len(instruction) <= 2000:
        raise ValueError("Describe what the agent should do")
    available = targets(uid, tenant)
    target = next((t for t in available if t["connector_id"] == body.get("connector_id") and t["tool"] == body.get("tool")), None)
    if target is None and wants_read(instruction):
        # A form that is not enabled yet still tells us which system the person means.
        target = next((t for t in targets(uid, tenant, enabled_only=False) if t["connector_id"] == body.get("connector_id") and t["tool"] == body.get("tool")), None)
    if target is None and not body.get("connector_id") and available:
        target = available[0]  # "auto": the agent picks the action below
    if target is None:
        raise LookupError("Choose a connected system and an enabled action")
    if wants_read(instruction) and target["access"] == "write":
        # "Fetch products and email them to ..." is a read, whichever form was selected.
        target = _read_target(uid, tenant, instruction, target, available)
    if target["access"] == "read":
        return _read(uid, tenant, agent, instruction, target, body, model_call)
    fields, required = target["fields"], target["required"]
    # The agent decides how many records: the number asked for, else what the model returns (default 3).
    asked = _requested_count_or_none(instruction)
    count = max(1, min(MAX_RECORDS, int(body.get("count") or asked or 3)))
    generated_by = "model"
    supplied = body.get("records")
    if isinstance(supplied, list) and supplied:
        records, generated_by = _clean(supplied[:MAX_RECORDS], fields, required), "provided"
    else:
        try:
            records = _clean(_generate(agent, instruction, fields, required, count, model_call), fields, required)
        except Exception:
            _log.info("Model unavailable for agent action; using the rules-based generator", exc_info=True)
            records = []
        if len(records) < count:
            generated_by = "rules" if not records else "model"
            records += _clean(_fallback(fields, count - len(records), seed=instruction, required=required), fields, required)
    if not records:
        raise ValueError("The agent could not prepare records for this form")
    return _store(uid, tenant, agent, instruction, target, records, "awaiting_approval", generated_by, kind="write",
                  notify=("approval", f"{AGENTS[agent]['name']} needs approval",
                          f"{len(records)} records for '{target['title']}' in {target['connector']}: {instruction[:120]}"))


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
           results=None, notify=None):
    aid = str(uuid.uuid4())
    now = _now()
    with connection() as db:
        role = require_membership(db, uid, tenant)
        if role not in ("owner", "admin", "member"):
            raise PermissionError("Not allowed")
        db.execute("""INSERT INTO agent_actions(id,tenant_id,agent,instruction,connector_id,connector_name,tool,tool_title,records,status,
                      generated_by,created_by,created_at,kind,channel,answer,source_total,results,finished_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (aid, tenant, agent, instruction, target["connector_id"], target["connector"], target["tool"], target["title"],
                    json.dumps(records), status, generated_by, uid, now, kind, json.dumps(channel) if channel else None, answer, source_total,
                    json.dumps(results or []), now if status == "succeeded" else None))
        if notify:
            notifications.notify(db, tenant, notify[0], notify[1], notify[2], "/control-tower" if notify[0] == "approval" else "/actions")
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
        limit = _requested_count_or_none(instruction)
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
    return [_view(r) for r in rows]


def update_records(uid, tenant, aid, records):
    item = get(uid, tenant, aid)
    if item["status"] != "awaiting_approval":
        raise ValueError("Only batches waiting for approval can be edited")
    if item["kind"] == "email":
        cleaned = [{"to": str(r.get("to", "")).strip(), "name": str(r.get("name", ""))[:120], "subject": str(r.get("subject", "")).strip()[:200],
                    "body": str(r.get("body", "")).strip()[:5000]} for r in (records if isinstance(records, list) else [])[:MAX_RECORDS] if isinstance(r, dict)]
        cleaned = [r for r in cleaned if re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[A-Za-z]{2,}", r["to"]) and r["subject"] and r["body"]]
        if not cleaned:
            raise ValueError("Keep at least one email with an address, subject and message")
        with connection() as db:
            db.execute("UPDATE agent_actions SET records=? WHERE tenant_id=? AND id=? AND status='awaiting_approval'", (json.dumps(cleaned), tenant, aid))
        return get(uid, tenant, aid)
    target = next((t for t in targets(uid, tenant) if t["connector_id"] == item["connector_id"] and t["tool"] == item["tool"]), None)
    if target is None:
        raise LookupError("The connected action is no longer available")
    cleaned = _clean(records[:MAX_RECORDS] if isinstance(records, list) else [], target["fields"], target["required"])
    if not cleaned:
        raise ValueError("Keep at least one complete record")
    with connection() as db:
        db.execute("UPDATE agent_actions SET records=? WHERE tenant_id=? AND id=? AND status='awaiting_approval'", (json.dumps(cleaned), tenant, aid))
    return get(uid, tenant, aid)


def decide(uid, tenant, aid, approve):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Owner or admin approval required")
        row = db.execute("SELECT status,agent,tool_title FROM agent_actions WHERE tenant_id=? AND id=?", (tenant, aid)).fetchone()
        if not row:
            raise LookupError("Not found")
        if row["status"] != "awaiting_approval":
            raise ValueError("Already decided")
        db.execute("UPDATE agent_actions SET status=?,decided_by=?,decided_at=? WHERE tenant_id=? AND id=?",
                   ("queued" if approve else "rejected", uid, _now(), tenant, aid))
    return get(uid, tenant, aid)


def run_due(limit=1):
    """Worker: post approved batches record by record through the connector."""
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT * FROM agent_actions WHERE status='queued' AND tenant_id NOT IN (SELECT tenant_id FROM tenant_stop)
                            ORDER BY decided_at LIMIT 1""").fetchone()
        if not row:
            return False
        db.execute("UPDATE agent_actions SET status='running',started_at=? WHERE id=? AND status='queued'", (_now(), row["id"]))
    item = _view(row)
    results = []
    for index, record in enumerate(item["records"]):
        started = time.monotonic()
        try:
            if item["kind"] == "email":
                outcome = _send_email(row["decided_by"], row["tenant_id"], item["channel"] or {}, record)
            else:
                outcome = connectors.call_tool(row["decided_by"], row["tenant_id"], row["connector_id"], row["tool"], record, channel="agent")
            structured = outcome.get("structured") or {}
            text = outcome["content"][0]["text"] if outcome.get("content") else ""
            message = structured.get("message") if isinstance(structured, dict) else None
            results.append({"index": index, "ok": not outcome["is_error"], "message": (message or text or "Done")[:300],
                            "ms": int((time.monotonic() - started) * 1000)})
        except Exception as exc:
            results.append({"index": index, "ok": False, "message": str(exc)[:300] or "Failed", "ms": int((time.monotonic() - started) * 1000)})
        with connection() as db:
            db.execute("UPDATE agent_actions SET results=? WHERE id=?", (json.dumps(results), row["id"]))
            stopped = db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?", (row["tenant_id"],)).fetchone()
        if stopped:
            break
    posted = sum(r["ok"] for r in results)
    verb = "sent" if item["kind"] == "email" else "posted"
    status = "succeeded" if posted == len(item["records"]) else ("partial" if posted else "failed")
    first_error = next((r["message"] for r in results if not r["ok"]), None)
    with connection() as db:
        db.execute("UPDATE agent_actions SET status=?,finished_at=?,error=? WHERE id=?", (status, _now(), first_error, row["id"]))
        title = (f"{item['agent_name']} sent {posted} of {len(item['records'])} emails via {(item['channel'] or {}).get('connector', 'email')}"
                 if item["kind"] == "email" else f"{item['agent_name']} posted {posted} of {len(item['records'])} records to {item['connector_name']}")
        body = f"{item['tool_title']}: {item['instruction'][:120]}" + (f" First problem: {first_error}" if first_error else "")
        notifications.notify(db, row["tenant_id"], "success" if status == "succeeded" else "failure", title, body, "/runs")
    return True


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
