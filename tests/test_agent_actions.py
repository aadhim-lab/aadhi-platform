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
from services.core.storage import connection
from services.core.main import app

LOGIN = """<html><title>Acme ERP</title><body><form action="/login" method="post">
<label for="em">Email</label><input id="em" type="email" name="email"><input type="password" name="password">
<input type="hidden" name="token" value="t1"><button>Login</button></form></body></html>"""
HOME = """<html><title>Dashboard</title><body><a href="/add_customer">Add Customer</a><a href="/customers">Customers</a>
<a href="/customer_list">Manage Customers</a><a href="/product/manage_product">Manage Products</a><a href="/logout">Logout</a><a href="/backup">Backup</a></body></html>"""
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
        if self.path == "/customer_list":
            return self._send(200, "<h1>Customers</h1><table><tr><th>Sl</th><th>Customer Name</th><th>Email</th><th>City</th><th>Action</th></tr>"
                              "<tr><td>1</td><td>Vetri Automation</td><td>buy@vetri.example</td><td>Chennai</td><td>Edit</td></tr>"
                              "<tr><td>2</td><td>Nova Packaging</td><td>ops@nova.example</td><td>Pune</td><td>Edit</td></tr>"
                              "<tr><td>3</td><td>No Mail Traders</td><td></td><td>Delhi</td><td>Edit</td></tr></table>")
        if self.path == "/product/manage_product":
            return self._send(200, "<h1>Products</h1><table class='calc'><tr><th>7</th><th>8</th><th>9</th><th>CE</th></tr><tr><td>4</td><td>5</td><td>6</td><td>,</td></tr>"
                              "<tr><td>1</td><td>2</td><td>3</td><td>*</td></tr><tr><td>0</td><td>.</td><td>-</td><td>+</td></tr></table><table id='ProductList'><thead><tr><th>Sl</th><th>Product Name</th><th>Price</th><th>Image</th><th>Note</th><th>Action</th></tr></thead>"
                              "<tbody></tbody></table><input type='hidden' name='csrf_test_name' value='c1'>"
                              "<script>var base_url='/';$('#ProductList').DataTable({serverSide:true,ajax:{url: base_url + 'product/CheckProductList',type:'POST'}});</script>")
        self._send(404, "missing")

    def do_POST(self):
        data = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        if self.path == "/login":
            if data.get("email") == ["admin@acme.test"] and data.get("password") == ["pw"] and data.get("token") == ["t1"]:
                return self._send(302, "", headers=[("Location", "/home"), ("Set-Cookie", "sid=ok; Path=/")])
            return self._send(200, LOGIN.replace("<body>", "<body><div class='alert alert-danger'>Wrong password</div>"))
        if self.path == "/product/CheckProductList" and self._session() and data.get("csrf_test_name") == ["c1"]:
            return self._send(200, json.dumps({"draw": 1, "recordsTotal": 2, "data": [["1", "<a href='#'>Ball bearing 6204</a>", "120.00", "<img src='x.png'>", "", "<button>Edit</button>"],
                                                                                        ["2", "Shaft seal", "45.50", "", "", ""]]}), "application/json")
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

    def test_sample_company_lists_records_and_takes_approved_requests(self):
        """The first thing a new user tries: read the sample company's lists, then create requests in it."""
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"AADHI_DB_PATH": d + "/t.db"}), TestClient(app) as client:
            creds = {"email": "owner@example.test", "password": "long-password-owner"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            h = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            base = f"/api/tenants/{tenant}"
            conn = client.post(base + "/connectors", json={"template": "sample_erp", "name": "Sample company"}, headers=h).json()["id"]
            self.assertEqual(client.post(f"{base}/connectors/{conn}/test", headers=h).json()["last_test"]["status"], "ok")
            client.put(f"{base}/connectors/{conn}/tools/create_requisition", json={"enabled": True}, headers=h)

            def ask(instruction, tool):
                made = client.post(base + "/agent-actions", json={"agent": "erp", "instruction": instruction, "connector_id": conn, "tool": tool}, headers=h)
                self.assertEqual(made.status_code, 201, made.text)
                return made.json()

            with patch.object(agent_actions, "_answer", return_value="Here they are."):
                for instruction, tool, expected in (("Show our suppliers", "list_suppliers", 3), ("Show our purchase orders", "list_purchase_orders", 5),
                                                    ("Show our stock levels", "get_inventory", 5)):
                    self.assertEqual(ask(instruction, tool)["total"], expected, tool)
            generated = [{"sku": "SKU-1002", "quantity": "1,200", "note": "Running low"}, {"sku": "SKU-1005", "quantity": "many"},
                         {"sku": "SKU-9999", "quantity": 4}]
            with patch.object(agent_actions, "_generate", return_value=generated):
                action = ask("Create 1 purchase requisition", "create_requisition")
            self.assertEqual(action["records"], [{"sku": "SKU-1002", "quantity": 1200, "note": "Running low"}])  # a real number, and only complete records
            # An item that the sample company does not have is asked for, not replaced by others.
            wanted = "Create a purchase requisition for 40 units of item BRG-100"
            with patch.object(agent_actions, "_generate", return_value=[{"sku": "BRG-100", "quantity": 40}]):
                self.assertEqual(ask(wanted, "create_requisition")["records"], [{"quantity": 40}])
            with patch.object(agent_actions, "_generate", side_effect=RuntimeError("busy")):
                busy = client.post(base + "/agent-actions", json={"agent": "erp", "instruction": wanted, "connector_id": conn, "tool": "create_requisition"}, headers=h)
                self.assertIn("The AI is busy", busy.json()["detail"])
                self.assertEqual(ask("Create 2 sample requisitions", "create_requisition")["total"], 2)
            client.post(f"{base}/approvals/action/{action['id']}", json={"approve": True}, headers=h)
            self.assertTrue(agent_actions.run_due())
            done = client.get(f"{base}/agent-actions/{action['id']}", headers=h).json()
            self.assertEqual(done["status"], "succeeded", done)
            self.assertIn("created for 1200 x Control board", done["results"][0]["message"])

    def test_a_quantity_is_not_a_number_of_records(self):
        count, title = agent_actions._requested_count, "Create purchase requisition"
        for text, expected in (("Create a purchase requisition for SKU-1005, 40 units", None), ("Raise a requisition of 40 for SKU-1005", None),
                               ("Remind customers who are 14 days late", None), ("Order 40 units on a requisition", None),
                               ("Create 3 sample customers in Chennai", 3), ("raise 2 urgent requisitions", 2), ("add 20 books to the system", None),
                               ("Email the first 5", 5), ("Create 60 requisitions", 25)):
            self.assertEqual(count(text, title), expected, text)
        self.assertEqual(count("add 20 books to the system", "Add Book"), 20)

    def test_made_up_records_only_when_asked_for(self):
        target = {"title": "Create purchase requisition", "connector": "Demo items Ltd"}
        for text, expected in (("In our sample company, raise a purchase requisition for the item that is most short", False),
                               ("Add the new items, for example the ones from Monday", False), ("Raise a requisition in Demo items Ltd", False),
                               ("Book a demo with Ravi", False), ("Create 3 sample requisitions", True), ("Add some dummy data", True),
                               ("Create 2 realistic purchase requisitions", True), ("Generate 5 of them", True), ("Give me a few examples", True)):
            self.assertEqual(agent_actions._wants_examples(text, target), expected, text)

    def test_one_request_is_never_saved_many_times(self):
        """Seen live: "40 units" in a goal's step became 25 identical requisitions in the sample company."""
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"AADHI_DB_PATH": d + "/t.db"}), TestClient(app) as client:
            creds = {"email": "owner@example.test", "password": "long-password-owner"}
            registered = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()
            h = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            tenant = registered["tenant_id"]
            with connection() as db:
                uid = db.execute("SELECT user_id FROM memberships WHERE tenant_id=?", (tenant,)).fetchone()["user_id"]
            base = f"/api/tenants/{tenant}"
            conn = client.post(base + "/connectors", json={"template": "sample_erp", "name": "Sample company"}, headers=h).json()["id"]
            client.post(f"{base}/connectors/{conn}/test", headers=h)
            client.put(f"{base}/connectors/{conn}/tools/create_requisition", json={"enabled": True}, headers=h)
            body = {"agent": "erp", "connector_id": conn, "tool": "create_requisition", "_exact": True, "_said": "in our sample company, order the item that is most short",
                    "instruction": "Create a purchase requisition for SKU-1005, 40 units"}
            same = {"sku": "SKU-1005", "quantity": 40}
            with patch.object(agent_actions, "_generate", return_value=[same] * 25):
                item = agent_actions.create(uid, tenant, body)
                self.assertEqual((item["records"], item["note"]), ([same], "24 left out because they were the same as another record."))
            with connection() as db:
                agent_actions.grant_standing(db, uid, tenant, conn, "Sample company", "create_requisition", "Create purchase requisition")
            for size, status in ((10, "queued"), (11, "awaiting_approval")):  # always allowed, but a long list of an agent's own is checked
                text = "Create requisitions for SKU-1005: " + ", ".join(f"{n} units" for n in range(1, size + 1))
                with patch.object(agent_actions, "_generate", return_value=[{"sku": "SKU-1005", "quantity": n} for n in range(1, size + 1)]):
                    self.assertEqual(agent_actions.create(uid, tenant, {**body, "instruction": text})["status"], status)
            with patch.object(agent_actions, "_generate", return_value=[]), self.assertRaisesRegex(ValueError, "does not make them up"):
                agent_actions.create(uid, tenant, body)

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
            self.assertEqual(action["records"][1]["group"], "retail")  # made-up records get a real choice, never one the form does not have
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
                refused = client.post(base + "/agent-actions", json={"agent": "erp", "instruction": "Create 2 customers",
                                                                    "connector_id": conn["id"], "tool": tool["name"]}, headers=h)
                self.assertEqual(refused.status_code, 422)  # nothing is made up for a customer's own system
                second = client.post(base + "/agent-actions", json={"agent": "erp", "instruction": "Create 2 sample customers",
                                                                   "connector_id": conn["id"], "tool": tool["name"]}, headers=h).json()
            self.assertEqual(second["generated_by"], "rules")
            self.assertTrue(second["invented"])
            self.assertEqual(len(second["records"]), 2)
            client.post(f"{base}/approvals/action/{second['id']}", json={"approve": True}, headers=h)
            agent_actions.run_due()
            failed = client.get(f"{base}/agent-actions/{second['id']}", headers=h).json()
            self.assertEqual(failed["status"], "failed")
            self.assertIn("not allowed", failed["error"])
            read = client.post(f"{base}/connectors/{conn['id']}/tools/read_page/call", json={"arguments": {"path": "/customers"}}, headers=h).json()
            self.assertIn("Vetri Automation", json.dumps(read))

    def test_list_existing_records_and_email_each_after_approval(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"AADHI_DB_PATH": d + "/t.db", "AADHI_CONNECTOR_ALLOW_PRIVATE": "1"}), TestClient(app) as client:
            creds = {"email": "owner@example.test", "password": "long-password-owner"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            h = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            base = f"/api/tenants/{tenant}"
            url = f"http://127.0.0.1:{self.server.server_port}"
            conn = client.post(base + "/connectors", json={"template": "webapp_forms", "name": "Acme ERP", "base_url": url, "auth_type": "basic", "secret": "admin@acme.test:pw"}, headers=h).json()
            tested = client.post(f"{base}/connectors/{conn['id']}/test", headers=h).json()
            lists = [t for t in tested["tools"] if t["access"] == "read" and t["name"].startswith("list_")]
            self.assertEqual([t["title"] for t in lists], ["Manage Customers", "Manage Products"])
            target = next(t for t in client.get(base + "/agent-actions/targets", headers=h).json() if t["tool"] == lists[0]["name"])
            self.assertTrue(target["enabled"])
            self.assertEqual(target["access"], "read")
            with patch.object(agent_actions, "_answer", return_value="2 customers have email addresses."):
                read = client.post(base + "/agent-actions", json={"agent": "erp", "instruction": "How many customers do we have?",
                                                                  "connector_id": conn["id"], "tool": target["tool"]}, headers=h).json()
            self.assertEqual(read["kind"], "read")
            self.assertEqual(read["status"], "succeeded")
            self.assertEqual(len(read["records"]), 3)
            self.assertNotIn("Action", read["records"][0])
            self.assertEqual(read["records"][0]["Customer Name"], "Vetri Automation")
            with patch.object(agent_actions, "_draft_emails", wraps=lambda agent, text, people, model_call=None: [
                    {**p, "subject": "New price list", "body": f"Dear {p['name']}, our new price list is attached."} for p in people]):
                drafted = client.post(base + "/agent-actions", json={"agent": "erp", "instruction": "List our customers and email each one about the new price list",
                                                                     "connector_id": conn["id"], "tool": target["tool"]}, headers=h).json()
            self.assertEqual(drafted["kind"], "email")
            self.assertEqual(drafted["status"], "awaiting_approval")
            self.assertEqual([r["to"] for r in drafted["records"]], ["buy@vetri.example", "ops@nova.example"])
            self.assertEqual(drafted["channel"]["tool"], "outbox")
            client.post(f"{base}/approvals/action/{drafted['id']}", json={"approve": True}, headers=h)
            self.assertTrue(agent_actions.run_due())
            done = client.get(f"{base}/agent-actions/{drafted['id']}", headers=h).json()
            # Without any mail server nothing can leave, and the batch says so instead of claiming success.
            self.assertEqual(done["status"], "failed", done)
            self.assertIn("Not sent", done["results"][0]["message"])

    def test_fetch_records_and_send_them_to_a_named_address(self):
        sent = []
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"AADHI_DB_PATH": d + "/t.db", "AADHI_CONNECTOR_ALLOW_PRIVATE": "1",
                                                                         "AADHI_SMTP_HOST": "smtp.example.test", "AADHI_EMAIL_VERIFICATION": "off"}), \
                patch("services.core.mailer._deliver", side_effect=lambda *a: sent.append(a)), \
                patch("services.core.email_delivery.written", side_effect=ValueError("no model")), TestClient(app) as client:
            creds = {"email": "owner@example.test", "password": "long-password-owner"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            h = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            base = f"/api/tenants/{tenant}"
            url = f"http://127.0.0.1:{self.server.server_port}"
            conn = client.post(base + "/connectors", json={"template": "webapp_forms", "name": "Acme ERP", "base_url": url, "auth_type": "basic", "secret": "admin@acme.test:pw"}, headers=h).json()
            client.post(f"{base}/connectors/{conn['id']}/test", headers=h)
            # The person left "Add Customer" selected; the request is a read, so the agent reads the product list instead.
            done = client.post(base + "/agent-actions", json={"agent": "erp", "instruction": "fetch products from the system and send email to mechvignesh65@gmail.com now",
                                                              "connector_id": conn["id"], "tool": "submit_add_customer"}, headers=h).json()
            self.assertEqual(done.get("tool_title"), "Manage Products", done)
            self.assertEqual(done["kind"], "email")
            self.assertEqual(done["status"], "queued")  # the owner typed the address: no second approval
            self.assertEqual(done["records"][0]["to"], "mechvignesh65@gmail.com")
            self.assertTrue(done["records"][0]["subject"].startswith("Products: 2 records from Acme ERP"), done["records"][0]["subject"])
            self.assertEqual(done["records"][0]["table"][0], {"Product Name": "Ball bearing 6204", "Price": "120.00"})
            self.assertTrue(agent_actions.run_due())
            finished = client.get(f"{base}/agent-actions/{done['id']}", headers=h).json()
            self.assertEqual(finished["status"], "succeeded", finished)
            self.assertEqual(sent[0][0], "mechvignesh65@gmail.com")
            self.assertIn("Shaft seal", sent[0][3])
            missing = client.post(base + "/agent-actions", json={"agent": "erp", "instruction": "fetch invoices and email them to a@example.com",
                                                                 "connector_id": conn["id"], "tool": "submit_add_customer"}, headers=h)
            self.assertEqual(missing.status_code, 404)
            self.assertIn("no list page for invoice", missing.json()["detail"])
            # A Builder agent and a task that ask for the same records read the connected system too.
            agents = f"{base}/custom-agents"
            agent = client.post(agents, json={"purpose": "Fetch products from our ERP every morning"}, headers=h).json()
            self.assertEqual(agent["template"], "custom")
            run = client.post(f"{agents}/{agent['id']}/runs", headers=h).json()
            self.assertEqual(run["status"], "completed", run)
            self.assertIn("Ball bearing 6204", run["items"][0]["draft"])
            from services.core import email_delivery, runtime
            from services.core.erp_agent import current_tenant
            uid = client.get("/api/me", headers=h).json().get("id") or client.get("/api/me", headers=h).json().get("user_id")
            scope, job = current_tenant.set(tenant), email_delivery.current_run.set({"run": "r1", "uid": uid, "job": "list products from the ERP"})
            try:
                result = runtime.expert({"name": "ERP Agent"}, "list products from the ERP")
            finally:
                email_delivery.current_run.reset(job)
                current_tenant.reset(scope)
            self.assertIn("Shaft seal", result["output"])


if __name__ == "__main__":
    unittest.main()
