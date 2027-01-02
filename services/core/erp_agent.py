"""ERP Operations Agent.

Tenant-scoped, immutable ERP datasets and a deterministic operations review:
purchase-order status, goods receipts, invoice three-way match, stock
variance, reorder recommendations and vendor performance. The review is
read-only. Recommended actions are proposals; nothing is sent to an ERP.
"""
import contextvars
import hashlib
import json
import uuid
from collections import defaultdict
from datetime import date

from .identity import require_membership
from .storage import connection

current_tenant = contextvars.ContextVar("aadhi_current_tenant", default=None)

PRICE_TOLERANCE = 0.02
MAX_ROWS = 2000
MAX_BYTES = 1_000_000

TABLES = {
    "vendors": {"vendor_id": str, "name": str, "category": str, "payment_terms_days": int},
    "items": {"sku": str, "description": str, "category": str, "unit": str, "unit_cost": float,
              "on_hand": int, "counted": int, "reorder_point": int, "reorder_qty": int,
              "lead_time_days": int, "preferred_vendor": str},
    "po_lines": {"po_number": str, "line": str, "vendor_id": str, "sku": str, "qty_ordered": int,
                 "unit_price": float, "order_date": date, "promised_date": date},
    "receipts": {"receipt_id": str, "po_number": str, "line": str, "qty_received": int,
                 "received_date": date},
    "invoice_lines": {"invoice_number": str, "vendor_id": str, "po_number": str, "line": str,
                      "qty_invoiced": int, "unit_price": float, "invoice_date": date},
}
OPTIONAL = {"items": {"counted", "preferred_vendor"}}
REQUIRED_TABLES = ("vendors", "items", "po_lines")


def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS erp_datasets (
            id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id),
            name TEXT NOT NULL, source TEXT NOT NULL, body TEXT NOT NULL,
            digest TEXT NOT NULL, created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("CREATE INDEX IF NOT EXISTS erp_datasets_tenant ON erp_datasets(tenant_id, created_at)")
        db.execute("""CREATE TABLE IF NOT EXISTS erp_requisitions (
            id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id),
            run_id TEXT NOT NULL, sku TEXT NOT NULL, vendor_id TEXT NOT NULL,
            quantity INTEGER NOT NULL, estimated_value DOUBLE PRECISION NOT NULL,
            status TEXT NOT NULL, approved_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (tenant_id, run_id, sku))""")


# ---------------------------------------------------------------- validation

def _value(raw, kind, table, field):
    if kind is str:
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            raw = str(raw)
        if not isinstance(raw, str) or not 1 <= len(raw.strip()) <= 200:
            raise ValueError(f"{table}.{field} must be text up to 200 characters")
        return raw.strip()
    if kind is int:
        if isinstance(raw, str) and raw.strip().lstrip("-").isdigit():
            raw = int(raw.strip())
        if isinstance(raw, float) and raw.is_integer():
            raw = int(raw)
        if type(raw) is not int or not 0 <= raw <= 1_000_000_000:
            raise ValueError(f"{table}.{field} must be a whole number from 0 to 1000000000")
        return raw
    if kind is float:
        if isinstance(raw, str):
            try:
                raw = float(raw.strip().replace(",", ""))
            except ValueError:
                raise ValueError(f"{table}.{field} must be a number") from None
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not 0 <= raw <= 1e12:
            raise ValueError(f"{table}.{field} must be a non-negative number")
        return round(float(raw), 4)
    if kind is date:
        try:
            return date.fromisoformat(str(raw).strip()[:10]).isoformat()
        except ValueError:
            raise ValueError(f"{table}.{field} must be a date in YYYY-MM-DD format") from None
    raise AssertionError(kind)


