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
    "erp": {"name": "ERP Agent", "role": "an ERP operations agent for a manufacturing and trading business",
            "suggestions": ["Create 5 new customers from this week's trade-show contacts in Chennai",
                            "Add 3 new suppliers for packaging material in Gujarat",
                            "Create 5 products for the bearings category with realistic prices"]},
    "crm": {"name": "CRM Agent", "role": "a CRM and sales-development agent",
            "suggestions": ["Generate 5 qualified leads for industrial automation buyers in Tamil Nadu",
                            "Create 3 leads for hospitals in Bengaluru interested in an ERP"]},
    "sales": {"name": "Sales Agent", "role": "a sales operations agent",
              "suggestions": ["Prepare 3 quotations for repeat customers"]},
    "hr": {"name": "HR Agent", "role": "an HR operations agent",
           "suggestions": ["Add 2 new employees joining the production team next Monday"]},
    "procurement": {"name": "Procurement Agent", "role": "a procurement agent",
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


def _now():
    return int(time.time() * 1000)


def _view(row):
    item = dict(row)
    item["records"] = json.loads(item["records"])
    item["results"] = json.loads(item["results"])
    item["agent_name"] = AGENTS.get(item["agent"], {}).get("name", item["agent"].title() + " Agent")
    done = [r for r in item["results"] if r.get("ok")]
    item["posted"] = len(done)
    item["total"] = len(item["records"])
    return item


def catalogue():
    return [{"id": key, "name": a["name"], "suggestions": a["suggestions"]} for key, a in AGENTS.items()]


def targets(uid, tenant, enabled_only=True):
    """Connected systems with write tools an agent can post through."""
    result = []
    for connector in connectors.list_connectors(uid, tenant):
        if connector["status"] != "active":
            continue
        detail = connectors.get(uid, tenant, connector["id"])
        for tool in detail["tools"]:
            if tool["access"] != "write" or (enabled_only and not tool["enabled"]):
                continue
            schema = tool.get("input_schema", {})
            result.append({"connector_id": connector["id"], "connector": connector["name"], "category": connector["category"],
                           "tool": tool["name"], "title": tool.get("title") or tool["name"], "enabled": tool["enabled"],
                           "fields": schema.get("properties", {}), "required": schema.get("required", [])})
    return result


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
            row[name] = value
        if all(row.get(r) for r in required) and row:
            cleaned.append(row)
    return cleaned


def create(uid, tenant, body, model_call=None):
    from . import ai_plans
    ai_plans.use_tenant(tenant)
    agent = body.get("agent") or "erp"
    if agent not in AGENTS:
        raise ValueError("Unknown agent")
    instruction = (body.get("instruction") or "").strip()
    if not 3 <= len(instruction) <= 2000:
        raise ValueError("Describe what the agent should do")
    target = next((t for t in targets(uid, tenant) if t["connector_id"] == body.get("connector_id") and t["tool"] == body.get("tool")), None)
    if target is None:
        raise LookupError("Choose a connected system and an enabled write action")
    fields, required = target["fields"], target["required"]
    count = max(1, min(MAX_RECORDS, int(body.get("count") or _requested_count(instruction))))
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
    aid = str(uuid.uuid4())
    with connection() as db:
        role = require_membership(db, uid, tenant)
        if role not in ("owner", "admin", "member"):
            raise PermissionError("Not allowed")
        db.execute("""INSERT INTO agent_actions(id,tenant_id,agent,instruction,connector_id,connector_name,tool,tool_title,records,status,
                      generated_by,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (aid, tenant, agent, instruction, target["connector_id"], target["connector"], target["tool"], target["title"],
                    json.dumps(records), "awaiting_approval", generated_by, uid, _now()))
        notifications.notify(db, tenant, "approval", f"{AGENTS[agent]['name']} needs approval",
                             f"{len(records)} records for '{target['title']}' in {target['connector']}: {instruction[:120]}", "/control-tower")
    return get(uid, tenant, aid)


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
    status = "succeeded" if posted == len(item["records"]) else ("partial" if posted else "failed")
    first_error = next((r["message"] for r in results if not r["ok"]), None)
    with connection() as db:
        db.execute("UPDATE agent_actions SET status=?,finished_at=?,error=? WHERE id=?", (status, _now(), first_error, row["id"]))
        title = f"{item['agent_name']} posted {posted} of {len(item['records'])} records to {item['connector_name']}"
        body = f"{item['tool_title']}: {item['instruction'][:120]}" + (f" First problem: {first_error}" if first_error else "")
        notifications.notify(db, row["tenant_id"], "success" if status == "succeeded" else "failure", title, body, "/runs")
    return True
