"""Built-in sandbox ERP connector.

Deterministic synthetic data so agents, the workspace and external AI clients
can exercise connector flows without customer credentials. Requisitions
created here are stored per tenant and are never sent anywhere.
"""
import json
import time
import uuid

SUPPLIERS = [
    {"id": "SUP-100", "name": "Northwind Components", "country": "DE", "rating": "A", "payment_terms": "Net 30"},
    {"id": "SUP-200", "name": "Contoso Industrial", "country": "US", "rating": "B", "payment_terms": "Net 45"},
    {"id": "SUP-300", "name": "Fabrikam Packaging", "country": "IN", "rating": "A", "payment_terms": "Net 30"},
]

INVENTORY = [
    {"sku": "SKU-1001", "description": "Servo motor 400W", "on_hand": 42, "reorder_point": 30, "unit_cost": 189.0, "warehouse": "BER-1"},
    {"sku": "SKU-1002", "description": "Control board rev C", "on_hand": 12, "reorder_point": 25, "unit_cost": 74.5, "warehouse": "BER-1"},
    {"sku": "SKU-1003", "description": "Aluminium housing", "on_hand": 310, "reorder_point": 120, "unit_cost": 11.2, "warehouse": "PUN-2"},
    {"sku": "SKU-1004", "description": "Shipping carton L", "on_hand": 58, "reorder_point": 200, "unit_cost": 0.9, "warehouse": "PUN-2"},
    {"sku": "SKU-1005", "description": "Wiring harness 2m", "on_hand": 0, "reorder_point": 40, "unit_cost": 6.4, "warehouse": "DAL-1"},
]

PURCHASE_ORDERS = [
    {"id": "PO-4500001", "supplier_id": "SUP-100", "status": "open", "currency": "EUR", "created": "2026-11-18",
     "lines": [{"line": 10, "sku": "SKU-1001", "ordered": 20, "received": 12, "invoiced": 12, "unit_price": 185.0, "invoice_price": 185.0}]},
    {"id": "PO-4500002", "supplier_id": "SUP-200", "status": "approved", "currency": "USD", "created": "2026-11-24",
     "lines": [{"line": 10, "sku": "SKU-1002", "ordered": 50, "received": 50, "invoiced": 52, "unit_price": 72.0, "invoice_price": 72.0},
               {"line": 20, "sku": "SKU-1005", "ordered": 100, "received": 60, "invoiced": 60, "unit_price": 6.1, "invoice_price": 6.4}]},
    {"id": "PO-4500003", "supplier_id": "SUP-300", "status": "closed", "currency": "INR", "created": "2026-10-30",
     "lines": [{"line": 10, "sku": "SKU-1004", "ordered": 1000, "received": 1000, "invoiced": 1000, "unit_price": 0.88, "invoice_price": 0.88}]},
    {"id": "PO-4500004", "supplier_id": "SUP-100", "status": "pending_approval", "currency": "EUR", "created": "2026-12-08",
     "lines": [{"line": 10, "sku": "SKU-1003", "ordered": 400, "received": 0, "invoiced": 0, "unit_price": 11.0, "invoice_price": None}]},
    {"id": "PO-4500005", "supplier_id": "SUP-200", "status": "open", "currency": "USD", "created": "2026-12-11",
     "lines": [{"line": 10, "sku": "SKU-1002", "ordered": 30, "received": 0, "invoiced": 0, "unit_price": 73.5, "invoice_price": None}]},
]

