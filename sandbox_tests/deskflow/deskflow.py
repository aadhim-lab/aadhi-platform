"""DeskFlow: a small IT helpdesk used as a stand-in for "a customer's existing, non-ERP application".

It has its own SQLite database, a REST API (/api/tickets) and an MCP endpoint (/mcp, Streamable HTTP,
stateless JSON) the way many SaaS tools ship one. Every request is logged to calls.log so the test can
prove what Aadhi actually did inside this application.
"""
import json
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

DB = sys.argv[1] if len(sys.argv) > 1 else "deskflow.db"
TOKEN = "deskflow-test-token"
app = FastAPI(title="DeskFlow Helpdesk")
IST = timezone(timedelta(hours=5, minutes=30))


def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def seed():
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, title TEXT, requester TEXT, requester_email TEXT, "
                  "service TEXT, priority TEXT, status TEXT, assignee TEXT, opened_at TEXT, sla_hours INTEGER, notes TEXT)")
        if c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]:
            return
        now = datetime.now(IST)
        rows = [
            ("TCK-1001", "VPN disconnects every 10 minutes", "Priya Raman", "priya@example.in", "VPN", "high", "open", "", 30, 8),
            ("TCK-1002", "Payroll portal returns 502 for all users", "Arun Kumar", "arun@example.in", "Payroll portal", "critical", "open", "", 5, 4),
            ("TCK-1003", "New laptop request for joiner", "Meena S", "meena@example.in", "Hardware", "low", "open", "", 50, 72),
            ("TCK-1004", "Email delivery delayed to customers", "Karthik V", "karthik@example.in", "Email", "high", "in_progress", "Ravi", 20, 8),
            ("TCK-1005", "Printer on 3rd floor jammed", "Divya P", "divya@example.in", "Hardware", "low", "open", "", 3, 72),
            ("TCK-1006", "Shared drive almost full (95%)", "Ops monitor", "monitor@example.in", "File storage", "medium", "open", "", 26, 24),
            ("TCK-1007", "Password reset for finance user", "Lakshmi N", "lakshmi@example.in", "Identity", "medium", "resolved", "Ravi", 40, 24),
            ("TCK-1008", "CRM login slow in Chennai office", "Suresh B", "suresh@example.in", "CRM", "medium", "open", "", 12, 24),
        ]
        for tid, title, who, email, service, pri, status, assignee, age_h, sla in rows:
            c.execute("INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (tid, title, who, email, service, pri, status, assignee, (now - timedelta(hours=age_h)).isoformat(timespec="minutes"), sla, ""))


def log(kind, detail):
    with open(DB + ".calls.log", "a") as f:
        f.write(json.dumps({"at": time.strftime("%H:%M:%S"), "kind": kind, **detail}) + "\n")


def view(r):
    d = dict(r)
    opened = datetime.fromisoformat(d["opened_at"])
    d["age_hours"] = int((datetime.now(IST) - opened).total_seconds() // 3600)
    d["sla_breached"] = d["status"] in ("open", "in_progress") and d["age_hours"] > d["sla_hours"]
    return d


def list_tickets(status=None):
    with db() as c:
        rows = c.execute("SELECT * FROM tickets ORDER BY id").fetchall()
    out = [view(r) for r in rows]
    return [t for t in out if not status or t["status"] == status]


PRIORITIES = ["low", "medium", "high", "critical"]


def create_ticket(args):
    with db() as c:
        n = c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] + 1001
        tid = f"TCK-{n}"
        c.execute("INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (tid, args["title"][:200], args.get("requester") or "Aadhi ops agent", args.get("requester_email") or "",
                   args.get("service") or "General", args.get("priority") if args.get("priority") in PRIORITIES else "medium",
                   "open", args.get("assignee") or "", datetime.now(IST).isoformat(timespec="minutes"),
                   {"critical": 4, "high": 8, "medium": 24, "low": 72}.get(args.get("priority"), 24), args.get("notes") or ""))
    return tid


