"""Run Agent Builder's finance agents on the organization's own systems instead of sample data.

An agent can be given:
- a data source: any connected system's read tool that returns a list (a web app list page, a REST/OData
  endpoint, a Google Sheet, an MCP tool, the sample ERP). Rows are mapped to bills or invoices by their
  column names (payee/vendor, amount/total, due date, invoice number, email...).
- an action channel: RazorpayX payouts for Bill Payment, an email connection for Collections.

Every action still needs approval in Aadhi (or the agent's autopilot limit). Payouts go only to a fund
account recorded on the bill row; a bill without one is approved for manual payment instead.
"""
import json
import re
from datetime import date, datetime, timedelta

from . import connectors

LIST_KEYS = ("records", "items", "data", "rows", "results", "value", "entities", "bills", "invoices")
FIELDS = {
    "payee": ("payee", "vendor", "supplier", "party", "beneficiary", "biller", "name", "company"),
    "customer": ("customer", "client", "party", "account", "company", "name", "buyer"),
    "amount": ("amount due", "balance due", "outstanding", "due amount", "amount", "total", "net amount", "balance", "value", "grand total"),
    "due": ("due date", "due_date", "duedate", "due on", "due", "payment date", "date"),
    "reference": ("invoice no", "invoice number", "invoice_number", "invoice", "bill no", "bill number", "bill", "reference", "ref", "number", "id", "sl", "no"),
    "category": ("category", "type", "expense head", "head"),
    "fund_account": ("fund_account_id", "fund account id", "fund account", "razorpay fund account"),
    "email": ("email", "e-mail", "mail", "contact email", "billing email"),
    "status": ("status", "state"),
    "dispute": ("dispute", "disputed", "note", "remarks", "comment"),
}
PAID = re.compile(r"\b(paid|settled|closed|cancel+ed|void)\b", re.I)


def _rows(value, depth=0):
    """First list of row-like dicts in a tool result."""
    if depth > 4:
        return None
    if isinstance(value, list):
        if value and all(isinstance(v, dict) for v in value[:5]):
            return value
        if len(value) > 1 and all(isinstance(v, list) for v in value[:5]):  # Google Sheets "values": header row + rows
            header = [str(h).strip() for h in value[0]]
            return [dict(zip(header, row)) for row in value[1:]]
        return None
    if isinstance(value, dict):
        for key in LIST_KEYS + tuple(value):
            if key in value:
                found = _rows(value[key], depth + 1)
                if found:
                    return found
    return None


def records_from(result):
    data = result.get("structured")
    if data is None:
        text = "".join(c.get("text", "") for c in result.get("content") or [] if c.get("type") == "text")
        try:
            data = json.loads(text)
        except ValueError:
            data = None
    return _rows(data) or []


def _key(record, field):
    keys = {re.sub(r"[\s_\-.]+", " ", str(k)).strip().lower(): k for k in record}
    for wanted in FIELDS[field]:
        wanted = wanted.replace("_", " ")
        if wanted in keys:
            return keys[wanted]
    for wanted in FIELDS[field]:
        wanted = wanted.replace("_", " ")
        for norm, original in keys.items():
            if wanted in norm.split() or (len(wanted) > 3 and wanted in norm):
                return original
    return None


def _get(record, field):
    key = _key(record, field)
    value = record.get(key) if key is not None else None
    return value.strip() if isinstance(value, str) else value


