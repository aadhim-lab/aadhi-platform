"""An agent working in a customer's own web application that has no API: a library system."""
import os
import tempfile
import threading
import unittest
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs

from fastapi.testclient import TestClient

from services.core import agent_builder, app_agent, email_delivery
from services.core.main import app

REQUEST = ("i have an existing application, i want to handle operations on daily basis\n"
           "Application: Library Management Solution. Each run: Add Book, List Over Due Books Reminder, Check Active Issues. "
           "Flag or send: If operations gets interrupted and provide email id daily.")
TODAY = datetime.now(app_agent.IST).date()


def _day(offset):
    return (TODAY + timedelta(days=offset)).strftime("%d-%m-%Y")


ISSUED = [("Ponniyin Selvan", "Asha", "asha@example.test", _day(-9), "Issued"), ("Clean Code", "Ravi", "ravi@example.test", _day(-2), "Issued"),
          ("Wings of Fire", "Meena", "meena@example.test", _day(5), "Issued"), ("Sapiens", "Kumar", "kumar@example.test", _day(-30), "Returned")]


class FakeLibrary(BaseHTTPRequestHandler):
    down = False
    added = []

    def _send(self, code, body, headers=()):
        self.send_response(code)
        self.send_header("Content-Type", "text/html")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(f"<html><title>City Library</title><body>{body}</body></html>".encode())

    def do_GET(self):
        login = '<form action="/login" method="post"><input type="email" name="email"><input type="password" name="password"><button>Login</button></form>'
        if self.path in ("/", "/login"):
            return self._send(200, login)
        if "sid=ok" not in (self.headers.get("Cookie") or ""):
            return self._send(302, "", [("Location", "/login")])
        if self.path == "/home":
            return self._send(200, '<a href="/books">Books</a><a href="/add_book">Add Book</a><a href="/issued">Issued Books</a><a href="/members">Members</a>')
        if self.path == "/issued":
            if FakeLibrary.down:
                return self._send(500, "error")
            return self._send(200, "<h1>Issued Books</h1><table><tr><th>Book</th><th>Member</th><th>Email</th><th>Due Date</th><th>Status</th></tr>"
                              + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in ISSUED) + "</table>")
        if self.path == "/books":
            return self._send(200, "<h1>Books</h1><table><tr><th>Title</th><th>Author</th></tr><tr><td>Sapiens</td><td>Harari</td></tr><tr><td>Clean Code</td><td>Martin</td></tr></table>")
        if self.path == "/members":
            return self._send(200, "<h1>Members</h1><table><tr><th>Name</th><th>City</th></tr><tr><td>Asha</td><td>Madurai</td></tr><tr><td>Ravi</td><td>Chennai</td></tr></table>")
        if self.path == "/add_book":
            return self._send(200, '<h1>Add Book</h1><form action="/add_book" method="post"><label for="t">Title</label><input id="t" name="title" required><input name="author"><button>Save</button></form>')
        self._send(404, "missing")

    def do_POST(self):
        data = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        if self.path == "/login" and data.get("password") == ["pw"]:
            return self._send(302, "", [("Location", "/home"), ("Set-Cookie", "sid=ok; Path=/")])
        if self.path == "/add_book":
            FakeLibrary.added.append(data)
        self._send(200, "Saved")

    def log_message(self, *args):
        pass