TOOLS = [
    {"name": "list_purchase_orders", "title": "List purchase orders", "access": "read",
     "description": "List purchase orders with totals. Optionally filter by status or supplier.",
     "input_schema": {"type": "object", "properties": {
         "status": {"type": "string", "enum": ["open", "approved", "closed", "pending_approval"]},
         "supplier_id": {"type": "string"}}, "additionalProperties": False}},
    {"name": "get_purchase_order", "title": "Get purchase order", "access": "read",
     "description": "Read one purchase order with its lines.",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"], "additionalProperties": False}},
    {"name": "get_inventory", "title": "List stock levels", "access": "read", "list": {"columns": ["sku", "description", "on_hand", "reorder_point", "below_reorder", "unit_cost", "warehouse"]},
     "description": "Stock on hand per SKU and whether it is below its reorder point.",
     "input_schema": {"type": "object", "properties": {"sku": {"type": "string"}, "below_reorder_only": {"type": "boolean"}}, "additionalProperties": False}},
    {"name": "list_suppliers", "title": "List suppliers", "access": "read",
     "description": "Supplier master data with rating and payment terms.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "three_way_match", "title": "Three-way match", "access": "read",
     "description": "Compare ordered, received and invoiced quantities and prices for a purchase order and flag exceptions.",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"], "additionalProperties": False}},
    {"name": "list_requisitions", "title": "List purchase requisitions", "access": "read",
     "description": "Purchase requisitions raised in this sandbox by this organization.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "create_requisition", "title": "Create purchase requisition", "access": "write",
     "description": "Raise a purchase requisition for a SKU. It waits for approval in the ERP; no order is sent.",
     "input_schema": {"type": "object", "properties": {
         "sku": {"type": "string", "enum": [i["sku"] for i in INVENTORY]}, "quantity": {"type": "integer", "minimum": 1, "maximum": 100000},
         "supplier_id": {"type": "string", "enum": [s["id"] for s in SUPPLIERS]}, "note": {"type": "string", "maxLength": 500}},
         "required": ["sku", "quantity"], "additionalProperties": False}},
]


def _po_total(po):
    return round(sum(line["ordered"] * line["unit_price"] for line in po["lines"]), 2)


def _po(identifier):
    for po in PURCHASE_ORDERS:
        if po["id"] == identifier:
            return po
    raise LookupError("Purchase order not found")


def call(db, tenant, connector_id, uid, tool, args):
    if tool == "list_purchase_orders":
        rows = [po for po in PURCHASE_ORDERS
                if (not args.get("status") or po["status"] == args["status"])
                and (not args.get("supplier_id") or po["supplier_id"] == args["supplier_id"])]
        return {"purchase_orders": [{"id": po["id"], "supplier_id": po["supplier_id"], "status": po["status"], "currency": po["currency"],
                                     "created": po["created"], "line_count": len(po["lines"]), "total": _po_total(po)} for po in rows],
                "count": len(rows)}
    if tool == "get_purchase_order":
        po = _po(args["id"])
        return {**po, "total": _po_total(po)}
    if tool == "get_inventory":
        rows = [dict(item, below_reorder=item["on_hand"] < item["reorder_point"]) for item in INVENTORY
                if not args.get("sku") or item["sku"] == args["sku"]]
        if args.get("below_reorder_only"):
            rows = [row for row in rows if row["below_reorder"]]
        return {"items": rows, "count": len(rows)}
    if tool == "list_suppliers":
        return {"suppliers": SUPPLIERS}
    if tool == "three_way_match":
        po = _po(args["id"])
        lines, exceptions = [], 0
        for line in po["lines"]:
            issues = []
            if line["invoiced"] > line["received"]:
                issues.append("invoiced quantity exceeds received quantity")
            if line["invoice_price"] is not None and line["invoice_price"] != line["unit_price"]:
                issues.append("invoice price differs from PO price")
            exceptions += bool(issues)
            lines.append({"line": line["line"], "sku": line["sku"], "ordered": line["ordered"], "received": line["received"],
                          "invoiced": line["invoiced"], "status": "exception" if issues else "matched", "issues": issues})
        return {"purchase_order": po["id"], "result": "exceptions" if exceptions else "matched", "exception_lines": exceptions, "lines": lines}
    if tool == "list_requisitions":
        rows = db.execute("SELECT id,payload,created_at FROM connector_records WHERE tenant_id=? AND connector_id=? AND kind='requisition' ORDER BY created_at DESC,id LIMIT 100",
                          (tenant, connector_id)).fetchall()
        return {"requisitions": [{"id": row["id"], **json.loads(row["payload"]), "created_at": row["created_at"]} for row in rows]}
    if tool == "create_requisition":
        item = next((i for i in INVENTORY if i["sku"] == args["sku"]), None)
        if not item:
            raise LookupError("Unknown SKU")
        supplier = args.get("supplier_id") or "SUP-100"
        if supplier not in {s["id"] for s in SUPPLIERS}:
            raise LookupError("Unknown supplier")
        payload = {"sku": item["sku"], "description": item["description"], "quantity": args["quantity"], "supplier_id": supplier,
                   "estimated_value": round(item["unit_cost"] * args["quantity"], 2), "status": "awaiting_approval",
                   "note": (args.get("note") or "")[:500]}
        rid = "PR-" + uuid.uuid4().hex[:8].upper()
        db.execute("INSERT INTO connector_records(id,tenant_id,connector_id,kind,payload,created_by,created_at) VALUES (?,?,?,?,?,?,?)",
                   (rid, tenant, connector_id, "requisition", json.dumps(payload), uid, int(time.time())))
        return {"id": rid, **payload, "message": f"{rid} created for {args['quantity']} x {item['description']}"}
    raise LookupError("Unknown tool")