def validate_dataset(data):
    """Return a normalised dataset or raise ValueError with a readable reason."""
    if not isinstance(data, dict):
        raise ValueError("Dataset must be an object of tables")
    as_of = _value(data.get("as_of") or date.today().isoformat(), date, "dataset", "as_of")
    company = data.get("company") or "Imported company"
    company = _value(company, str, "dataset", "company")
    result = {"company": company, "currency": "INR", "as_of": as_of}
    currency = data.get("currency") or "INR"
    if not isinstance(currency, str) or not currency.isalpha() or len(currency) != 3:
        raise ValueError("currency must be a three-letter code")
    result["currency"] = currency.upper()
    total = 0
    for table, fields in TABLES.items():
        rows = data.get(table) or []
        if table in REQUIRED_TABLES and not rows:
            raise ValueError(f"The {table} table needs at least one row")
        if not isinstance(rows, list) or len(rows) > MAX_ROWS:
            raise ValueError(f"{table} must be a list of up to {MAX_ROWS} rows")
        total += len(rows)
        clean = []
        for index, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                raise ValueError(f"{table} row {index} must be an object")
            item = {}
            for field, kind in fields.items():
                if row.get(field) in (None, "") and field in OPTIONAL.get(table, ()):
                    continue
                if field not in row:
                    raise ValueError(f"{table} row {index} is missing {field}")
                try:
                    item[field] = _value(row[field], kind, table, field)
                except ValueError as error:
                    raise ValueError(f"{error} (row {index})") from None
            clean.append(item)
        result[table] = clean
    _check_keys(result)
    return result


def _unique(rows, key, table):
    seen = set()
    for row in rows:
        value = tuple(row[k] for k in key)
        if value in seen:
            raise ValueError(f"Duplicate {table} key {'/'.join(value)}")
        seen.add(value)
    return seen


def _check_keys(data):
    vendors = {v for (v,) in _unique(data["vendors"], ("vendor_id",), "vendors")}
    skus = {s for (s,) in _unique(data["items"], ("sku",), "items")}
    lines = _unique(data["po_lines"], ("po_number", "line"), "po_lines")
    _unique(data["receipts"], ("receipt_id",), "receipts")
    for row in data["po_lines"]:
        if row["vendor_id"] not in vendors:
            raise ValueError(f"PO {row['po_number']} line {row['line']} references unknown vendor {row['vendor_id']}")
        if row["sku"] not in skus:
            raise ValueError(f"PO {row['po_number']} line {row['line']} references unknown SKU {row['sku']}")
    for row in data["receipts"]:
        if (row["po_number"], row["line"]) not in lines:
            raise ValueError(f"Receipt {row['receipt_id']} references unknown PO line {row['po_number']}/{row['line']}")
    for item in data["items"]:
        if item.get("preferred_vendor") and item["preferred_vendor"] not in vendors:
            raise ValueError(f"Item {item['sku']} has unknown preferred vendor {item['preferred_vendor']}")


def _digest(body):
    return hashlib.sha256(body.encode()).hexdigest()


# ---------------------------------------------------------------- storage

def save_dataset(uid, tenant, name, data, source="import"):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        raise ValueError("Dataset name must be 1 to 120 characters")
    clean = validate_dataset(data)
    body = json.dumps(clean, sort_keys=True, separators=(",", ":"))
    if len(body) > MAX_BYTES:
        raise ValueError("Dataset is larger than 1 MB")
    dataset_id = str(uuid.uuid4())
    with connection() as db:
        require_membership(db, uid, tenant)
        db.execute("INSERT INTO erp_datasets(id,tenant_id,name,source,body,digest,created_by) VALUES (?,?,?,?,?,?,?)",
                   (dataset_id, tenant, name.strip(), source, body, _digest(body), uid))
    return {"id": dataset_id, "name": name.strip(), "source": source, "digest": _digest(body),
            "summary": _summary(clean)}


def _summary(data):
    return {"company": data["company"], "as_of": data["as_of"], "currency": data["currency"],
            **{table: len(data[table]) for table in TABLES}}


