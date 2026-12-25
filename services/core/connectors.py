"""Universal Integration Hub: tenant connectors to MCP servers, REST/OData APIs and built-in systems.

Governance:
- Owners and admins add, configure, test and remove connectors and decide which tools are enabled.
- Read tools are enabled by default; write tools stay disabled until an admin enables them.
- Any member may call enabled read tools; write tools additionally require owner or admin.
- Secrets are encrypted at rest and never returned by the API.
- Every configuration change and tool call is audited (argument names only, never values).
"""
import base64
import hashlib
import json
import logging
import os
import re
import time
import uuid
from pathlib import Path
from urllib.parse import quote, urlencode

from . import connector_catalogue as catalogue
from . import connector_http, helpers, identity, sample_erp, storage, webapp_connector, smtp_mail

_log = logging.getLogger(__name__)
WEBAPP = "webapp_forms"
SMTP = "smtp_email"

PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26")
MAX_CONNECTORS = 50
MAX_ARGUMENT_BYTES = 64_000
MAX_TEXT = 100_000
TOOL_NAME = re.compile(r"^[A-Za-z0-9_.\-/]{1,128}$")
HEADER_NAME = re.compile(r"^[A-Za-z0-9-]{1,64}$")
FORBIDDEN_HEADERS = {"host", "content-length", "content-type", "accept", "connection", "transfer-encoding",
                     "mcp-session-id", "mcp-protocol-version", "cookie", "proxy-authorization", "user-agent"}


class ConnectorError(RuntimeError):
    """A connector call failed in a way that is safe to show to the customer."""


class Busy(ConnectorError):
    """The system asked to slow down; the refused call changed nothing and can be sent again later."""

    def __init__(self, message, retry_after=60):
        super().__init__(message)
        self.retry_after = retry_after


class SignInFailed(ConnectorError):
    """The system refused the stored credentials; every further call would be refused too."""


class Uncertain(ConnectorError):
    """The connection broke after a change was sent, so nobody knows yet whether it was saved."""