class JobTests(unittest.TestCase):
    def test_separate_jobs(self):
        self.assertEqual(app_agent.jobs(REQUEST), ["Add Book", "List Over Due Books Reminder", "Check Active Issues"])
        self.assertEqual(app_agent.jobs("Every day at 9 am, check open tickets and flag the ones past their SLA in DeskFlow"), ["check open tickets"])
        self.assertEqual(app_agent.jobs("Each run: list new members and count overdue books. Runs: every day at 9 am."), ["list new members", "count overdue books"])

    def test_overdue_and_active_come_from_the_records(self):
        target = {"title": "Issued Books", "tool": "list_issued_books"}
        today = date(2026, 12, 23)
        rows = [{"Book": "A", "Due Date": "20-12-2026", "Returned On": ""}, {"Book": "B", "Due Date": "20-12-2026", "Returned On": "21-12-2026"},
                {"Book": "C", "Due Date": "30-12-2026", "Returned On": "-"}, {"Book": "D", "Due Date": "soon", "Returned On": ""}]
        late, called, note = app_agent.narrow("overdue books", target, rows, today)
        self.assertEqual(([r["Book"] for r in late], called), (["A"], "overdue"))
        self.assertIn("1 had no readable due date", note)
        self.assertEqual([r["Book"] for r in app_agent.narrow("active issues", target, rows, today)[0]], ["A", "C", "D"])
        kept, called, note = app_agent.narrow("overdue books", target, [{"Book": "A"}], today)
        self.assertEqual((len(kept), called), (1, "records"))  # never guesses which are overdue
        self.assertIn("no due date column", note)
        status = [{"Book": "A", "Status": "Not returned"}, {"Book": "B", "Status": "Returned"}]
        self.assertEqual([r["Book"] for r in app_agent.narrow("active issues", target, status, today)[0]], ["A"])

    def test_overdue_records_in_an_application_are_not_money_collection(self):
        from services.core.agent_builder import classify
        for text in ("Application: Library Management Solution. Each run: Add Book, List Overdue Books Reminder, Check Active Issues",
                     "Every day list overdue books in our library app", "Application: City Stores. Each run: List stock levels, Check purchase orders"):
            self.assertEqual(classify(text), "custom", text)
        self.assertEqual(classify("Remind customers about overdue invoices every Monday"), "collections")
        self.assertEqual(classify("Reorder stock before it runs out"), "procurement")

    def test_an_application_with_a_common_name_is_found(self):
        listed = [{"id": "1", "name": "Sample company", "template": "sample_erp", "status": "active"},
                  {"id": "2", "name": "CRM", "template": "rest_custom", "status": "active"}]
        self.assertEqual(app_agent.suggest("Application: Sample company. Each run: list customers", listed)["id"], "1")
        self.assertEqual(app_agent.suggest("Every day list open leads in the CRM", listed)["id"], "2")
        self.assertIsNone(app_agent.suggest("Application: Library. Each run: list books", listed))

    def test_suggests_only_the_application_that_is_named(self):
        def made(i, name, template="webapp_forms"):
            return {"id": i, "name": name, "template": template, "status": "active"}
        self.assertEqual(app_agent.suggest(REQUEST, [made("1", "CRM"), made("2", "Library")])["id"], "2")
        self.assertIsNone(app_agent.suggest(REQUEST, [made("1", "CRM")]))  # another application is not used in its place
        self.assertIsNone(app_agent.suggest(REQUEST, [made("1", "Library mail", "smtp_email")]))
        self.assertEqual(app_agent.suggest("Check overdue items in our application", [made("1", "CRM")])["id"], "1")


