"""AADHI as an MCP server (Streamable HTTP transport, stateless JSON responses).

AI clients such as Claude Code, Claude Desktop, Cursor and VS Code connect to
POST /mcp with a personal MCP access token. Each token belongs to one user in
one organization and carries a scope:
- read: search agents, list tasks, plans, runs, applications and connector tools,
  and call read-only connector tools.
- write: additionally create task drafts and plans and call write connector tools.

Plan approval and execution stay with people in the AADHI workspace.
"""
import hashlib
import json
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path

from . import agent_builder, artifacts, connectors, control_tower, identity, jobs, plans, runtime, storage

SERVER_VERSION = "0.3.0"
SUPPORTED_PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
LATEST_PROTOCOL = "2025-06-18"
TOKEN_PREFIX = "aadhi_mcp_"
MAX_TOKENS_PER_USER = 20
REQUESTS_PER_MINUTE = 240
ROOT = Path(__file__).resolve().parents[2]

_rate_lock = threading.Lock()
_rate = defaultdict(deque)


def initialize():
    with storage.connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS mcp_tokens (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            user_id TEXT NOT NULL REFERENCES users(id),
            name TEXT NOT NULL,
            prefix TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            scope TEXT NOT NULL CHECK(scope IN ('read','write')),
            created_at BIGINT NOT NULL,
            expires_at BIGINT NOT NULL,
            last_used_at BIGINT,
            revoked_at BIGINT
        );
        CREATE INDEX IF NOT EXISTS mcp_tokens_tenant ON mcp_tokens(tenant_id,user_id);
        """)


# ---------------------------------------------------------------- tokens

def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _token_view(row, email=None):
    data = {k: row[k] for k in ("id", "name", "prefix", "scope", "created_at", "expires_at", "last_used_at", "revoked_at")}
    if email is not None:
        data["owner"] = email
    data["active"] = not row["revoked_at"] and row["expires_at"] > int(time.time())
    return data


def create_token(uid, tenant, name, scope, days):
    name = (name or "").strip()
    if not 1 <= len(name) <= 80:
        raise ValueError("Name must be 1 to 80 characters")
    if scope not in ("read", "write"):
        raise ValueError("Scope must be read or write")
    if not 1 <= int(days) <= 365:
        raise ValueError("Expiry must be between 1 and 365 days")
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    now = int(time.time())
    with storage.connection() as db:
        identity.require_membership(db, uid, tenant)
        active = db.execute("SELECT COUNT(*) AS n FROM mcp_tokens WHERE tenant_id=? AND user_id=? AND revoked_at IS NULL AND expires_at>?",
                            (tenant, uid, now)).fetchone()["n"]
        if active >= MAX_TOKENS_PER_USER:
            raise OverflowError("Token limit reached; revoke an unused token")
        tid = str(uuid.uuid4())
        db.execute("INSERT INTO mcp_tokens(id,tenant_id,user_id,name,prefix,token_hash,scope,created_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   (tid, tenant, uid, name, token[:16], _digest(token), scope, now, now + int(days) * 86400))
        connectors._audit(db, tenant, uid, "workspace", "mcp_token.create", "ok", detail=f"{name} ({scope})")
        row = db.execute("SELECT * FROM mcp_tokens WHERE id=?", (tid,)).fetchone()
    return {**_token_view(row), "token": token}


def list_tokens(uid, tenant):
    with storage.connection() as db:
        role = identity.require_membership(db, uid, tenant)
        query = """SELECT t.*,u.email FROM mcp_tokens t JOIN users u ON u.id=t.user_id WHERE t.tenant_id=?"""
        params = [tenant]
        if role not in ("owner", "admin"):
            query += " AND t.user_id=?"
            params.append(uid)
        rows = db.execute(query + " ORDER BY t.created_at DESC,t.id LIMIT 200", params).fetchall()
        return [_token_view(r, r["email"]) for r in rows]


def revoke_token(uid, tenant, token_id):
    with storage.connection() as db:
        role = identity.require_membership(db, uid, tenant)
        row = db.execute("SELECT * FROM mcp_tokens WHERE tenant_id=? AND id=?", (tenant, token_id)).fetchone()
        if not row:
            raise LookupError("Token not found")
        if row["user_id"] != uid and role not in ("owner", "admin"):
            raise PermissionError("Only the owner of a token or an admin can revoke it")
        if not row["revoked_at"]:
            db.execute("UPDATE mcp_tokens SET revoked_at=? WHERE id=?", (int(time.time()), token_id))
            connectors._audit(db, tenant, uid, "workspace", "mcp_token.revoke", "ok", detail=row["name"])


def authenticate(token):
    if not isinstance(token, str) or not token.startswith(TOKEN_PREFIX) or len(token) > 200:
        return None
    now = int(time.time())
    with storage.connection() as db:
        row = db.execute("SELECT * FROM mcp_tokens WHERE token_hash=? AND revoked_at IS NULL AND expires_at>?", (_digest(token), now)).fetchone()
        if not row:
            return None
        try:
            identity.require_membership(db, row["user_id"], row["tenant_id"])
        except PermissionError:
            return None
        if not row["last_used_at"] or now - row["last_used_at"] > 60:
            db.execute("UPDATE mcp_tokens SET last_used_at=? WHERE id=?", (now, row["id"]))
        return {"uid": row["user_id"], "tenant": row["tenant_id"], "scope": row["scope"], "token_id": row["id"]}


def allow_request(token_id):
    now = time.monotonic()
    with _rate_lock:
        window = _rate[token_id]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= REQUESTS_PER_MINUTE:
            return False
        window.append(now)
        return True


# ---------------------------------------------------------------- tools

def _catalogue():
    return json.loads((ROOT / "agents/catalogue.json").read_text(encoding="utf-8"))


def _obj(properties=None, required=None):
    schema = {"type": "object", "properties": properties or {}, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


TOOLS = [
    {"name": "search_agents", "title": "Search AADHI agents", "write": False,
     "description": "Search the AADHI agent catalogue by keyword or category. Returns agent ids to use with create_task.",
     "inputSchema": _obj({"query": {"type": "string", "description": "Keyword, for example procurement or invoice"},
                          "category": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 50}})},
    {"name": "workspace_summary", "title": "Workspace summary", "write": False,
     "description": "Execution outcomes, plans awaiting approval, schedules and usage for the organization.",
     "inputSchema": _obj()},
    {"name": "list_tasks", "title": "List tasks", "write": False,
     "description": "Recent task drafts in the organization.", "inputSchema": _obj()},
    {"name": "get_task_plans", "title": "Get task plans", "write": False,
     "description": "Plans generated for a task, with their review status and steps.",
     "inputSchema": _obj({"task_id": {"type": "string"}}, ["task_id"])},
    {"name": "list_runs", "title": "List execution runs", "write": False,
     "description": "Recent agent executions and their step results.",
     "inputSchema": _obj({"status": {"type": "string", "enum": ["queued", "running", "succeeded", "failed", "cancelled"]}})},
    {"name": "list_applications", "title": "List generated applications", "write": False,
     "description": "Source bundles produced by the Application Factory with validation status.", "inputSchema": _obj()},
    {"name": "list_connector_tools", "title": "List connector tools", "write": False,
     "description": "Tools available through the organization's connectors (ERP, CRM, MCP servers and APIs).", "inputSchema": _obj()},
    {"name": "call_connector_tool", "title": "Call a connector tool", "write": None,
     "description": "Call a tool on one of the organization's connectors. Use list_connector_tools first. Write tools need a write-scoped token and an owner or admin.",
     "inputSchema": _obj({"connector_id": {"type": "string"}, "tool": {"type": "string"},
                          "arguments": {"type": "object", "description": "Tool arguments matching its input schema"}}, ["connector_id", "tool"])},
    {"name": "create_task", "title": "Create task draft", "write": True,
     "description": "Create a task draft in AADHI and optionally generate a plan with a chosen agent. The plan waits for human approval in the workspace before anything runs.",
     "inputSchema": _obj({"description": {"type": "string", "maxLength": 10000},
                          "agent_id": {"type": "string", "pattern": "^[0-9]{1,3}$", "description": "Agent id from search_agents"},
                          "generate_plan": {"type": "boolean", "default": True}}, ["description"])},
    {"name": "list_custom_agents", "title": "List my Aadhi agents", "write": False,
     "description": "Agents this organization built in the Aadhi Agent Builder (for example a bill payment agent), with status, schedule and pending approvals.",
     "inputSchema": _obj()},
    {"name": "run_custom_agent", "title": "Run one of my Aadhi agents", "write": True,
     "description": "Start a run of a built agent. The agent reads its sources and prepares proposals (payments, reminders, requisitions). Nothing is executed: an owner or admin approves the items in the Aadhi workspace, and approved actions run in the Aadhi sandbox.",
     "inputSchema": _obj({"agent_id": {"type": "string", "description": "Agent id from list_custom_agents"}}, ["agent_id"])},
    {"name": "get_custom_agent_run", "title": "Get an agent run", "write": False,
     "description": "The proposals, holds and outcomes of a built agent's run.",
     "inputSchema": _obj({"run_id": {"type": "string"}}, ["run_id"])},
]


def tool_definitions(scope):
    result = []
    for tool in TOOLS:
        if tool["write"] is True and scope != "write":
            continue
        result.append({"name": tool["name"], "title": tool["title"], "description": tool["description"], "inputSchema": tool["inputSchema"],
                       "annotations": {"title": tool["title"], "readOnlyHint": tool["write"] is False,
                                       "destructiveHint": False, "openWorldHint": tool["name"] == "call_connector_tool"}})
    return result


def _call(ctx, name, args):
    uid, tenant, scope = ctx["uid"], ctx["tenant"], ctx["scope"]
    if name == "search_agents":
        query = str(args.get("query") or "").lower().strip()
        category = str(args.get("category") or "").lower().strip()
        supported = set(_supported())
        rows = [a for a in _catalogue()
                if (not query or query in a["name"].lower() or query in a["category"].lower())
                and (not category or category == a["category"].lower())]
        rows.sort(key=lambda a: (str(a["id"]) not in supported, a["id"]))
        limit = int(args.get("limit") or 20)
        return {"agents": [{"id": str(a["id"]), "name": a["name"], "category": a["category"],
                            "executable": str(a["id"]) in supported} for a in rows[:limit]], "total": len(rows)}
    if name == "workspace_summary":
        return control_tower.summary(uid, tenant)
    if name == "list_tasks":
        return {"tasks": jobs.list_jobs(uid, tenant)}
    if name == "get_task_plans":
        return {"plans": plans.list_plans(uid, tenant, args["task_id"])}
    if name == "list_runs":
        runs = runtime.list_runs(uid, tenant, status=args.get("status"))
        for run in runs:
            if isinstance(run.get("results"), str):
                try:
                    run["results"] = json.loads(run["results"])
                except ValueError:
                    pass
        return {"runs": runs}
    if name == "list_applications":
        return {"applications": artifacts.list_artifacts(uid, tenant)}
    if name == "list_connector_tools":
        tools = connectors.available_tools(uid, tenant)
        if scope != "write":
            tools = [t for t in tools if t["access"] == "read"]
        return {"tools": [{"connector_id": t["connector_id"], "connector": t["connector"], "tool": t["name"], "title": t["title"],
                           "description": t["description"], "access": t["access"], "input_schema": t["input_schema"]} for t in tools]}
    if name == "call_connector_tool":
        target = next((t for t in connectors.available_tools(uid, tenant)
                       if t["connector_id"] == args["connector_id"] and t["name"] == args["tool"]), None)
        if target and target["access"] == "write" and scope != "write":
            raise PermissionError("This token is read-only; create a write-scoped token to call write tools")
        result = connectors.call_tool(uid, tenant, args["connector_id"], args["tool"], args.get("arguments") or {}, channel="mcp")
        return result
    if name == "create_task":
        if scope != "write":
            raise PermissionError("This token is read-only")
        job_id = jobs.create_draft(uid, tenant, args["description"])
        result = {"task_id": job_id, "status": "draft"}
        if args.get("generate_plan", True):
            try:
                result["plan"] = plans.create(uid, tenant, job_id, _catalogue(), args.get("agent_id"))
                result["next_step"] = "An owner or admin reviews and approves this plan in the AADHI workspace before it runs."
            except ValueError as exc:
                reason = str(exc) if len(str(exc)) < 200 and not str(exc).startswith("Expecting") else "the task text is not in the input format this agent expects"
                result["plan_error"] = f"The draft was saved but no plan was generated: {reason}."
                result["next_step"] = "Adjust the description in the AADHI workspace or choose another agent, then generate the plan."
        return result
    if name == "list_custom_agents":
        return {"agents": [{k: a[k] for k in ("id", "name", "template", "status", "schedule_label", "runs", "pending_approvals", "last_run_at")}
                           for a in agent_builder.list_agents(uid, tenant)]}
    if name == "run_custom_agent":
        if scope != "write":
            raise PermissionError("This token is read-only")
        run = agent_builder.start_run(uid, tenant, args["agent_id"], trigger="mcp", channel="mcp")
        run["next_step"] = "An owner or admin approves the proposed items in the Aadhi workspace. Approved actions run in the Aadhi sandbox."
        return run
    if name == "get_custom_agent_run":
        return agent_builder.get_run(uid, tenant, args["run_id"])
    raise LookupError(name)


def _supported():
    registry = runtime.factory()
    return [str(a["id"]) for a in _catalogue()
            if registry.prepare({"status": "approved", "steps": [{"agent_id": str(a["id"])}]})["status"] == "ready"]


def _tool_result(ctx, name, args):
    tool = next((t for t in TOOLS if t["name"] == name), None)
    if not tool or (tool["write"] is True and ctx["scope"] != "write"):
        return None
    if not isinstance(args, dict):
        args = {}
    for field in tool["inputSchema"].get("required", []):
        if args.get(field) in (None, ""):
            return {"content": [{"type": "text", "text": f"Missing required argument: {field}"}], "isError": True}
    started = time.monotonic()
    outcome = "ok"
    try:
        data = _call(ctx, name, args)
        if name == "call_connector_tool":
            content = data.get("content") or [{"type": "text", "text": json.dumps(data, default=str)}]
            result = {"content": content, "isError": data.get("is_error", False)}
            if isinstance(data.get("structured"), dict):
                result["structuredContent"] = data["structured"]
            outcome = "tool_error" if result["isError"] else "ok"
            return result
        text = json.dumps(data, indent=2, default=str)
        return {"content": [{"type": "text", "text": text[:connectors.MAX_TEXT]}], "structuredContent": json.loads(json.dumps(data, default=str)), "isError": False}
    except PermissionError as exc:
        outcome = "denied"
        return {"content": [{"type": "text", "text": str(exc) or "Access denied"}], "isError": True}
    except (LookupError, ValueError, OverflowError, connectors.ConnectorError) as exc:
        outcome = "error"
        return {"content": [{"type": "text", "text": str(exc).strip("'") or "Request failed"}], "isError": True}
    finally:
        if name != "call_connector_tool":
            with storage.connection() as db:
                connectors._audit(db, ctx["tenant"], ctx["uid"], "mcp", "mcp.tool", outcome, tool=name,
                                  duration_ms=int((time.monotonic() - started) * 1000))


# ---------------------------------------------------------------- resources and prompts

RESOURCES = [
    {"uri": "aadhi://agents/catalogue", "name": "agent-catalogue", "title": "AADHI agent catalogue",
     "description": "All agent roles with category and status.", "mimeType": "application/json"},
    {"uri": "aadhi://workspace/summary", "name": "workspace-summary", "title": "Workspace summary",
     "description": "Current execution, approval and usage summary for the organization.", "mimeType": "application/json"},
]

PROMPTS = [
    {"name": "erp_exception_review", "title": "Review ERP exceptions",
     "description": "Review purchase orders for three-way-match exceptions using the organization's ERP connector.",
     "arguments": [{"name": "status", "description": "Purchase order status to review, for example open", "required": False}]},
    {"name": "automate_business_task", "title": "Plan a business automation",
     "description": "Turn a business goal into an AADHI task with the right agent.",
     "arguments": [{"name": "goal", "description": "What should be automated", "required": True}]},
]


def _prompt(name, args):
    if name == "erp_exception_review":
        status = args.get("status") or "open"
        text = (f"Use AADHI. Call list_connector_tools to find the ERP connector. List {status} purchase orders, run three_way_match "
                "on each, and summarise exceptions by supplier with the amount at risk. Do not create requisitions unless I ask.")
        return {"description": "ERP exception review", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}
    if name == "automate_business_task":
        goal = args.get("goal") or ""
        text = (f"Goal: {goal}\nUse search_agents to pick the best AADHI agent, then create_task with a precise description and that agent id. "
                "Report the plan steps and remind me that approval happens in the AADHI workspace.")
        return {"description": "Plan an automation", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}
    raise LookupError(name)


# ---------------------------------------------------------------- JSON-RPC

def _error(rpc_id, code, message):
    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": code, "message": message}}


def _ok(rpc_id, result):
    return {"jsonrpc": "2.0", "id": rpc_id, "result": result}


def handle(message, ctx):
    """Handle one JSON-RPC message. Returns a response dict, or None for notifications and responses."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _error(None, -32600, "Invalid request")
    if "method" not in message:
        return None  # a response to a server request; this server sends none
    method, rpc_id = message.get("method"), message.get("id")
    params = message.get("params") if isinstance(message.get("params"), dict) else {}
    if "id" not in message:
        return None
    if not isinstance(method, str):
        return _error(rpc_id, -32600, "Invalid request")
    if method == "initialize":
        requested = params.get("protocolVersion")
        return _ok(rpc_id, {
            "protocolVersion": requested if requested in SUPPORTED_PROTOCOLS else LATEST_PROTOCOL,
            "capabilities": {"tools": {"listChanged": False}, "resources": {"listChanged": False}, "prompts": {"listChanged": False}},
            "serverInfo": {"name": "aadhi", "title": "AADHI Agent Platform", "version": SERVER_VERSION},
            "instructions": ("AADHI is an AI workforce platform. Use search_agents to find agents, create_task to draft work and plans "
                             "(people approve plans in the AADHI workspace), list_runs for results, and list_connector_tools with "
                             "call_connector_tool to reach the organization's ERP, CRM and other connected systems."),
        })
    if method == "ping":
        return _ok(rpc_id, {})
    if method == "tools/list":
        return _ok(rpc_id, {"tools": tool_definitions(ctx["scope"])})
    if method == "tools/call":
        result = _tool_result(ctx, params.get("name"), params.get("arguments") or {})
        if result is None:
            return _error(rpc_id, -32602, f"Unknown tool: {str(params.get('name'))[:100]}")
        return _ok(rpc_id, result)
    if method == "resources/list":
        return _ok(rpc_id, {"resources": RESOURCES})
    if method == "resources/templates/list":
        return _ok(rpc_id, {"resourceTemplates": []})
    if method == "resources/read":
        uri = params.get("uri")
        if uri == "aadhi://agents/catalogue":
            data = _catalogue()
        elif uri == "aadhi://workspace/summary":
            data = control_tower.summary(ctx["uid"], ctx["tenant"])
        else:
            return _error(rpc_id, -32002, "Resource not found")
        return _ok(rpc_id, {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(data, default=str)}]})
    if method == "prompts/list":
        return _ok(rpc_id, {"prompts": PROMPTS})
    if method == "prompts/get":
        try:
            return _ok(rpc_id, _prompt(params.get("name"), params.get("arguments") or {}))
        except LookupError:
            return _error(rpc_id, -32602, "Unknown prompt")
    if method == "logging/setLevel":
        return _ok(rpc_id, {})
    return _error(rpc_id, -32601, f"Method not found: {method[:100]}")


def server_info(base_url):
    endpoint = base_url.rstrip("/") + "/mcp"
    return {
        "endpoint": endpoint, "transport": "streamable-http", "protocol_versions": list(SUPPORTED_PROTOCOLS),
        "tools": [{"name": t["name"], "title": t["title"], "description": t["description"],
                   "scope": "write" if t["write"] else "read"} for t in TOOLS],
        "resources": [{"uri": r["uri"], "title": r["title"]} for r in RESOURCES],
        "prompts": [{"name": p["name"], "title": p["title"]} for p in PROMPTS],
    }