def money(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if not isinstance(value, str):
        return None
    text = value.replace(",", "").replace("₹", "").replace("INR", "").replace("Rs.", "").replace("Rs", "").strip()
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    return float(match.group(0)) if match else None


def day(value, fallback):
    if isinstance(value, (date, datetime)):
        return value if isinstance(value, date) and not isinstance(value, datetime) else value.date()
    if not isinstance(value, str) or not value.strip():
        return fallback
    text = value.strip()[:20]
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return fallback


def bills_from(records, as_of, source_name):
    bills = []
    for n, record in enumerate(records, 1):
        payee, amount = _get(record, "payee"), money(_get(record, "amount"))
        if not payee or amount is None or amount <= 0:
            continue
        status = str(_get(record, "status") or "")
        if PAID.search(status):
            continue
        reference = str(_get(record, "reference") or f"Row {n}")
        fund = _get(record, "fund_account")
        bills.append({
            "id": f"LIVE-{n}-{re.sub(r'[^A-Za-z0-9]+', '', reference)[:20] or n}", "payee": str(payee)[:120], "category": "vendor",
            "source": source_name, "reference": reference[:120], "amount": round(amount, 2), "previous": None,
            "due_date": day(_get(record, "due"), as_of).isoformat(), "late_fee": 0.0, "payee_verified": True,
            "fund_account_id": str(fund) if fund else None,
        })
    # The same payee, amount and reference twice is a duplicate.
    seen = {}
    for bill in bills:
        key = (bill["payee"].lower(), bill["amount"], bill["reference"].lower())
        if key in seen:
            bill["duplicate_of"] = seen[key]
        else:
            seen[key] = bill["id"]
    return bills


def receivables_from(records, as_of):
    rows = []
    for n, record in enumerate(records, 1):
        customer, amount = _get(record, "customer"), money(_get(record, "amount"))
        if not customer or amount is None or amount <= 0 or PAID.search(str(_get(record, "status") or "")):
            continue
        email = _get(record, "email")
        dispute = _get(record, "dispute")
        dispute = dispute if isinstance(dispute, str) and re.search(r"disput|short|wrong|damag|query", dispute, re.I) else None
        rows.append((str(_get(record, "reference") or f"ROW-{n}")[:40], str(customer)[:120],
                     str(email) if email and "@" in str(email) else None, round(amount, 2),
                     day(_get(record, "due"), as_of - timedelta(days=1)).isoformat(), dispute))
    return rows


def _connector(uid, tenant, connector_id):
    try:
        return connectors.get(uid, tenant, connector_id)
    except LookupError:
        raise ValueError("That connection was not found")


def validate(uid, tenant, key, value):
    """Check an agent's data_source / payout / email setting against the organization's connections."""
    if value is None:
        return None
    if key == "app" and isinstance(value, dict) and value.get("connector_id") is None:
        return {"connector_id": None}  # "no connected application" is a choice too
    if not isinstance(value, dict) or not isinstance(value.get("connector_id"), str):
        raise ValueError("Choose a connected system")
    connector = _connector(uid, tenant, value["connector_id"])
    if connector["status"] != "active":
        raise ValueError(f"{connector['name']} is disabled")
    tools = {t["name"]: t for t in connector["tools"]}
    if key == "app":
        from .app_agent import apps
        if not apps([connector]):
            raise ValueError("Choose an application, not a mailbox, payment account or chat channel")
        return {"connector_id": connector["id"], "connector": connector["name"]}
    if key == "list":
        from . import agent_actions, bulk_import
        target = next((t for t in agent_actions.targets(uid, tenant, enabled_only=False)
                       if t["connector_id"] == connector["id"] and t["tool"] == value.get("tool") and t["access"] == "write"), None)
        if not target:
            raise ValueError("Choose what the rows of the list should be added as")
        found = bulk_import.preview(target, {"url": value.get("url")})  # says now, not at night, when the list cannot be used
        missing = [f["label"] for f in found["fields"] if f["required"] and f["name"] not in found["mapping"]]
        if missing or not found["mapping"]:
            raise ValueError(f"The list has no column for {', '.join(missing) or 'any field of “' + target['title'] + '”'}. Its columns are: {', '.join(found['columns'][:15])}.")
        return {"connector_id": connector["id"], "connector": connector["name"], "tool": target["tool"], "tool_title": target["title"],
                "url": value["url"].strip()}
    if key == "data_source":
        tool = tools.get(value.get("tool"))
        if not tool or tool["access"] != "read":
            raise ValueError("Choose a read tool of that system, for example a list page")
        arguments = value.get("arguments") or {}
        if not isinstance(arguments, dict) or len(json.dumps(arguments)) > 4000:
            raise ValueError("Tool arguments must be a small JSON object")
        return {"connector_id": connector["id"], "connector": connector["name"], "tool": tool["name"],
                "tool_title": tool.get("title") or tool["name"], "arguments": arguments}
    if key == "payout":
        if connector["template"] != "rest_razorpayx":
            raise ValueError("Payouts go through a RazorpayX connection")
        account = str(value.get("account_number") or "").strip()
        if not re.fullmatch(r"[0-9]{6,20}", account):
            raise ValueError("Enter the RazorpayX account number (digits only)")
        if not tools.get("create_payout", {}).get("enabled"):
            raise ValueError("Enable the 'Create payout' tool of the RazorpayX connection in Integrations first")
        return {"connector_id": connector["id"], "connector": connector["name"], "account_number": account}
    if key == "email":
        from .agent_actions import email_channels
        channel = next((c for c in email_channels(uid, tenant) if c["connector_id"] == connector["id"]), None)
        if not channel:
            raise ValueError("Choose a connected email provider")
        if not channel["enabled"]:
            raise ValueError("Enable the send tool of that email connection in Integrations first")
        return {"connector_id": connector["id"], "connector": connector["name"], "template": channel["template"],
                "tool": channel["tool"], "from": channel["from"]}
    raise ValueError("Unknown setting")


def read(uid, tenant, source):
    result = connectors.call_tool(uid, tenant, source["connector_id"], source["tool"], source.get("arguments") or {}, channel="agent")
    if result.get("is_error"):
        text = "".join(c.get("text", "") for c in result.get("content") or [])[:200]
        raise RuntimeError(f"{source['connector']} returned an error: {text}")
    return records_from(result)


def pay(uid, tenant, payout, item):
    """Create one RazorpayX payout for an approved bill. Returns (status, confirmation)."""
    if not item.get("fund_account_id"):
        return "Approved, pay manually", "No payout account on file for this payee"
    amount = int(round(item["amount"] * 100))
    body = {"account_number": payout["account_number"], "fund_account_id": item["fund_account_id"], "amount": amount, "currency": "INR",
            "mode": "IMPS" if item["amount"] <= 500_000 else "NEFT", "purpose": "vendor bill", "queue_if_low_balance": True,
            "reference_id": item["id"][:40], "narration": ("Aadhi " + item["subtitle"])[:30]}
    result = connectors.call_tool(uid, tenant, payout["connector_id"], "create_payout", {"payout": body}, channel="agent")
    data = result.get("structured") or {}
    if result.get("is_error"):
        message = (data.get("error") or {}).get("description") if isinstance(data, dict) else None
        return "Payout failed", (message or "RazorpayX refused the payout")[:200]
    return f"Payout {data.get('status', 'created')}", str(data.get("id") or "created")


def send_reminder(uid, tenant, channel, item):
    from .agent_actions import _send_email
    if not item.get("to"):
        return "Approved, no email address on file", "Add an email column to the source"
    record = {"to": item["to"], "name": item["title"], "subject": f"Payment reminder: {item['subtitle'].split(' · ')[0]}", "body": item["draft"]}
    outcome = _send_email(uid, tenant, channel, record)
    if outcome.get("is_error"):
        return "Email failed", "".join(c.get("text", "") for c in outcome.get("content") or [])[:200] or "The email provider refused it"
    return "Reminder emailed", f"to {item['to']}"