def list_datasets(uid, tenant):
    with connection() as db:
        require_membership(db, uid, tenant)
        rows = db.execute("SELECT id,name,source,body,digest,created_at FROM erp_datasets WHERE tenant_id=? ORDER BY created_at DESC, id LIMIT 50", (tenant,)).fetchall()
    return [{"id": r["id"], "name": r["name"], "source": r["source"], "digest": r["digest"],
             "created_at": r["created_at"], "summary": _summary(json.loads(r["body"]))} for r in rows]


def get_dataset(uid, tenant, dataset_id):
    with connection() as db:
        require_membership(db, uid, tenant)
        row = db.execute("SELECT id,name,source,body,digest FROM erp_datasets WHERE id=? AND tenant_id=?", (dataset_id, tenant)).fetchone()
    if not row:
        raise LookupError("Dataset not found")
    return {"id": row["id"], "name": row["name"], "source": row["source"], "digest": row["digest"],
            "data": json.loads(row["body"])}


def _load_for_task(dataset_id, digest):
    tenant = current_tenant.get()
    if not tenant:
        raise ValueError("ERP dataset requires a tenant context")
    with connection() as db:
        row = db.execute("SELECT body,digest FROM erp_datasets WHERE id=? AND tenant_id=?", (dataset_id, tenant)).fetchone()
    if not row or row["digest"] != digest or _digest(row["body"]) != digest:
        raise ValueError("The approved ERP dataset is unavailable or has changed")
    return json.loads(row["body"])


# ---------------------------------------------------------------- analysis

def _days(later, earlier):
    return (date.fromisoformat(later) - date.fromisoformat(earlier)).days