def initialize():
    with storage.connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS connectors (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            template TEXT NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('mcp','rest','builtin')),
            name TEXT NOT NULL,
            base_url TEXT NOT NULL,
            auth_type TEXT NOT NULL CHECK(auth_type IN ('none','bearer','api_key','basic')),
            auth_header TEXT,
            secret TEXT,
            status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','disabled')),
            tool_policy TEXT NOT NULL DEFAULT '{}',
            tools TEXT NOT NULL DEFAULT '[]',
            server_info TEXT,
            rate_limit INTEGER NOT NULL DEFAULT 60,
            version INTEGER NOT NULL DEFAULT 1,
            last_test_status TEXT,
            last_test_message TEXT,
            last_tested_at BIGINT,
            created_by TEXT NOT NULL,
            created_at BIGINT NOT NULL,
            updated_at BIGINT NOT NULL,
            secret_rotated_at BIGINT
        );
        CREATE INDEX IF NOT EXISTS connectors_tenant ON connectors(tenant_id,created_at);
        CREATE TABLE IF NOT EXISTS connector_audit (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            connector_id TEXT,
            connector_name TEXT,
            actor_id TEXT NOT NULL,
            channel TEXT NOT NULL,
            action TEXT NOT NULL,
            tool TEXT,
            outcome TEXT NOT NULL,
            detail TEXT,
            duration_ms INTEGER,
            occurred_at BIGINT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS connector_audit_tenant ON connector_audit(tenant_id,occurred_at);
        CREATE TABLE IF NOT EXISTS connector_usage (
            connector_id TEXT NOT NULL,
            minute BIGINT NOT NULL,
            calls INTEGER NOT NULL,
            PRIMARY KEY(connector_id,minute)
        );
        CREATE TABLE IF NOT EXISTS connector_records (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            connector_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_by TEXT NOT NULL,
            created_at BIGINT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS connector_records_tenant ON connector_records(tenant_id,connector_id,created_at);
        """)


# ---------------------------------------------------------------- secrets

def _fernet():
    from cryptography.fernet import Fernet
    key = os.environ.get("AADHI_CONNECTOR_KEY", "").strip()
    if not key:
        path = Path(os.environ.get("AADHI_CONNECTOR_KEY_FILE") or Path(os.environ.get("AADHI_DB_PATH", "data/aadhi.db")).parent / "connector.key")
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(Fernet.generate_key())
        except FileExistsError:
            pass
        key = path.read_text().strip()
    return Fernet(key.encode() if isinstance(key, str) else key)


def _encrypt(secret):
    return _fernet().encrypt(secret.encode()).decode() if secret else None


def _decrypt(token):
    if not token:
        return ""
    from cryptography.fernet import InvalidToken
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        raise ConnectorError("Stored credential cannot be decrypted. Re-enter the secret.")


# ---------------------------------------------------------------- helpers

def _now():
    return int(time.time())


def _role(db, uid, tenant):
    return identity.require_membership(db, uid, tenant)


def _require_admin(db, uid, tenant):
    if _role(db, uid, tenant) not in ("owner", "admin"):
        raise PermissionError("Connector management requires owner or admin")


def _require_running(db, tenant):
    if db.execute("SELECT 1 FROM tenant_stop WHERE tenant_id=?", (tenant,)).fetchone():
        raise PermissionError("Organization is stopped")


def _audit(db, tenant, uid, channel, action, outcome, *, connector=None, tool=None, detail=None, duration_ms=None):
    db.execute("""INSERT INTO connector_audit(id,tenant_id,connector_id,connector_name,actor_id,channel,action,tool,outcome,detail,duration_ms,occurred_at)
                  VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
               (str(uuid.uuid4()), tenant, connector["id"] if connector else None, connector["name"] if connector else None,
                uid, channel, action, tool, outcome, (detail or "")[:500] or None, duration_ms, _now()))


def _row(db, tenant, cid):
    row = db.execute("SELECT * FROM connectors WHERE tenant_id=? AND id=?", (tenant, cid)).fetchone()
    if not row:
        raise LookupError("Connector not found")
    return dict(row)


def template_tools(template):
    if template["kind"] == "builtin" and not template.get("helper"):
        return [dict(t) for t in sample_erp.TOOLS]
    tools = []
    for op in template.get("operations", []):
        props, required = {}, []
        for name, spec in op["params"].items():
            prop = {k: v for k, v in spec.items() if k != "required"}
            props[name] = prop
            if spec.get("required"):
                required.append(name)
        schema = {"type": "object", "properties": props, "additionalProperties": False}
        if required:
            schema["required"] = required
        tools.append({"name": op["name"], "title": op["title"], "description": op["description"], "access": op["access"], "input_schema": schema})
    return tools


def _tools(row):
    template = catalogue.BY_ID.get(row["template"])
    if row["kind"] == "mcp" or row["template"] == WEBAPP:
        return json.loads(row["tools"] or "[]")
    return template_tools(template) if template else []


def _enabled(policy, tool):
    return policy.get(tool["name"], tool["access"] == "read")


def _public(row):
    template = catalogue.BY_ID.get(row["template"], {})
    policy = json.loads(row["tool_policy"] or "{}")
    tools = _tools(row)
    return {
        "id": row["id"], "template": row["template"], "kind": row["kind"], "name": row["name"],
        "category": template.get("category", "Custom"), "base_url": row["base_url"],
        "auth_type": row["auth_type"], "auth_header": row["auth_header"], "has_secret": bool(row["secret"]),
        "status": row["status"], "rate_limit": row["rate_limit"], "version": row["version"],
        "last_test": {"status": row["last_test_status"], "message": row["last_test_message"], "at": row["last_tested_at"]},
        "tool_count": len(tools), "enabled_tool_count": sum(_enabled(policy, t) for t in tools),
        "server_info": json.loads(row["server_info"]) if row["server_info"] else None,
        "created_at": row["created_at"], "updated_at": row["updated_at"], "secret_rotated_at": row["secret_rotated_at"],
    }


def _validate_config(template, *, base_url, auth_type, auth_header, secret, existing_secret=False):
    if template["kind"] == "builtin":
        if base_url not in (None, template["base_url"]) or auth_type not in (None, "none"):
            raise ValueError("Built-in connectors have fixed settings")
        return template["base_url"], "none", None
    base_url = (base_url if base_url is not None else template["base_url"]).strip()
    if base_url != template["base_url"] and not template.get("base_url_editable"):
        raise ValueError("This connector uses a fixed endpoint")
    if template.get("base_url_editable") and "your-" in base_url:
        raise ValueError("Replace the example host with your system's address")
    try:
        if template.get("transport") == "smtp":
            smtp_mail.parse_address(base_url)
        else:
            connector_http.validate_url(base_url)
    except (connector_http.EgressError, smtp_mail.MailError) as exc:
        raise ValueError(str(exc))
    auth_type = auth_type or template["auth"][0]
    if auth_type not in template["auth"]:
        raise ValueError("Authentication type not supported by this connector")
    if auth_type == "api_key":
        auth_header = (auth_header or template.get("auth_header") or "X-API-Key").strip()
        if not HEADER_NAME.match(auth_header) or auth_header.lower() in FORBIDDEN_HEADERS:
            raise ValueError("Invalid API key header name")
    else:
        auth_header = None
    if auth_type != "none" and not secret and not existing_secret:
        raise ValueError("Enter the credential for this connector")
    if secret is not None and len(secret) > 8192:
        raise ValueError("Credential is too long")
    if auth_type == "basic" and secret and ":" not in secret:
        raise ValueError("Basic authentication needs username:password")
    return base_url, auth_type, auth_header


# ---------------------------------------------------------------- management

def directory():
    return catalogue.public(helpers.offered)


def list_connectors(uid, tenant):
    with storage.connection() as db:
        _role(db, uid, tenant)
        rows = db.execute("SELECT * FROM connectors WHERE tenant_id=? ORDER BY created_at,id", (tenant,)).fetchall()
        return [_public(dict(r)) for r in rows]


def get(uid, tenant, cid):
    with storage.connection() as db:
        _role(db, uid, tenant)
        row = _row(db, tenant, cid)
        policy = json.loads(row["tool_policy"] or "{}")
        tools = [{**{k: v for k, v in t.items() if k != "form"}, "enabled": _enabled(policy, t)} for t in _tools(row)]
        return {**_public(row), "tools": tools}


def create(uid, tenant, body, *, only_reads=False):
    template = catalogue.BY_ID.get(body.get("template"))
    if not template or not helpers.offered(template):
        raise ValueError("Unknown connector template")
    name = (body.get("name") or template["name"]).strip()
    if not 1 <= len(name) <= 80:
        raise ValueError("Name must be 1 to 80 characters")
    rate_limit = int(body.get("rate_limit") or 60)
    if not 1 <= rate_limit <= 600:
        raise ValueError("Rate limit must be between 1 and 600 calls per minute")
    secret = body.get("secret") or None
    base_url, auth_type, auth_header = _validate_config(template, base_url=body.get("base_url"), auth_type=body.get("auth_type"),
                                                        auth_header=body.get("auth_header"), secret=secret)
    with storage.connection() as db:
        if not only_reads:
            _require_admin(db, uid, tenant)
        if db.execute("SELECT COUNT(*) AS n FROM connectors WHERE tenant_id=?", (tenant,)).fetchone()["n"] >= MAX_CONNECTORS:
            raise OverflowError("Connector limit reached")
        if template.get("helper") and db.execute("SELECT 1 FROM connectors WHERE tenant_id=? AND template=?", (tenant, template["id"])).fetchone():
            raise ValueError(f"{template['name']} is already turned on")
        cid, now = str(uuid.uuid4()), _now()
        db.execute("""INSERT INTO connectors(id,tenant_id,template,kind,name,base_url,auth_type,auth_header,secret,rate_limit,created_by,created_at,updated_at,secret_rotated_at)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (cid, tenant, template["id"], template["kind"], name, base_url, auth_type, auth_header,
                    _encrypt(secret) if auth_type != "none" else None, rate_limit, uid, now, now, now if secret else None))
        if template.get("helper"):
            # Turning it on is the permission to use it. What it does for a goal still waits for approval.
            db.execute("UPDATE connectors SET tool_policy=? WHERE id=?", (json.dumps({o["name"]: True for o in template["operations"]}), cid))
        row = _row(db, tenant, cid)
        _audit(db, tenant, uid, "workspace", "connector.create", "ok", connector=row, detail=template["id"])
        return _public(row)


def ready_unused(uid, tenant):
    """Helpers that Aadhi runs and this organization has not used yet. One that was removed by hand stays away until it is turned on again."""
    found = []
    with storage.connection() as db:
        _role(db, uid, tenant)
        for template in catalogue.TEMPLATES:
            if not template.get("helper") or not helpers.offered(template) or \
                    db.execute("SELECT 1 FROM connectors WHERE tenant_id=? AND template=?", (tenant, template["id"])).fetchone() or \
                    db.execute("SELECT 1 FROM connector_audit WHERE tenant_id=? AND action='connector.delete' AND detail=?", (tenant, template["id"])).fetchone():
                continue
            found.append(template)
    return found


def ready_connection(uid, tenant, template_id, *, make=True):
    """The connection of a ready-made helper, turned on at its first use. Helpers that only read public information may be
    turned on by anyone who may give work; the others need the owner or admin who approved that use."""
    template = catalogue.BY_ID[template_id]
    with storage.connection() as db:
        role = _role(db, uid, tenant)
        row = db.execute("SELECT id FROM connectors WHERE tenant_id=? AND template=?", (tenant, template_id)).fetchone()
    if row or not make:
        return row["id"] if row else None
    if role == "viewer":
        raise PermissionError("Your role in this organization is read-only")
    try:
        return create(uid, tenant, {"template": template_id}, only_reads=all(o["access"] == "read" for o in template["operations"]))["id"]
    except ValueError:  # another step turned it on in the same moment
        found = ready_connection(uid, tenant, template_id, make=False)
        if not found:
            raise
        return found


def update(uid, tenant, cid, body):
    with storage.connection() as db:
        _require_admin(db, uid, tenant)
        row = _row(db, tenant, cid)
        template = catalogue.BY_ID[row["template"]]
        changes, detail = {}, []
        if body.get("name") is not None:
            name = body["name"].strip()
            if not 1 <= len(name) <= 80:
                raise ValueError("Name must be 1 to 80 characters")
            changes["name"] = name
        if body.get("status") is not None:
            if body["status"] not in ("active", "disabled"):
                raise ValueError("Invalid status")
            changes["status"] = body["status"]
        if body.get("rate_limit") is not None:
            if not 1 <= int(body["rate_limit"]) <= 600:
                raise ValueError("Rate limit must be between 1 and 600 calls per minute")
            changes["rate_limit"] = int(body["rate_limit"])
        if any(body.get(k) is not None for k in ("base_url", "auth_type", "auth_header", "secret")):
            secret = body.get("secret") or None
            auth_type = body.get("auth_type") or row["auth_type"]
            base_url, auth_type, auth_header = _validate_config(
                template, base_url=body.get("base_url") if body.get("base_url") is not None else row["base_url"],
                auth_type=auth_type, auth_header=body.get("auth_header") if body.get("auth_header") is not None else row["auth_header"],
                secret=secret, existing_secret=bool(row["secret"]) and auth_type == row["auth_type"])
            changes.update(base_url=base_url, auth_type=auth_type, auth_header=auth_header, version=row["version"] + 1,
                           last_test_status=None, last_test_message=None, last_tested_at=None)
            if auth_type == "none":
                changes["secret"] = None
            elif secret:
                changes["secret"], changes["secret_rotated_at"] = _encrypt(secret), _now()
                detail.append("credential rotated")
            if base_url != row["base_url"] and row["kind"] == "mcp":
                changes["tools"], changes["server_info"] = "[]", None
        if not changes:
            return _public(row)
        changes["updated_at"] = _now()
        db.execute("UPDATE connectors SET " + ",".join(f"{k}=?" for k in changes) + " WHERE tenant_id=? AND id=?",
                   (*changes.values(), tenant, cid))
        detail.extend(k for k in changes if k not in ("updated_at", "secret", "secret_rotated_at", "last_test_status", "last_test_message", "last_tested_at", "version", "tools", "server_info"))
        updated = _row(db, tenant, cid)
        _audit(db, tenant, uid, "workspace", "connector.update", "ok", connector=updated, detail=", ".join(dict.fromkeys(detail)))
        return _public(updated)


def delete(uid, tenant, cid):
    with storage.connection() as db:
        _require_admin(db, uid, tenant)
        row = _row(db, tenant, cid)
    template = catalogue.BY_ID.get(row["template"], {})
    if template.get("helper") and helpers.offered(template):
        try:
            helpers.remove(row, template["helper"])
        except helpers.HelperError as exc:
            _log.warning("A helper was not removed: %s", exc)
            raise ConnectorError(f"{row['name']} could not be removed just now. Try again in a few minutes.")
    with storage.connection() as db:
        _require_admin(db, uid, tenant)
        db.execute("DELETE FROM connectors WHERE tenant_id=? AND id=?", (tenant, cid))
        db.execute("DELETE FROM connector_usage WHERE connector_id=?", (cid,))
        _audit(db, tenant, uid, "workspace", "connector.delete", "ok", connector=row, detail=row["template"])


def set_tool_policy(uid, tenant, cid, tool, enabled):
    with storage.connection() as db:
        _require_admin(db, uid, tenant)
        row = _row(db, tenant, cid)
        if not any(t["name"] == tool for t in _tools(row)):
            raise LookupError("Tool not found")
        policy = json.loads(row["tool_policy"] or "{}")
        policy[tool] = bool(enabled)
        db.execute("UPDATE connectors SET tool_policy=?,updated_at=? WHERE tenant_id=? AND id=?", (json.dumps(policy), _now(), tenant, cid))
        _audit(db, tenant, uid, "workspace", "tool.enable" if enabled else "tool.disable", "ok", connector=row, tool=tool)
    return get(uid, tenant, cid)


def audit_log(uid, tenant, limit=100):
    with storage.connection() as db:
        _require_admin(db, uid, tenant)
        rows = db.execute("""SELECT a.id,a.connector_id,a.connector_name,a.channel,a.action,a.tool,a.outcome,a.detail,a.duration_ms,a.occurred_at,u.email AS actor
                             FROM connector_audit a LEFT JOIN users u ON u.id=a.actor_id
                             WHERE a.tenant_id=? ORDER BY a.occurred_at DESC,a.id LIMIT ?""", (tenant, max(1, min(int(limit), 500)))).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------- outbound clients

def _auth_headers(row, secret):
    if row["auth_type"] == "bearer":
        return {"Authorization": "Bearer " + secret}
    if row["auth_type"] == "api_key":
        return {row["auth_header"] or "X-API-Key": secret}
    if row["auth_type"] == "basic":
        return {"Authorization": "Basic " + base64.b64encode(secret.encode()).decode()}
    return {}


def _check_header_value(value):
    if any(c in value for c in "\r\n\x00"):
        raise ConnectorError("Credential contains invalid characters")
    return value


class MCPClient:
    """Minimal MCP client over the Streamable HTTP transport (JSON or SSE responses)."""

    def __init__(self, url, headers):
        self.url, self.headers = url, {k: _check_header_value(v) for k, v in headers.items()}
        self.session_id, self.protocol, self._next = None, None, 0

    def _send(self, method, params=None, *, notify=False):
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        rpc_id = None
        if not notify:
            self._next += 1
            rpc_id = message["id"] = self._next
        headers = {**self.headers, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self.protocol:
            headers["MCP-Protocol-Version"] = self.protocol
        try:
            status, response_headers, body = connector_http.request("POST", self.url, headers=headers, body=json.dumps(message).encode(), rpc_id=rpc_id)
        except connector_http.EgressError as exc:
            raise ConnectorError(str(exc))
        except ConnectionError as exc:
            raise ConnectorError("MCP server unreachable") from exc
        if status in (401, 403):
            raise SignInFailed(f"MCP server rejected the credentials (HTTP {status})")
        if status == 429:
            raise Busy("The MCP server is limiting how often it can be used (HTTP 429)", webapp_connector.retry_after_seconds(response_headers, 60))
        if 300 <= status < 400:
            raise ConnectorError("MCP server redirected; enter the final endpoint URL")
        if status >= 400:
            raise ConnectorError(f"MCP server returned HTTP {status}")
        if notify:
            return None
        session = response_headers.get("mcp-session-id")
        if session and not self.session_id:
            if len(session) > 256 or any(not 0x21 <= ord(c) <= 0x7E for c in session):
                raise ConnectorError("MCP server returned an invalid session id")
            self.session_id = session
        try:
            reply = json.loads(body)
        except ValueError:
            raise ConnectorError("MCP server returned an invalid response")
        if isinstance(reply, list):
            reply = next((m for m in reply if isinstance(m, dict) and m.get("id") == rpc_id), None)
        if not isinstance(reply, dict):
            raise ConnectorError("MCP server returned no response")
        if "error" in reply:
            error = reply["error"] if isinstance(reply["error"], dict) else {}
            raise ConnectorError("MCP error: " + str(error.get("message", "request failed"))[:300])
        result = reply.get("result")
        if not isinstance(result, dict):
            raise ConnectorError("MCP server returned an invalid result")
        return result

    def __enter__(self):
        result = self._send("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                           "clientInfo": {"name": "aadhi", "title": "AADHI Agent Platform", "version": "0.3.0"}})
        version = result.get("protocolVersion")
        if version not in SUPPORTED_PROTOCOLS:
            raise ConnectorError(f"Unsupported MCP protocol version {str(version)[:40]}")
        self.protocol, self.server = version, result
        self._send("notifications/initialized", notify=True)
        return self

    def __exit__(self, *exc):
        if self.session_id:
            try:
                headers = {**self.headers, "Mcp-Session-Id": self.session_id, "MCP-Protocol-Version": self.protocol}
                connector_http.request("DELETE", self.url, headers=headers, timeout=5)
            except Exception:
                pass

    def list_tools(self):
        tools, cursor = [], None
        for _ in range(10):
            result = self._send("tools/list", {"cursor": cursor} if cursor else {})
            for tool in result.get("tools") or []:
                if not isinstance(tool, dict) or not isinstance(tool.get("name"), str) or not TOOL_NAME.match(tool["name"]):
                    continue
                schema = tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {"type": "object"}
                if len(json.dumps(schema)) > 20_000:
                    schema = {"type": "object"}
                annotations = tool.get("annotations") if isinstance(tool.get("annotations"), dict) else {}
                tools.append({"name": tool["name"], "title": str(tool.get("title") or annotations.get("title") or tool["name"])[:200],
                              "description": str(tool.get("description") or "")[:2000],
                              "access": "read" if annotations.get("readOnlyHint") is True else "write", "input_schema": schema})
                if len(tools) >= 500:
                    return tools
            cursor = result.get("nextCursor")
            if not cursor:
                break
        return tools

    def call_tool(self, name, arguments):
        return self._send("tools/call", {"name": name, "arguments": arguments})


def _normalize_mcp_result(result):
    content = []
    for item in (result.get("content") or [])[:50]:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "text":
            content.append({"type": "text", "text": str(item.get("text", ""))[:MAX_TEXT]})
        elif item.get("type") in ("image", "audio"):
            data = item.get("data") if isinstance(item.get("data"), str) and len(item.get("data")) <= 1_000_000 else None
            content.append({"type": item["type"], "mimeType": str(item.get("mimeType", ""))[:100], **({"data": data} if data else {})})
        elif item.get("type") in ("resource_link", "resource"):
            content.append({k: item[k] for k in ("type", "uri", "name", "mimeType", "resource") if k in item})
    structured = result.get("structuredContent") if isinstance(result.get("structuredContent"), dict) else None
    if structured is not None and len(json.dumps(structured)) > MAX_TEXT:
        structured = None
    return {"is_error": bool(result.get("isError")), "content": content, "structured": structured}


def _json_result(data, *, is_error=False, status=None):
    text = json.dumps(data, indent=2, default=str) if not isinstance(data, str) else data
    result = {"is_error": is_error, "content": [{"type": "text", "text": text[:MAX_TEXT]}],
              "structured": data if isinstance(data, dict) and len(text) <= MAX_TEXT else None}
    if status is not None:
        result["http_status"] = status
    return result


def _validate_args(schema, args):
    if not isinstance(args, dict):
        raise ValueError("Arguments must be a JSON object")
    if len(json.dumps(args)) > MAX_ARGUMENT_BYTES:
        raise ValueError("Arguments are too large")
    props = schema.get("properties", {})
    for name in schema.get("required", []):
        if args.get(name) in (None, ""):
            raise ValueError(f"Missing required argument: {name}")
    if schema.get("additionalProperties") is False:
        unknown = set(args) - set(props)
        if unknown:
            raise ValueError("Unknown argument: " + sorted(unknown)[0])
    types = {"string": str, "integer": int, "boolean": bool, "object": dict, "array": list, "number": (int, float)}
    for name, value in args.items():
        spec = props.get(name)
        if not spec or value is None:
            continue
        expected = types.get(spec.get("type"))
        if expected and (not isinstance(value, expected) or (spec.get("type") in ("integer", "number") and isinstance(value, bool))):
            raise ValueError(f"Argument {name} must be {spec['type']}")
        if "enum" in spec and value not in spec["enum"]:
            raise ValueError(f"Argument {name} must be one of {', '.join(map(str, spec['enum']))}")
        if "pattern" in spec and isinstance(value, str) and not re.fullmatch(spec["pattern"], value):
            raise ValueError(f"Argument {name} has an invalid format")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in spec and value < spec["minimum"] or "maximum" in spec and value > spec["maximum"]:
                raise ValueError(f"Argument {name} is out of range")
        if isinstance(value, str) and len(value) > spec.get("maxLength", 10_000):
            raise ValueError(f"Argument {name} is too long")


def _rest_request(row, secret, op, args):
    method = op["method"]
    if method == "{method}":
        method = args["method"]
    if op["path"] == "{path*}":
        path = args["path"]
        if not path.startswith("/") or ".." in path or "://" in path or "#" in path or "?" in path or len(path) > 1000 or any(ord(c) <= 32 for c in path):
            raise ValueError("Path must start with / and stay under the base URL")
        query = args.get("query") or {}
        if not all(isinstance(v, (str, int, float, bool)) for v in query.values()):
            raise ValueError("Query values must be strings or numbers")
        query = {str(k): str(v) for k, v in query.items()}
    else:
        path = re.sub(r"\{(\w+)\}", lambda m: quote(str(args[m.group(1)]), safe="'(),="), op["path"])
        query = {q: str(args[a]) for q, a in op.get("query", {}).items() if args.get(a) not in (None, "")}
        query.update(op.get("fixed_query", {}))
    url = row["base_url"].rstrip("/") + path if path else row["base_url"]
    if query:
        url += ("&" if "?" in url else "?") + urlencode(query)
    headers = {"Accept": "application/json", **{k: _check_header_value(v) for k, v in _auth_headers(row, secret).items()}}
    body = None
    if op.get("body_arg") and args.get(op["body_arg"]) is not None:
        body = json.dumps(args[op["body_arg"]]).encode()
        headers["Content-Type"] = "application/json"
    if op.get("chat_model"):
        body = json.dumps({"model": op["chat_model"], "stream": False, "messages": [{"role": "user", "content": args["task"]}]}).encode()
        headers["Content-Type"] = "application/json"
    attempts = 3 if op["access"] == "read" else 1
    for attempt in range(attempts):
        try:
            status, response_headers, data = connector_http.request(method, url, headers=headers, body=body, timeout=op.get("timeout", connector_http.DEFAULT_TIMEOUT))
        except connector_http.EgressError as exc:
            raise ConnectorError(str(exc))
        except ConnectionError:
            if op["access"] == "write":
                raise Uncertain("The connection broke while saving. Check in the system whether this record was added before trying it again.")
            if attempt + 1 == attempts:
                raise ConnectorError("Endpoint unreachable")
            time.sleep(0.5 * (attempt + 1))
            continue
        if status in (429, 502, 503, 504) and attempt + 1 < attempts:
            retry_after = response_headers.get("retry-after", "")
            time.sleep(min(float(retry_after), 5.0) if retry_after.isdigit() else 0.5 * (attempt + 1))
            continue
        break
    if status in (401, 403):
        raise SignInFailed(f"The system rejected the credentials (HTTP {status})")
    if status == 429:
        raise Busy("The system is limiting how often it can be used (HTTP 429)", webapp_connector.retry_after_seconds(response_headers, 60))
    if 300 <= status < 400:
        raise ConnectorError("The endpoint redirected; update the base URL")
    text = data.decode("utf-8", "replace")
    payload = text
    if "json" in response_headers.get("content-type", "") and text:
        try:
            payload = json.loads(text)
        except ValueError:
            pass
    if op.get("chat_model") and status < 400:
        try:
            payload = {"answer": str(payload["choices"][0]["message"]["content"] or "").strip()}
        except (KeyError, IndexError, TypeError):
            raise ConnectorError("The agent sent an answer Aadhi could not read")
    return _json_result({"status": status, "data": payload} if not isinstance(payload, dict) else payload, is_error=status >= 400, status=status)


def storage_key():
    return os.environ.get("AADHI_DATABASE_URL") or os.environ.get("AADHI_DB_PATH", "data/aadhi.db")


def _reserve_call(db, row):
    minute = _now() // 60
    db.execute("DELETE FROM connector_usage WHERE connector_id=? AND minute<?", (row["id"], minute - 5))
    db.execute("""INSERT INTO connector_usage(connector_id,minute,calls) VALUES (?,?,1)
                  ON CONFLICT(connector_id,minute) DO UPDATE SET calls=connector_usage.calls+1""", (row["id"], minute))
    calls = db.execute("SELECT calls FROM connector_usage WHERE connector_id=? AND minute=?", (row["id"], minute)).fetchone()["calls"]
    if calls > row["rate_limit"]:
        raise OverflowError("Connector rate limit reached; try again in a minute")


def test(uid, tenant, cid):
    """Verify connectivity and credentials; for MCP servers, discover and cache tools."""
    with storage.connection() as db:
        _require_admin(db, uid, tenant)
        row = _row(db, tenant, cid)
    started = time.monotonic()
    tools, server_info = None, None
    try:
        secret = _decrypt(row["secret"])
        if catalogue.BY_ID.get(row["template"], {}).get("helper"):
            status, message = "ok", helpers.turn_on(row, catalogue.BY_ID[row["template"]]["helper"])
        elif row["kind"] == "builtin":
            status, message = "ok", "Sandbox ERP is available"
        elif row["template"] == SMTP:
            username, _, password = secret.partition(":")
            status, message = "ok", smtp_mail.test(row["base_url"], username, password)
        elif row["template"] == WEBAPP:
            username, _, password = secret.partition(":") if row["auth_type"] == "basic" else ("", "", "")
            tools, server_info = webapp_connector.discover(row["base_url"], username, password)
            forms = [t["title"] for t in tools if t["access"] == "write"]
            status, message = "ok", (f"Signed in. Found {len(forms)} data-entry forms: " + ", ".join(forms[:8]) if forms
                                     else "Signed in, but no data-entry forms were found from the menu.")
        elif row["kind"] == "mcp":
            with MCPClient(row["base_url"], _auth_headers(row, secret)) as client:
                tools = client.list_tools()
                info = client.server.get("serverInfo") if isinstance(client.server.get("serverInfo"), dict) else {}
                server_info = {"name": str(info.get("name", ""))[:120], "version": str(info.get("version", ""))[:40], "protocol": client.protocol}
            status, message = "ok", f"Connected. {len(tools)} tools discovered."
        else:
            headers = {"Accept": "application/json", **_auth_headers(row, secret)}
            template = catalogue.BY_ID[row["template"]]
            code, _, _ = connector_http.request(template.get("test_method", "GET"), row["base_url"].rstrip("/") + template["test_path"] if template.get("test_path") else row["base_url"], headers={k: _check_header_value(v) for k, v in headers.items()})
            if code in (401, 403):
                status, message = "auth_failed", f"Reachable, but the credentials were rejected (HTTP {code})"
            elif code == 404 and template.get("test_path"):
                status, message = "error", "Reachable, but its agent API is not there. Turn it on, and check that the address ends in /v1"
            elif code >= 500:
                status, message = "error", f"Reachable, but the service returned HTTP {code}"
            else:
                status, message = "ok", f"Reachable (HTTP {code})"
    except ConnectorError as exc:
        status, message = ("auth_failed" if "credential" in str(exc) else "error"), str(exc)
    except helpers.HelperError as exc:
        status, message = "error", str(exc)
    except webapp_connector.WebAppError as exc:
        status, message = ("auth_failed" if "Sign-in" in str(exc) else "error"), str(exc)
    except smtp_mail.MailError as exc:
        status, message = ("auth_failed" if "Sign-in" in str(exc) else "error"), str(exc)
    except connector_http.EgressError as exc:
        status, message = "error", str(exc)
    except ConnectionError:
        status, message = "error", "Endpoint unreachable"
    duration = int((time.monotonic() - started) * 1000)
    with storage.connection() as db:
        _require_admin(db, uid, tenant)
        current = _row(db, tenant, cid)
        if current["version"] == row["version"]:
            fields = {"last_test_status": status, "last_test_message": message[:300], "last_tested_at": _now()}
            if tools is not None:
                fields["tools"] = json.dumps(tools)
                fields["server_info"] = json.dumps(server_info)
            db.execute("UPDATE connectors SET " + ",".join(f"{k}=?" for k in fields) + " WHERE tenant_id=? AND id=?", (*fields.values(), tenant, cid))
        _audit(db, tenant, uid, "workspace", "connector.test", status, connector=row, detail=message, duration_ms=duration)
    return get(uid, tenant, cid)


def refresh_form(uid, tenant, cid, tool_name):
    """Read one form of an application without an API again before it is filled, so that records fit it as it is today.
    Returns whether anything changed. The known form is kept when the application does not answer."""
    with storage.connection() as db:
        _role(db, uid, tenant)
        row = _row(db, tenant, cid)
    tool = next((t for t in _tools(row) if t["name"] == tool_name), None)
    if row["template"] != WEBAPP or not tool or not tool.get("form"):
        return False
    secret = _decrypt(row["secret"])
    username, _, password = secret.partition(":") if row["auth_type"] == "basic" else ("", "", "")
    try:
        fresh = webapp_connector.read_form(row["base_url"], username, password, tool, (storage_key(), cid, row["version"], hashlib.sha256(secret.encode()).hexdigest()))
    except (webapp_connector.WebAppError, connector_http.EgressError, ConnectionError):
        _log.info("The form %s could not be read again", tool_name, exc_info=True)
        return False
    if fresh == tool:
        return False
    with storage.connection() as db:
        current = _row(db, tenant, cid)
        if current["version"] != row["version"]:
            return False
        db.execute("UPDATE connectors SET tools=? WHERE tenant_id=? AND id=?", (json.dumps([fresh if t["name"] == tool_name else t for t in _tools(current)]), tenant, cid))
    return True


def available_tools(uid, tenant):
    """Enabled tools across active connectors, for agents and the AADHI MCP server."""
    with storage.connection() as db:
        role = _role(db, uid, tenant)
        rows = db.execute("SELECT * FROM connectors WHERE tenant_id=? AND status='active' ORDER BY created_at,id", (tenant,)).fetchall()
    result = []
    for row in map(dict, rows):
        policy = json.loads(row["tool_policy"] or "{}")
        for tool in _tools(row):
            if _enabled(policy, tool) and (tool["access"] == "read" or role in ("owner", "admin")):
                result.append({"connector_id": row["id"], "connector": row["name"], "kind": row["kind"],
                               **{k: v for k, v in tool.items() if k != "form"}})
    return result


def call_tool(uid, tenant, cid, tool_name, arguments, *, channel="workspace"):
    arguments = arguments if arguments is not None else {}
    with storage.connection() as db:
        role = _role(db, uid, tenant)
        _require_running(db, tenant)
        row = _row(db, tenant, cid)
        if row["status"] != "active":
            raise PermissionError("Connector is disabled")
        tool = next((t for t in _tools(row) if t["name"] == tool_name), None)
        if not tool:
            raise LookupError("Tool not found. Test the connector to refresh its tools.")
        denied = None
        if not _enabled(json.loads(row["tool_policy"] or "{}"), tool):
            denied = "This tool is disabled for your organization"
        elif tool["access"] == "write" and role not in ("owner", "admin"):
            denied = "Write tools require owner or admin"
        else:
            _reserve_call(db, row)
    if denied:
        # Record the refusal in its own transaction so it survives the error response.
        with storage.connection() as db:
            _audit(db, tenant, uid, channel, "tool.call", "denied", connector=row, tool=tool_name, detail=denied)
        raise PermissionError(denied)
    if row["kind"] != "mcp":
        _validate_args(tool["input_schema"], arguments)
    elif not isinstance(arguments, dict) or len(json.dumps(arguments)) > MAX_ARGUMENT_BYTES:
        raise ValueError("Arguments must be a JSON object under 64 KB")
    started, outcome, detail = time.monotonic(), "ok", None
    try:
        if catalogue.BY_ID.get(row["template"], {}).get("helper"):
            try:
                result = _json_result(helpers.call(row, catalogue.BY_ID[row["template"]]["helper"], tool_name, arguments))
            except helpers.HelperBusy as exc:
                raise Busy(str(exc))
            except helpers.HelperUncertain as exc:
                raise Uncertain(str(exc))
            except helpers.HelperError as exc:
                raise ConnectorError(str(exc))
        elif row["kind"] == "builtin":
            with storage.connection() as db:
                result = _json_result(sample_erp.call(db, tenant, cid, uid, tool_name, arguments))
        elif row["template"] == SMTP:
            username, _, password = _decrypt(row["secret"]).partition(":")
            try:
                data = smtp_mail.send(row["base_url"], username, password, arguments, sender_name=row["name"][:60])
            except smtp_mail.MailError as exc:
                raise ConnectorError(str(exc))
            result = _json_result(data)
        elif row["template"] == WEBAPP:
            secret = _decrypt(row["secret"])
            username, _, password = secret.partition(":") if row["auth_type"] == "basic" else ("", "", "")
            try:
                data, is_error = webapp_connector.call(row["base_url"], username, password, tool, arguments,
                                                       session_key=(storage_key(), cid, row["version"], hashlib.sha256(secret.encode()).hexdigest()))
            except webapp_connector.Busy as exc:
                raise Busy(str(exc), exc.retry_after)
            except webapp_connector.Uncertain as exc:
                raise Uncertain(str(exc))
            except webapp_connector.SignInError as exc:
                raise SignInFailed(str(exc))
            except webapp_connector.WebAppError as exc:
                raise ConnectorError(str(exc))
            result = _json_result(data, is_error=is_error)
        elif row["kind"] == "mcp":
            with MCPClient(row["base_url"], _auth_headers(row, _decrypt(row["secret"]))) as client:
                result = _normalize_mcp_result(client.call_tool(tool_name, arguments))
        else:
            op = next(o for o in catalogue.BY_ID[row["template"]]["operations"] if o["name"] == tool_name)
            result = _rest_request(row, _decrypt(row["secret"]), op, arguments)
        if result["is_error"]:
            outcome = "tool_error"
        return {"connector_id": cid, "connector": row["name"], "tool": tool_name, **result}
    except LookupError as exc:
        outcome, detail = "error", str(exc)
        raise ConnectorError(str(exc))
    except (ConnectorError, ValueError) as exc:
        outcome, detail = "error", str(exc)
        raise
    finally:
        with storage.connection() as db:
            _audit(db, tenant, uid, channel, "tool.call", outcome, connector=row, tool=tool_name,
                   detail=detail or ("arguments: " + ", ".join(sorted(arguments)) if arguments else None),
                   duration_ms=int((time.monotonic() - started) * 1000))