class LibraryAgentTests(unittest.TestCase):
    def setUp(self):
        FakeLibrary.down, FakeLibrary.added = False, []
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeLibrary)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, {"AADHI_DB_PATH": folder.name + "/t.db", "AADHI_CONNECTOR_ALLOW_PRIVATE": "1"})
        env.start()
        self.addCleanup(env.stop)
        model = patch("services.core.ai_gateway.generate", side_effect=RuntimeError("offline"))
        model.start()
        self.addCleanup(model.stop)

    def account(self, client, name="owner"):
        creds = {"email": f"{name}@example.test", "password": "long-password-" + name}
        tenant = client.post("/api/register", json={**creds, "tenant_name": name}).json()["tenant_id"]
        return f"/api/tenants/{tenant}", {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}

    def connect(self, client, base, h, name="City Books"):
        made = client.post(base + "/connectors", json={"template": "webapp_forms", "name": name, "base_url": self.url, "auth_type": "basic",
                                                       "secret": "admin@example.test:pw"}, headers=h).json()
        self.assertEqual(client.post(f"{base}/connectors/{made['id']}/test", headers=h).json()["last_test"]["status"], "ok")
        return made["id"]

    def test_choose_the_app_then_every_job_is_explained(self):
        with TestClient(app) as client:
            base, h = self.account(client)
            agent = client.post(base + "/custom-agents", json={"purpose": REQUEST, "name": "Library"}, headers=h).json()
            conn = self.connect(client, base, h)
            path = f"{base}/custom-agents/{agent['id']}"
            saved = client.patch(path, json={"settings": {"app": {"connector_id": conn}}}, headers=h).json()
            self.assertEqual(saved["blueprint"]["settings"]["app"], {"connector_id": conn, "connector": "City Books"})
            run = client.post(path + "/runs", headers=h).json()
            self.assertEqual(run["status"], "completed", run)
            add, overdue, active = run["items"]
            self.assertEqual((add["state"], overdue["state"], active["state"]), ("needs_you", "needs_you", "done"))
            self.assertIn("Add Book", add["draft"])
            self.assertEqual(FakeLibrary.added, [])  # it never makes up a book
            self.assertEqual(overdue["subtitle"], "Read “Issued Books” (4 records): 2 overdue. 2 reminder emails wait for your approval.")
            self.assertIn("Ponniyin Selvan", overdue["draft"])
            self.assertNotIn("Wings of Fire", overdue["draft"])
            self.assertNotIn("Sapiens", overdue["draft"])  # returned
            batch = client.get(base + "/agent-actions", headers=h).json()[0]
            self.assertEqual((batch["kind"], batch["status"], [r["to"] for r in batch["records"]]), ("email", "awaiting_approval", ["asha@example.test", "ravi@example.test"]))
            self.assertIn("Dear Asha", batch["records"][0]["body"])
            self.assertIn("Ponniyin Selvan", batch["records"][0]["body"])
            again = client.post(path + "/runs", headers=h).json()["items"][1]
            self.assertIn("2 reminded in the last 3 days", again["subtitle"])  # nobody is reminded every day
            self.assertEqual(active["subtitle"], "Read “Issued Books” (4 records): 3 still active.")
            self.assertIn("1 of 3 jobs done in City Books, 2 need you", run["summary"])
            listed = client.get(base + "/custom-agents", headers=h).json()[0]
            self.assertEqual((listed["last_run_status"], listed["last_run_summary"][:28]), ("completed", "2 of 3 jobs done in City Boo"))

    def test_an_interrupted_run_is_flagged_and_emailed(self):
        with TestClient(app) as client:
            base, h = self.account(client)
            conn = self.connect(client, base, h)
            made = client.post(base + "/custom-agents", json={"purpose": REQUEST, "settings": {"app": {"connector_id": conn}, "report_to": ["me@example.test"]}}, headers=h)
            self.assertEqual(made.status_code, 201, made.text)
            FakeLibrary.down = True
            sent = []
            with patch.object(email_delivery, "send", side_effect=lambda uid, tenant, to, content, **k: sent.append((to, content)) or {"ok": True, "message": "Sent to " + to}):
                run = client.post(f"{base}/custom-agents/{made.json()['id']}/runs", headers=h).json()
            self.assertEqual(run["status"], "failed")
            self.assertTrue(run["summary"].startswith("Interrupted: "))
            self.assertEqual(sent[0][0], "me@example.test")
            self.assertIn("interrupted", sent[0][1]["subject"])
            self.assertEqual(run["totals"]["emailed"][0]["ok"], True)
            notes = client.get(base + "/notifications", headers=h).json()
            self.assertIn("was interrupted", str(notes))

    def test_an_email_agent_reports_from_the_chosen_app(self):
        with TestClient(app) as client:
            base, h = self.account(client)
            conn = self.connect(client, base, h)
            text = "Every day at 9 am, list overdue books and email the list to desk@example.test"
            with patch.object(email_delivery, "send", side_effect=lambda uid, tenant, to, content, **k: {"ok": True, "message": email_delivery.as_text(content)}):
                agent = client.post(base + "/custom-agents", json={"purpose": text, "settings": {"app": {"connector_id": conn}}}, headers=h).json()
                self.assertEqual(agent["template"], "email_report")
                run = agent_builder.start_run(None, base.split("/")[-1], agent["id"])
            self.assertEqual(run["status"], "completed")
            self.assertIn("Clean Code", run["items"][0]["draft"])
            self.assertNotIn("Wings of Fire", run["items"][0]["draft"])

    def test_only_own_applications_can_be_chosen(self):
        with TestClient(app) as client:
            base, h = self.account(client)
            other, other_h = self.account(client, "other")
            foreign = self.connect(client, other, other_h)
            agent = client.post(base + "/custom-agents", json={"purpose": REQUEST}, headers=h).json()
            path = f"{base}/custom-agents/{agent['id']}"
            self.assertEqual(client.patch(path, json={"settings": {"app": {"connector_id": foreign}}}, headers=h).status_code, 422)
            mail = client.post(base + "/connectors", json={"template": "rest_resend", "name": "Mail", "auth_type": "bearer", "secret": "x"}, headers=h).json()
            self.assertEqual(client.patch(path, json={"settings": {"app": {"connector_id": mail["id"]}}}, headers=h).status_code, 422)
            self.assertEqual(client.patch(path, json={"settings": {"app": {"connector_id": None}}}, headers=h).status_code, 200)
            self.assertEqual(client.patch(path, json={"settings": {"report_to": ["not-an-address"]}}, headers=h).status_code, 422)


if __name__ == "__main__":
    unittest.main()
