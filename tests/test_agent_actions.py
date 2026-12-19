import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs

from fastapi.testclient import TestClient

from services.core import agent_actions
from services.core.main import app

LOGIN = """<html><title>Acme ERP</title><body><form action="/login" method="post">
<label for="em">Email</label><input id="em" type="email" name="email"><input type="password" name="password">
<input type="hidden" name="token" value="t1"><button>Login</button></form></body></html>"""
HOME = """<html><title>Dashboard</title><body><a href="/add_customer">Add Customer</a><a href="/customers">Customers</a>
<a href="/logout">Logout</a><a href="/backup">Backup</a></body></html>"""
FORM = """<html><body><h1>Add Customer</h1><form id="cf" action="/add_customer" method="post">
<input type="hidden" name="csrf" value="fresh"><label for="n">Customer name</label><input id="n" name="customer_name" required>
<input name="city"><select name="group"><option value="retail">Retail</option><option value="wholesale">Wholesale</option></select>
<textarea name="address"></textarea><button type="submit">Save</button></form></body></html>"""


class FakeErp(BaseHTTPRequestHandler):
    customers = []
    reject = False

    def _session(self):
        return "sid=ok" in (self.headers.get("Cookie") or "")

    def _send(self, code, body, ctype="text/html", headers=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        if self.path in ("/", "/login"):
            return self._send(200, LOGIN)
        if not self._session():
            return self._send(302, "", headers=[("Location", "/login")])
        if self.path == "/home":
            return self._send(200, HOME)
        if self.path == "/add_customer":
            return self._send(200, FORM)
        if self.path == "/customers":
            rows = "".join(f"<tr><td>{c['customer_name'][0]}</td></tr>" for c in self.customers)
            return self._send(200, f"<table><tr><th>Name</th></tr>{rows}</table>")
        self._send(404, "missing")

    def do_POST(self):
        data = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        if self.path == "/login":
            if data.get("email") == ["admin@acme.test"] and data.get("password") == ["pw"] and data.get("token") == ["t1"]:
                return self._send(302, "", headers=[("Location", "/home"), ("Set-Cookie", "sid=ok; Path=/")])
            return self._send(200, LOGIN.replace("<body>", "<body><div class='alert alert-danger'>Wrong password</div>"))
        if self.path == "/add_customer" and self._session():
            if FakeErp.reject:
                return self._send(200, json.dumps({"status": "error", "message": "Data modification is not allowed."}), "application/json")
            assert data["csrf"] == ["fresh"]
            FakeErp.customers.append(data)
            return self._send(200, json.dumps({"status": 1, "msg": "Customer added"}), "application/json")
        self._send(403, "no")

    def log_message(self, *args):
        pass


class AgentActionTests(unittest.TestCase):
    def setUp(self):
        FakeErp.customers, FakeErp.reject = [], False
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeErp)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_connect_any_web_erp_and_post_approved_records(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"AADHI_DB_PATH": d + "/t.db", "AADHI_CONNECTOR_ALLOW_PRIVATE": "1"}), TestClient(app) as client:
            creds = {"email": "owner@example.test", "password": "long-password-owner"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            h = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            base = f"/api/tenants/{tenant}"
            url = f"http://127.0.0.1:{self.server.server_port}"
            bad = client.post(base + "/connectors", json={"template": "webapp_forms", "name": "Acme ERP", "base_url": url, "auth_type": "basic", "secret": "admin@acme.test:nope"}, headers=h).json()
            self.assertEqual(client.post(f"{base}/connectors/{bad['id']}/test", headers=h).json()["last_test"]["status"], "auth_failed")
            conn = client.post(base + "/connectors", json={"template": "webapp_forms", "name": "Acme ERP 2", "base_url": url, "auth_type": "basic", "secret": "admin@acme.test:pw"}, headers=h).json()
            tested = client.post(f"{base}/connectors/{conn['id']}/test", headers=h).json()
            self.assertEqual(tested["last_test"]["status"], "ok", tested["last_test"])
            tool = next(t for t in tested["tools"] if t["access"] == "write")
            self.assertEqual(tool["name"], "submit_add_customer")
            self.assertNotIn("form", tool)
            self.assertEqual(tool["input_schema"]["properties"]["group"]["enum"], ["retail", "wholesale"])
            targets = client.get(base + "/agent-actions/targets", headers=h).json()
            self.assertFalse(next(t for t in targets if t["tool"] == tool["name"])["enabled"])
            client.put(f"{base}/connectors/{conn['id']}/tools/{tool['name']}", json={"enabled": True}, headers=h)
            with patch.object(agent_actions, "_generate", return_value=[{"customer_name": "Vetri Automation", "city": "Chennai", "group": "wholesale", "bogus": "x"},
                                                                         {"customer_name": "Nova Packaging", "group": "nope"}]):
                created = client.post(base + "/agent-actions", json={"agent": "crm", "instruction": "Generate 2 leads in Chennai",
                                                                    "connector_id": conn["id"], "tool": tool["name"]}, headers=h)
            self.assertEqual(created.status_code, 201, created.text)
            action = created.json()
            self.assertEqual(action["status"], "awaiting_approval")
            self.assertEqual(action["records"][0], {"customer_name": "Vetri Automation", "city": "Chennai", "group": "wholesale"})
            self.assertNotIn("group", action["records"][1])
            approvals = client.get(base + "/approvals", headers=h).json()
            self.assertTrue(any(a["kind"] == "action" and a["id"] == action["id"] for a in approvals["items"]))
            self.assertGreaterEqual(client.get(base + "/notifications", headers=h).json()["unread"], 1)
            decided = client.post(f"{base}/approvals/action/{action['id']}", json={"approve": True}, headers=h).json()
            self.assertEqual(decided["status"], "queued")
            self.assertTrue(agent_actions.run_due())
            done = client.get(f"{base}/agent-actions/{action['id']}", headers=h).json()
            self.assertEqual(done["status"], "succeeded", done)
            self.assertEqual([c["customer_name"] for c in FakeErp.customers], [["Vetri Automation"], ["Nova Packaging"]])
            feed = client.get(base + "/activity", headers=h).json()
            item = next(i for i in feed["items"] if i["kind"] == "action")
            self.assertEqual(item["status"], "succeeded")
            self.assertEqual([s["state"] for s in item["steps"]][-2:], ["done", "done"])
            notes = client.get(base + "/notifications", headers=h).json()["items"]
            self.assertIn("posted 2 of 2", notes[0]["title"])
            # A system that refuses changes is reported per record, not hidden.
            FakeErp.reject = True
            with patch.object(agent_actions, "_generate", side_effect=RuntimeError("model down")):
                second = client.post(base + "/agent-actions", json={"agent": "erp", "instruction": "Create 2 customers",
                                                                   "connector_id": conn["id"], "tool": tool["name"]}, headers=h).json()
            self.assertEqual(second["generated_by"], "rules")
            self.assertEqual(len(second["records"]), 2)
            client.post(f"{base}/approvals/action/{second['id']}", json={"approve": True}, headers=h)
            agent_actions.run_due()
            failed = client.get(f"{base}/agent-actions/{second['id']}", headers=h).json()
            self.assertEqual(failed["status"], "failed")
            self.assertIn("not allowed", failed["error"])
            read = client.post(f"{base}/connectors/{conn['id']}/tools/read_page/call", json={"arguments": {"path": "/customers"}}, headers=h).json()
            self.assertIn("Vetri Automation", json.dumps(read))


if __name__ == "__main__":
    unittest.main()
