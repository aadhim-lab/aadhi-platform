import base64
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import uvicorn
from fastapi.testclient import TestClient

from services.core import connector_http
from services.core.main import app
from services.core.storage import connection


def _account(client, name):
    credentials = {"email": name + "@example.test", "password": "long-password-" + name}
    tenant = client.post("/api/register", json={**credentials, "tenant_name": name}).json()["tenant_id"]
    token = client.post("/api/login", json=credentials).json()["access_token"]
    return tenant, {"Authorization": "Bearer " + token}


class FakeMCPHandler(BaseHTTPRequestHandler):
    """Streamable HTTP MCP server answering over SSE with a session id."""
    seen = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeMCPHandler.seen.append({"method": body.get("method"), "auth": self.headers.get("Authorization"),
                                    "session": self.headers.get("Mcp-Session-Id"), "protocol": self.headers.get("MCP-Protocol-Version")})
        if "id" not in body:
            self.send_response(202)
            self.end_headers()
            return
        method = body["method"]
        if method == "initialize":
            result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake-erp", "version": "9.1"}}
        elif method == "tools/list":
            result = {"tools": [
                {"name": "lookup_order", "description": "Read an order", "inputSchema": {"type": "object"}, "annotations": {"readOnlyHint": True}},
                {"name": "cancel_order", "description": "Cancel an order", "inputSchema": {"type": "object"}},
            ]}
        elif method == "tools/call":
            result = {"content": [{"type": "text", "text": "order " + body["params"]["arguments"].get("id", "?") + " is open"}],
                      "structuredContent": {"status": "open"}}
        else:
            result = {}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        if method == "initialize":
            self.send_header("Mcp-Session-Id", "session-123")
        self.end_headers()
        # A progress notification first, then the response; the stream then stays open briefly.
        self.wfile.write(b'event: message\ndata: {"jsonrpc":"2.0","method":"notifications/progress","params":{}}\n\n')
        self.wfile.write(("event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result}) + "\n\n").encode())
        self.wfile.flush()

    def do_DELETE(self):
        FakeMCPHandler.seen.append({"method": "DELETE", "session": self.headers.get("Mcp-Session-Id")})
        self.send_response(204)
        self.end_headers()


class FakeRESTHandler(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *args):
        pass

    def _reply(self):
        FakeRESTHandler.seen.append({"method": self.command, "path": self.path, "auth": self.headers.get("Authorization")})
        if self.headers.get("Authorization") != "Basic " + base64.b64encode(b"svc:pw").decode():
            self.send_response(401)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"path": self.path, "items": [1, 2]}).encode())

    do_GET = do_POST = _reply


def _serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class EgressPolicyTests(unittest.TestCase):
    def test_refuses_unsafe_destinations(self):
        with patch.dict(os.environ, {"AADHI_CONNECTOR_ALLOW_PRIVATE": ""}):
            for url in ("http://example.com/mcp", "https://example.com:8443/mcp", "https://user:pw@example.com/", "ftp://example.com"):
                with self.assertRaises(connector_http.EgressError, msg=url):
                    connector_http.request("GET", url)
            private = lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443))]
            metadata = lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))]
            for resolver in (private, metadata):
                with self.assertRaises(connector_http.EgressError):
                    connector_http.request("GET", "https://erp.example.com/api", resolver=resolver)
            with self.assertRaises(connector_http.EgressError):
                connector_http.request("GET", "https://localhost/api")


class ConnectorApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"AADHI_DB_PATH": self.directory.name + "/test.db", "AADHI_CONNECTOR_ALLOW_PRIVATE": "1"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.directory.cleanup()

    def test_builtin_connector_governance_and_audit(self):
        with TestClient(app) as client:
            tenant, owner = _account(client, "alice")
            other_tenant, outsider = _account(client, "mallory")
            _, member = _account(client, "bob")
            code = client.post(f"/api/tenants/{tenant}/invitations", json={"email": "bob@example.test"}, headers=owner).json()["code"]
            self.assertEqual(client.post("/api/invitations/redeem", json={"code": code}, headers=member).status_code, 200)

            directory = client.get("/api/connectors/directory").json()
            self.assertTrue({"sample_erp", "mcp_custom", "rest_sap_odata", "rest_salesforce"} <= {t["id"] for t in directory})

            base = f"/api/tenants/{tenant}/connectors"
            self.assertEqual(client.post(base, json={"template": "sample_erp"}, headers=member).status_code, 403)
            self.assertEqual(client.post(base, json={"template": "nope"}, headers=owner).status_code, 422)
            connector = client.post(base, json={"template": "sample_erp"}, headers=owner).json()
            cid = connector["id"]
            self.assertEqual(client.get(f"{base}/{cid}", headers=outsider).status_code, 403)
            self.assertEqual(client.get(f"/api/tenants/{other_tenant}/connectors/{cid}", headers=outsider).status_code, 404)

            detail = client.get(f"{base}/{cid}", headers=member).json()
            enabled = {t["name"]: t["enabled"] for t in detail["tools"]}
            self.assertTrue(enabled["three_way_match"])
            self.assertFalse(enabled["create_requisition"])

            call = lambda tool, args, who: client.post(f"{base}/{cid}/tools/{tool}/call", json={"arguments": args}, headers=who)
            match = call("three_way_match", {"id": "PO-4500002"}, member)
            self.assertEqual(match.status_code, 200)
            self.assertEqual(match.json()["structured"]["result"], "exceptions")
            self.assertEqual(call("three_way_match", {"id": "PO-4500002", "extra": 1}, member).status_code, 422)
            self.assertEqual(call("get_purchase_order", {"id": "PO-missing"}, member).status_code, 502)
            self.assertEqual(call("create_requisition", {"sku": "SKU-1005", "quantity": 5}, owner).status_code, 403)

            self.assertEqual(client.put(f"{base}/{cid}/tools/create_requisition", json={"enabled": True}, headers=member).status_code, 403)
            self.assertEqual(client.put(f"{base}/{cid}/tools/create_requisition", json={"enabled": True}, headers=owner).status_code, 200)
            self.assertEqual(call("create_requisition", {"sku": "SKU-1005", "quantity": 5}, member).status_code, 403)
            created = call("create_requisition", {"sku": "SKU-1005", "quantity": 5}, owner)
            self.assertEqual(created.status_code, 200)
            listed = call("list_requisitions", {}, member).json()["structured"]["requisitions"]
            self.assertEqual([r["id"] for r in listed], [created.json()["structured"]["id"]])

            self.assertEqual(client.patch(f"{base}/{cid}", json={"status": "disabled"}, headers=owner).status_code, 200)
            self.assertEqual(call("list_suppliers", {}, member).status_code, 403)

            self.assertEqual(client.get(f"/api/tenants/{tenant}/connector-audit", headers=member).status_code, 403)
            audit = client.get(f"/api/tenants/{tenant}/connector-audit", headers=owner).json()
            actions = {(a["action"], a["outcome"]) for a in audit}
            self.assertIn(("tool.call", "denied"), actions)
            self.assertIn(("tool.enable", "ok"), actions)
            self.assertTrue(all("SKU-1005" not in (a["detail"] or "") for a in audit))

            self.assertEqual(client.delete(f"{base}/{cid}", headers=owner).status_code, 204)
            self.assertEqual(client.get(base, headers=owner).json(), [])

    def test_remote_mcp_connector_over_sse_with_encrypted_secret(self):
        server = _serve(FakeMCPHandler)
        FakeMCPHandler.seen.clear()
        try:
            with TestClient(app) as client:
                tenant, owner = _account(client, "alice")
                base = f"/api/tenants/{tenant}/connectors"
                url = f"http://127.0.0.1:{server.server_port}/mcp"
                self.assertEqual(client.post(base, json={"template": "mcp_custom", "base_url": url, "auth_type": "bearer"}, headers=owner).status_code, 422)
                connector = client.post(base, json={"template": "mcp_custom", "name": "Plant ERP", "base_url": url,
                                                    "auth_type": "bearer", "secret": "s3cret-token"}, headers=owner).json()
                self.assertNotIn("secret", connector)
                self.assertTrue(connector["has_secret"])
                with connection() as db:
                    stored = db.execute("SELECT secret FROM connectors WHERE id=?", (connector["id"],)).fetchone()["secret"]
                self.assertNotIn("s3cret-token", stored)

                tested = client.post(f"{base}/{connector['id']}/test", headers=owner).json()
                self.assertEqual(tested["last_test"]["status"], "ok")
                self.assertEqual(tested["server_info"]["name"], "fake-erp")
                tools = {t["name"]: t for t in tested["tools"]}
                self.assertEqual(tools["lookup_order"]["access"], "read")
                self.assertTrue(tools["lookup_order"]["enabled"])
                self.assertEqual(tools["cancel_order"]["access"], "write")
                self.assertFalse(tools["cancel_order"]["enabled"])

                result = client.post(f"{base}/{connector['id']}/tools/lookup_order/call", json={"arguments": {"id": "42"}}, headers=owner).json()
                self.assertEqual(result["content"][0]["text"], "order 42 is open")
                self.assertEqual(result["structured"], {"status": "open"})

                self.assertTrue(all(s.get("auth") == "Bearer s3cret-token" for s in FakeMCPHandler.seen if s["method"] != "DELETE"))
                after_init = [s for s in FakeMCPHandler.seen if s["method"] in ("tools/list", "tools/call")]
                self.assertTrue(all(s["session"] == "session-123" and s["protocol"] == "2025-06-18" for s in after_init))
                self.assertIn("DELETE", [s["method"] for s in FakeMCPHandler.seen])
        finally:
            server.shutdown()
            server.server_close()

    def test_rest_connector_auth_and_path_safety(self):
        server = _serve(FakeRESTHandler)
        try:
            with TestClient(app) as client:
                tenant, owner = _account(client, "alice")
                base = f"/api/tenants/{tenant}/connectors"
                url = f"http://127.0.0.1:{server.server_port}/api"
                connector = client.post(base, json={"template": "rest_custom", "base_url": url, "auth_type": "basic", "secret": "svc:pw"}, headers=owner).json()
                cid = connector["id"]
                self.assertEqual(client.post(f"{base}/{cid}/test", headers=owner).json()["last_test"]["status"], "ok")
                ok = client.post(f"{base}/{cid}/tools/http_get/call", json={"arguments": {"path": "/orders", "query": {"top": 5}}}, headers=owner).json()
                self.assertEqual(ok["structured"]["path"], "/api/orders?top=5")
                for bad in ("orders", "/../admin", "/x?y=1", "http://evil/"):
                    response = client.post(f"{base}/{cid}/tools/http_get/call", json={"arguments": {"path": bad}}, headers=owner)
                    self.assertEqual(response.status_code, 422, bad)
                client.patch(f"{base}/{cid}", json={"secret": "svc:wrong"}, headers=owner)
                self.assertEqual(client.post(f"{base}/{cid}/test", headers=owner).json()["last_test"]["status"], "auth_failed")
                denied = client.post(f"{base}/{cid}/tools/http_get/call", json={"arguments": {"path": "/orders"}}, headers=owner)
                self.assertEqual(denied.status_code, 502)
                self.assertIn("credentials", denied.json()["detail"])
        finally:
            server.shutdown()
            server.server_close()


class McpServerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"AADHI_DB_PATH": self.directory.name + "/test.db", "AADHI_CONNECTOR_ALLOW_PRIVATE": "1"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.directory.cleanup()

    def rpc(self, client, token, method, params=None, rpc_id=1, **headers):
        message = {"jsonrpc": "2.0", "id": rpc_id, "method": method}
        if params is not None:
            message["params"] = params
        return client.post("/mcp", json=message, headers={"Authorization": "Bearer " + token, **headers})

    def test_tokens_scopes_and_protocol(self):
        with TestClient(app) as client:
            tenant, owner = _account(client, "alice")
            erp = client.post(f"/api/tenants/{tenant}/connectors", json={"template": "sample_erp"}, headers=owner).json()["id"]
            client.put(f"/api/tenants/{tenant}/connectors/{erp}/tools/create_requisition", json={"enabled": True}, headers=owner)
            read = client.post(f"/api/tenants/{tenant}/mcp-tokens", json={"name": "Cursor", "scope": "read"}, headers=owner).json()
            write = client.post(f"/api/tenants/{tenant}/mcp-tokens", json={"name": "Claude", "scope": "write"}, headers=owner).json()
            self.assertTrue(read["token"].startswith("aadhi_mcp_"))
            self.assertNotIn("token", client.get(f"/api/tenants/{tenant}/mcp-tokens", headers=owner).json()[0])

            self.assertEqual(client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code, 401)
            self.assertEqual(self.rpc(client, "aadhi_mcp_wrong", "ping").status_code, 401)
            self.assertEqual(self.rpc(client, read["token"], "ping", Origin="https://evil.example").status_code, 403)
            self.assertEqual(client.get("/mcp").status_code, 405)

            init = self.rpc(client, read["token"], "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}).json()
            self.assertEqual(init["result"]["protocolVersion"], "2025-06-18")
            self.assertIn("tools", init["result"]["capabilities"])
            note = client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers={"Authorization": "Bearer " + read["token"]})
            self.assertEqual(note.status_code, 202)
            self.assertEqual(self.rpc(client, read["token"], "nope").json()["error"]["code"], -32601)

            read_tools = {t["name"] for t in self.rpc(client, read["token"], "tools/list").json()["result"]["tools"]}
            write_tools = {t["name"] for t in self.rpc(client, write["token"], "tools/list").json()["result"]["tools"]}
            self.assertNotIn("create_task", read_tools)
            self.assertIn("create_task", write_tools)
            self.assertEqual(self.rpc(client, read["token"], "tools/call", {"name": "create_task", "arguments": {"description": "x"}}).json()["error"]["code"], -32602)

            listed = self.rpc(client, read["token"], "tools/call", {"name": "list_connector_tools", "arguments": {}}).json()["result"]
            self.assertNotIn("create_requisition", {t["tool"] for t in listed["structuredContent"]["tools"]})
            call = lambda token, tool, args: self.rpc(client, token, "tools/call", {"name": "call_connector_tool", "arguments": {"connector_id": erp, "tool": tool, "arguments": args}}).json()["result"]
            inventory = call(read["token"], "get_inventory", {"below_reorder_only": True})
            self.assertFalse(inventory["isError"])
            self.assertEqual(inventory["structuredContent"]["count"], 3)
            denied = call(read["token"], "create_requisition", {"sku": "SKU-1002", "quantity": 10})
            self.assertTrue(denied["isError"])
            self.assertIn("read-only", denied["content"][0]["text"])
            self.assertFalse(call(write["token"], "create_requisition", {"sku": "SKU-1002", "quantity": 10})["isError"])

            task = self.rpc(client, write["token"], "tools/call", {"name": "create_task", "arguments": {"description": "[1,2,3]", "agent_id": "56"}}).json()["result"]
            self.assertFalse(task["isError"])
            self.assertEqual(task["structuredContent"]["plan"]["status"], "requires_review")
            jobs = client.get(f"/api/tenants/{tenant}/jobs", headers=owner).json()
            self.assertEqual(jobs[0]["id"], task["structuredContent"]["task_id"])

            resources = self.rpc(client, read["token"], "resources/read", {"uri": "aadhi://agents/catalogue"}).json()["result"]
            self.assertEqual(len(json.loads(resources["contents"][0]["text"])), 159)
            prompt = self.rpc(client, read["token"], "prompts/get", {"name": "erp_exception_review", "arguments": {}}).json()["result"]
            self.assertIn("three_way_match", prompt["messages"][0]["content"]["text"])

            self.assertEqual(client.delete(f"/api/tenants/{tenant}/mcp-tokens/{read['id']}", headers=owner).status_code, 204)
            self.assertEqual(self.rpc(client, read["token"], "ping").status_code, 401)
            audit = client.get(f"/api/tenants/{tenant}/connector-audit", headers=owner).json()
            self.assertTrue(any(a["channel"] == "mcp" and a["tool"] == "create_requisition" and a["outcome"] == "ok" for a in audit))

    def test_aadhi_connects_to_aadhi_over_mcp(self):
        """Interoperability: AADHI's MCP client discovers and calls AADHI's own MCP server over real HTTP."""
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            with TestClient(app) as client:
                tenant, owner = _account(client, "alice")
                token = client.post(f"/api/tenants/{tenant}/mcp-tokens", json={"name": "loop", "scope": "read"}, headers=owner).json()["token"]
                base = f"/api/tenants/{tenant}/connectors"
                cid = client.post(base, json={"template": "mcp_custom", "name": "AADHI (self)", "base_url": f"http://127.0.0.1:{port}/mcp",
                                              "auth_type": "bearer", "secret": token}, headers=owner).json()["id"]
                tested = client.post(f"{base}/{cid}/test", headers=owner).json()
                self.assertEqual(tested["last_test"]["status"], "ok", tested["last_test"])
                self.assertEqual(tested["server_info"]["name"], "aadhi")
                self.assertIn("search_agents", {t["name"] for t in tested["tools"]})
                found = client.post(f"{base}/{cid}/tools/search_agents/call", json={"arguments": {"query": "inventory"}}, headers=owner).json()
                self.assertEqual(found["structured"]["agents"][0]["name"], "Inventory Management Agent")
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    unittest.main()