def analyse(data, question=""):
    """Deterministic operations review over a validated dataset."""
    as_of = data["as_of"]
    vendors = {v["vendor_id"]: v for v in data["vendors"]}
    items = {i["sku"]: i for i in data["items"]}
    received = defaultdict(int)
    last_receipt = {}
    for r in data["receipts"]:
        key = (r["po_number"], r["line"])
        received[key] += r["qty_received"]
        last_receipt[key] = max(last_receipt.get(key, r["received_date"]), r["received_date"])
    po_index = {(p["po_number"], p["line"]): p for p in data["po_lines"]}

    # Purchase-order lines and receipts
    po_rows = []
    incoming = defaultdict(int)
    vendor_stats = defaultdict(lambda: {"lines": 0, "due": 0, "on_time": 0, "spend": 0.0, "exceptions": 0, "exception_value": 0.0, "overdue": 0})
    for p in data["po_lines"]:
        key = (p["po_number"], p["line"])
        got = received[key]
        outstanding = max(0, p["qty_ordered"] - got)
        status = "over_received" if got > p["qty_ordered"] else "complete" if got == p["qty_ordered"] else "partially_received" if got else "open"
        overdue_days = _days(as_of, p["promised_date"]) if outstanding and as_of > p["promised_date"] else 0
        incoming[p["sku"]] += outstanding
        value = p["qty_ordered"] * p["unit_price"]
        stats = vendor_stats[p["vendor_id"]]
        stats["lines"] += 1
        stats["spend"] += value
        if status in ("complete", "over_received"):
            stats["due"] += 1
            if last_receipt[key] <= p["promised_date"]:
                stats["on_time"] += 1
        elif as_of > p["promised_date"]:
            stats["due"] += 1
            stats["overdue"] += 1
        po_rows.append({
            "po_number": p["po_number"], "line": p["line"], "vendor_id": p["vendor_id"],
            "vendor": vendors[p["vendor_id"]]["name"], "sku": p["sku"],
            "description": items[p["sku"]]["description"], "ordered": p["qty_ordered"], "received": got,
            "outstanding": outstanding, "unit_price": p["unit_price"],
            "open_value": round(outstanding * p["unit_price"], 2), "promised_date": p["promised_date"],
            "overdue_days": overdue_days, "status": "overdue" if overdue_days else status,
        })

    # Invoice three-way match
    invoice_rows = []
    invoiced = defaultdict(int)
    seen_invoice_lines = set()
    for inv in data["invoice_lines"]:
        key = (inv["po_number"], inv["line"])
        po = po_index.get(key)
        issues = []
        risk = 0.0
        amount = inv["qty_invoiced"] * inv["unit_price"]
        dup_key = (inv["vendor_id"], inv["invoice_number"], inv["po_number"], inv["line"])
        duplicate = dup_key in seen_invoice_lines
        seen_invoice_lines.add(dup_key)
        if duplicate:
            issues.append("Duplicate of an invoice line already billed")
            risk += amount
        elif not po:
            issues.append("No matching purchase order")
            risk += amount
        else:
            if po["vendor_id"] != inv["vendor_id"]:
                issues.append("Vendor differs from purchase order")
                risk += amount
            invoiced[key] += inv["qty_invoiced"]
            over = invoiced[key] - received[key]
            if over > 0:
                billed_unreceived = min(over, inv["qty_invoiced"])
                issues.append(f"Billed {billed_unreceived} more than received")
                risk += billed_unreceived * inv["unit_price"]
            if po["unit_price"] and abs(inv["unit_price"] - po["unit_price"]) / po["unit_price"] > PRICE_TOLERANCE:
                diff = inv["unit_price"] - po["unit_price"]
                issues.append(f"Price {'above' if diff > 0 else 'below'} PO by {abs(diff) / po['unit_price']:.1%}")
                if diff > 0:
                    risk += diff * inv["qty_invoiced"]
        vendor = vendors.get(inv["vendor_id"], {"name": inv["vendor_id"]})
        if issues and inv["vendor_id"] in vendor_stats:
            vendor_stats[inv["vendor_id"]]["exceptions"] += 1
            vendor_stats[inv["vendor_id"]]["exception_value"] += risk
        invoice_rows.append({
            "invoice_number": inv["invoice_number"], "vendor_id": inv["vendor_id"], "vendor": vendor["name"],
            "po_number": inv["po_number"], "line": inv["line"], "quantity": inv["qty_invoiced"],
            "unit_price": inv["unit_price"], "po_unit_price": po["unit_price"] if po else None,
            "received": received[key] if po else 0, "amount": round(amount, 2),
            "status": "exception" if issues else "matched", "issues": issues,
            "amount_at_risk": round(risk, 2), "invoice_date": inv["invoice_date"],
        })

    # Inventory variance and reorder recommendations
    stock_rows = []
    reorders = []
    for item in data["items"]:
        counted = item.get("counted", item["on_hand"])
        variance = counted - item["on_hand"]
        available = counted
        projected = available + incoming[item["sku"]]
        below = available <= item["reorder_point"]
        status = "stock_out" if available == 0 else "below_reorder_point" if below else "healthy"
        stock_rows.append({
            "sku": item["sku"], "description": item["description"], "category": item["category"],
            "unit": item["unit"], "system_qty": item["on_hand"], "counted_qty": counted,
            "variance": variance, "variance_value": round(variance * item["unit_cost"], 2),
            "incoming": incoming[item["sku"]], "reorder_point": item["reorder_point"],
            "stock_value": round(counted * item["unit_cost"], 2), "status": status,
        })
        if below and projected <= item["reorder_point"]:
            shortfall = item["reorder_point"] - projected + 1
            quantity = item["reorder_qty"] * max(1, -(-shortfall // item["reorder_qty"])) if item["reorder_qty"] else shortfall
            vendor_id = item.get("preferred_vendor") or _last_vendor(data["po_lines"], item["sku"])
            reorders.append({
                "sku": item["sku"], "description": item["description"], "available": available,
                "incoming": incoming[item["sku"]], "reorder_point": item["reorder_point"],
                "quantity": quantity, "unit": item["unit"], "vendor_id": vendor_id,
                "vendor": vendors[vendor_id]["name"] if vendor_id in vendors else "Select vendor",
                "estimated_value": round(quantity * item["unit_cost"], 2),
                "needed_by": item["lead_time_days"],
                "reason": "Stock-out" if available == 0 else f"{available} {item['unit']} left against a reorder point of {item['reorder_point']}",
            })

    scorecard = []
    for vendor_id, s in vendor_stats.items():
        scorecard.append({
            "vendor_id": vendor_id, "vendor": vendors[vendor_id]["name"], "category": vendors[vendor_id]["category"],
            "po_lines": s["lines"], "spend": round(s["spend"], 2),
            "on_time_pct": round(100 * s["on_time"] / s["due"], 1) if s["due"] else None,
            "overdue_lines": s["overdue"], "invoice_exceptions": s["exceptions"],
            "exception_value": round(s["exception_value"], 2),
        })
    scorecard.sort(key=lambda v: (-(v["invoice_exceptions"] + v["overdue_lines"]), -v["spend"]))

    spend = defaultdict(float)
    for p in data["po_lines"]:
        spend[items[p["sku"]]["category"]] += p["qty_ordered"] * p["unit_price"]

    exceptions = [r for r in invoice_rows if r["status"] == "exception"]
    overdue = sorted((r for r in po_rows if r["overdue_days"]), key=lambda r: -r["open_value"])
    due = sum(s["due"] for s in vendor_stats.values())
    kpis = {
        "open_po_value": round(sum(r["open_value"] for r in po_rows), 2),
        "open_po_lines": sum(1 for r in po_rows if r["outstanding"]),
        "overdue_lines": len(overdue),
        "overdue_value": round(sum(r["open_value"] for r in overdue), 2),
        "invoices_checked": len({(r["vendor_id"], r["invoice_number"]) for r in invoice_rows}),
        "invoice_exceptions": len(exceptions),
        "amount_at_risk": round(sum(r["amount_at_risk"] for r in exceptions), 2),
        "matched_value": round(sum(r["amount"] for r in invoice_rows if r["status"] == "matched"), 2),
        "stock_value": round(sum(r["stock_value"] for r in stock_rows), 2),
        "items_below_reorder": sum(1 for r in stock_rows if r["status"] != "healthy"),
        "stock_variance_value": round(sum(r["variance_value"] for r in stock_rows), 2),
        "reorder_value": round(sum(r["estimated_value"] for r in reorders), 2),
        "on_time_pct": round(100 * sum(s["on_time"] for s in vendor_stats.values()) / due, 1) if due else None,
    }
    actions = _actions(exceptions, overdue, reorders, stock_rows, data["currency"])
    return {
        "scope": "erp_operations_review", "source": "tenant_dataset", "read_only": True,
        "company": data["company"], "as_of": as_of, "currency": data["currency"],
        "question": question, "kpis": kpis, "actions": actions,
        "purchase_orders": sorted(po_rows, key=lambda r: (-r["overdue_days"], r["po_number"], r["line"])),
        "invoices": sorted(invoice_rows, key=lambda r: (r["status"] != "exception", -r["amount_at_risk"], r["invoice_number"])),
        "inventory": sorted(stock_rows, key=lambda r: ({"stock_out": 0, "below_reorder_point": 1}.get(r["status"], 2), -abs(r["variance_value"]))),
        "reorders": sorted(reorders, key=lambda r: (r["available"] > 0, -r["estimated_value"])),
        "vendors": scorecard,
        "spend_by_category": [{"category": k, "value": round(v, 2)} for k, v in sorted(spend.items(), key=lambda kv: -kv[1])],
        "counts": {"po_lines": len(po_rows), "invoice_lines": len(invoice_rows), "items": len(stock_rows), "vendors": len(scorecard)},
    }


def _last_vendor(po_lines, sku):
    lines = sorted((p for p in po_lines if p["sku"] == sku), key=lambda p: p["order_date"])
    return lines[-1]["vendor_id"] if lines else ""


def _indian(value):
    sign, digits = ("-" if value < 0 else ""), str(int(round(abs(value))))
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return sign + ",".join(groups + [tail])


def _money(value, currency):
    if currency == "INR":
        return ("-" if value < 0 else "") + "₹" + _indian(abs(value))
    return f"{currency} {value:,.0f}"


def _actions(exceptions, overdue, reorders, stock, currency):
    actions = []
    for r in sorted(exceptions, key=lambda r: -r["amount_at_risk"])[:5]:
        actions.append({"priority": "high" if r["amount_at_risk"] >= 10000 else "medium", "type": "hold_payment",
                        "title": f"Hold payment on invoice {r['invoice_number']} from {r['vendor']}",
                        "detail": "; ".join(r["issues"]) + f". {_money(r['amount_at_risk'], currency)} at risk."})
    for r in reorders[:5]:
        actions.append({"priority": "high" if r["available"] == 0 else "medium", "type": "raise_requisition",
                        "title": f"Raise a requisition for {r['sku']} ({r['quantity']:,} {r['unit']})",
                        "detail": f"{r['reason']}. Suggested vendor {r['vendor']}, about {_money(r['estimated_value'], currency)}."})
    for r in overdue[:4]:
        actions.append({"priority": "high" if r["overdue_days"] > 7 else "medium", "type": "expedite",
                        "title": f"Expedite {r['po_number']} line {r['line']} with {r['vendor']}",
                        "detail": f"{r['outstanding']} units of {r['sku']} are {r['overdue_days']} days late ({_money(r['open_value'], currency)} open)."})
    for r in sorted((s for s in stock if s["variance"]), key=lambda s: -abs(s["variance_value"]))[:3]:
        actions.append({"priority": "medium" if abs(r["variance_value"]) >= 5000 else "low", "type": "investigate_variance",
                        "title": f"Investigate the stock count for {r['sku']}",
                        "detail": f"Counted {r['counted_qty']} against {r['system_qty']} in the system ({_money(r['variance_value'], currency)})."})
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(actions, key=lambda a: order[a["priority"]])


def narrative(review, model_call=None):
    """Executive summary. Uses the model when available, otherwise a deterministic summary."""
    k = review["kpis"]
    c = review["currency"]
    facts = [
        f"{review['company']}, position as of {review['as_of']}.",
        f"Open purchase orders: {k['open_po_lines']} lines worth {_money(k['open_po_value'], c)}; {k['overdue_lines']} lines are overdue ({_money(k['overdue_value'], c)}).",
        f"Invoices: {k['invoices_checked']} checked, {k['invoice_exceptions']} lines failed the three-way match with {_money(k['amount_at_risk'], c)} at risk.",
        f"Inventory: {k['items_below_reorder']} items at or below reorder point; count variance {_money(k['stock_variance_value'], c)}; recommended replenishment {_money(k['reorder_value'], c)}.",
    ]
    if k["on_time_pct"] is not None:
        facts.append(f"Vendor on-time delivery: {k['on_time_pct']}%.")
    fallback = " ".join(facts)
    if model_call is None:
        return {"text": fallback, "generated_by": "rules"}
    try:
        prompt = {
            "question": review.get("question") or "Summarise the procurement, payables and inventory position.",
            "facts": facts, "top_actions": [a["title"] + ": " + a["detail"] for a in review["actions"][:6]],
            "vendors": review["vendors"][:5],
        }
        text = model_call([
            {"role": "system", "content": "You are an ERP operations analyst. Answer the question in 4 to 6 short sentences for a finance and operations leader, using only the supplied facts and figures. Do not invent numbers. Plain text, no markdown headings."},
            {"role": "user", "content": json.dumps(prompt)},
        ])
        text = text.split("</think>")[-1].strip()
        if not 20 <= len(text) <= 4000:
            raise ValueError("Unexpected summary length")
        return {"text": text, "generated_by": "model"}
    except Exception:
        return {"text": fallback, "generated_by": "rules"}


# ---------------------------------------------------------------- capability

def parse_task(task):
    if not isinstance(task, str) or len(task) > 4000:
        raise ValueError("Invalid ERP task")
    body = json.loads(task)
    if not isinstance(body, dict) or set(body) - {"dataset_id", "digest", "question"} or not {"dataset_id", "digest"} <= set(body):
        raise ValueError("ERP review needs dataset_id and digest")
    question = body.get("question", "")
    if not isinstance(question, str) or len(question) > 1000:
        raise ValueError("Question must be up to 1000 characters")
    if not all(isinstance(body[k], str) and 1 <= len(body[k]) <= 100 for k in ("dataset_id", "digest")):
        raise ValueError("Invalid dataset reference")
    return body["dataset_id"], body["digest"], question.strip()


def is_review_task(task):
    try:
        return isinstance(json.loads(task), dict)
    except (TypeError, ValueError):
        return False


def validate_review_task(task):
    dataset_id, digest, _ = parse_task(task)
    _load_for_task(dataset_id, digest)


def operations_review(task, model_call=None):
    dataset_id, digest, question = parse_task(task)
    review = analyse(_load_for_task(dataset_id, digest), question)
    review["dataset_id"] = dataset_id
    review["digest"] = digest
    if model_call is None:
        from .ai_gateway import generate
        model_call = lambda messages: generate(messages, timeout=120)
    review["summary"] = narrative(review, model_call)
    return review


# ---------------------------------------------------------------- requisitions

def approve_requisitions(uid, tenant, run_id, skus):
    """Record approved purchase requisitions from a completed review run (internal, reversible)."""
    if not isinstance(skus, list) or not 1 <= len(skus) <= 100 or len(set(skus)) != len(skus):
        raise ValueError("Select 1 to 100 distinct items")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db, uid, tenant) not in ("owner", "admin"):
            raise PermissionError("Administrator required")
        row = db.execute("SELECT results,status FROM execution_queue WHERE id=? AND tenant_id=?", (run_id, tenant)).fetchone()
        if not row or row["status"] != "succeeded":
            raise LookupError("Completed ERP review run not found")
        reviews = [r for r in json.loads(row["results"]) if isinstance(r, dict) and r.get("scope") == "erp_operations_review"]
        if not reviews:
            raise LookupError("Completed ERP review run not found")
        recommended = {r["sku"]: r for r in reviews[-1]["reorders"]}
        missing = [s for s in skus if s not in recommended]
        if missing:
            raise ValueError("Items were not recommended in this review: " + ", ".join(missing[:5]))
        created = []
        for sku in skus:
            r = recommended[sku]
            if db.execute("SELECT 1 FROM erp_requisitions WHERE tenant_id=? AND run_id=? AND sku=?", (tenant, run_id, sku)).fetchone():
                continue
            rid = "PR-" + uuid.uuid4().hex[:8].upper()
            db.execute("INSERT INTO erp_requisitions(id,tenant_id,run_id,sku,vendor_id,quantity,estimated_value,status,approved_by) VALUES (?,?,?,?,?,?,?,?,?)",
                       (rid, tenant, run_id, sku, r["vendor_id"], r["quantity"], r["estimated_value"], "approved", uid))
            created.append(rid)
    return {"created": created, "requisitions": list_requisitions(uid, tenant)}


def list_requisitions(uid, tenant):
    with connection() as db:
        require_membership(db, uid, tenant)
        rows = db.execute("""SELECT r.id,r.run_id,r.sku,r.vendor_id,r.quantity,r.estimated_value,r.status,r.created_at,u.email AS approved_by
            FROM erp_requisitions r JOIN users u ON u.id=r.approved_by WHERE r.tenant_id=? ORDER BY r.created_at DESC, r.id LIMIT 200""", (tenant,)).fetchall()
    return [dict(r) for r in rows]