def update_ticket(args):
    fields = {k: args[k] for k in ("status", "priority", "assignee", "notes") if args.get(k) not in (None, "")}
    with db() as c:
        if not c.execute("SELECT 1 FROM tickets WHERE id=?", (args["ticket_id"],)).fetchone():
            raise KeyError(args["ticket_id"])
        if fields:
            c.execute("UPDATE tickets SET " + ",".join(f"{k}=?" for k in fields) + " WHERE id=?", (*fields.values(), args["ticket_id"]))
    return fields


def authorized(request):
    return request.headers.get("authorization") == f"Bearer {TOKEN}"


# ---------------------------------------------------------------- REST API

@app.get("/api/tickets")
def rest_list(request: Request, status: str | None = None):
    if not authorized(request):
        return JSONResponse({"error": "unauthorized"}, 401)
    log("rest", {"op": "GET /api/tickets"})
    return {"data": list_tickets(status)}


@app.post("/api/tickets", status_code=201)
async def rest_create(request: Request):
    if not authorized(request):
        return JSONResponse({"error": "unauthorized"}, 401)
    body = await request.json()
    tid = create_ticket(body)
    log("rest", {"op": "POST /api/tickets", "id": tid})
    return {"id": tid}


# ---------------------------------------------------------------- MCP server

TOOLS = [
    {"name": "list_tickets", "title": "Helpdesk tickets", "description": "All helpdesk tickets with status, priority, age and SLA breach flag.",
     "inputSchema": {"type": "object", "properties": {"status": {"type": "string", "enum": ["open", "in_progress", "resolved"]}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "create_ticket", "title": "Create ticket", "description": "Open a new helpdesk ticket (incident or request).",
     "inputSchema": {"type": "object", "required": ["title", "service", "priority"], "properties": {
         "title": {"type": "string", "description": "Short summary of the incident"},
         "service": {"type": "string", "description": "Affected service, e.g. VPN, Email, Payroll portal"},
         "priority": {"type": "string", "enum": PRIORITIES},
         "requester": {"type": "string", "description": "Who reported it"},
         "notes": {"type": "string", "description": "Details and first troubleshooting steps"}}},
     "annotations": {"readOnlyHint": False}},
    {"name": "update_ticket", "title": "Update ticket", "description": "Change status, priority, assignee or add notes on a ticket.",
     "inputSchema": {"type": "object", "required": ["ticket_id"], "properties": {
         "ticket_id": {"type": "string"}, "status": {"type": "string", "enum": ["open", "in_progress", "resolved"]},
         "priority": {"type": "string", "enum": PRIORITIES}, "assignee": {"type": "string"}, "notes": {"type": "string"}}},
     "annotations": {"readOnlyHint": False}},
]


@app.post("/mcp")
async def mcp(request: Request):
    if not authorized(request):
        return JSONResponse({"error": "unauthorized"}, 401)
    msg = await request.json()
    method, rid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if rid is None:
        return Response(status_code=202)
    def ok(result):
        return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": result})
    if method == "initialize":
        log("mcp", {"op": "initialize"})
        return ok({"protocolVersion": params.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                   "serverInfo": {"name": "DeskFlow Helpdesk", "version": "1.0"}})
    if method == "tools/list":
        log("mcp", {"op": "tools/list"})
        return ok({"tools": TOOLS})
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        log("mcp", {"op": "tools/call", "tool": name, "arguments": args})
        try:
            if name == "list_tickets":
                data = {"records": list_tickets(args.get("status"))}
            elif name == "create_ticket":
                data = {"id": create_ticket(args), "message": "Ticket created"}
            elif name == "update_ticket":
                data = {"ticket_id": args["ticket_id"], "updated": update_ticket(args), "message": "Ticket updated"}
            else:
                return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": "Unknown tool"}})
        except KeyError as e:
            return ok({"content": [{"type": "text", "text": f"No such ticket {e}"}], "isError": True})
        return ok({"content": [{"type": "text", "text": json.dumps(data)}], "structuredContent": data})
    return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found"}})


seed()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=9100, log_level="warning")
