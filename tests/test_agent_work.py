"""Agents doing real work in any connected web application: saving is checked, busy applications are waited
for, lists are imported, nothing is made up, and lasting permissions and payments are handled with care."""
import base64
import io
import json
import os
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs

from fastapi.testclient import TestClient

from services.core import agent_actions, agent_builder, app_agent, bulk_import, connectors, followups, storage, use_cases, webapp_connector
from services.core.main import app

BOOKS = [("The Hobbit", "Tolkien"), ("Emma", "Austen"), ("Dune", "Herbert")]


class FakeApp(BaseHTTPRequestHandler):
    """A library web app without an API. `mode` decides how it answers a saved form."""
    books, logins, posts = [], 0, 0
    mode, login_limit, busy_after, retry_after = "list", None, None, "120"

    def _send(self, code, body, headers=()):
        self.send_response(code)
        self.send_header("Content-Type", "text/html")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(f"<html><title>City Library</title><body>{body}</body></html>".encode())

    def _form(self, extra=""):
        return self._send(200, f'<h1>Add Book</h1>{extra}<form action="/add_book" method="post"><label for="t">Book title</label><input id="t" name="title" required>'
                          '<label for="a">Author</label><input id="a" name="author_name" required><label for="c">Copies</label><input id="c" name="copies">'
                          '<label for="g">Category</label><select id="g" name="cat"><option value="">Choose</option><option value="7">Fiction</option><option value="9">Science</option></select>'
                          '<button>Save</button></form>')

    def do_GET(self):
        login = '<form action="/login" method="post"><input type="email" name="email"><input type="password" name="password"><button>Login</button></form>'
        if self.path in ("/", "/login"):
            return self._send(200, login)
        if f"sid=ok{FakeApp.logins}" not in (self.headers.get("Cookie") or ""):
            return self._send(302, "", [("Location", "/login")])
        if self.path == "/home":
            return self._send(200, '<a href="/books">Books</a><a href="/add_book">Add Book</a>')
        if self.path == "/books":
            return self._send(200, "<h1>Books</h1><table><tr><th>Title</th><th>Author</th></tr>" + "".join(f"<tr><td>{t}</td><td>{a}</td></tr>" for t, a in FakeApp.books) + "</table>")
        if self.path == "/add_book":
            return self._form()
        self._send(404, "missing")

    def do_POST(self):
        data = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        if self.path == "/login":
            if FakeApp.login_limit is not None and FakeApp.logins >= FakeApp.login_limit:
                return self._send(429, "Too many attempts", [("Retry-After", "900")])
            if data.get("password") != ["pw"]:
                return self._send(200, '<div class="alert">Wrong password</div><form action="/login" method="post"><input type="email" name="email"><input type="password" name="password"></form>')
            FakeApp.logins += 1
            return self._send(302, "", [("Location", "/home"), ("Set-Cookie", f"sid=ok{FakeApp.logins}; Path=/")])
        FakeApp.posts += 1
        if FakeApp.busy_after is not None and FakeApp.posts > FakeApp.busy_after:
            return self._send(429, "Slow down", [("Retry-After", FakeApp.retry_after)])
        if FakeApp.mode == "ignored":  # what looked like success before: the form again, nothing saved, no message
            return self._form()
        if FakeApp.mode == "invalid":
            return self._form('<span class="text-danger">The title has already been taken.</span>')
        FakeApp.books.append((data["title"][0], data["author_name"][0]))
        if FakeApp.mode == "quiet":  # saved, but the answer is the empty form
            return self._form()
        self._send(302, "", [("Location", "/books")])

    def log_message(self, *args):
        pass


def workbook(rows, dates=()):
    """A small real .xlsx: shared strings, a gap in a row and dates stored as numbers."""
    strings, body = [], ""
    for r, row in enumerate(rows, 1):
        body += f'<row r="{r}">'
        for c, value in enumerate(row):
            if value is None:
                continue
            ref = f"{chr(65 + c)}{r}"
            if isinstance(value, (int, float)):
                body += f'<c r="{ref}"{" s=" + chr(34) + "1" + chr(34) if (r, c) in dates else ""}><v>{value}</v></c>'
            else:
                strings.append(value)
                body += f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>'
        body += "</row>"
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}>" + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        z.writestr("xl/styles.xml", f'<styleSheet {ns}><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{body}</sheetData></worksheet>")
    return out.getvalue()


class ListTests(unittest.TestCase):
    FIELDS = {"title": {"type": "string", "title": "Book title"}, "author_name": {"type": "string", "title": "Author"},
              "copies": {"type": "integer"}, "cat": {"type": "string", "title": "Category", "enum": ["", "7", "9"], "x-labels": ["Choose", "Fiction", "Science"]}}

    def test_excel_with_a_heading_gaps_and_dates(self):
        found = bulk_import.table("books.xlsx", workbook([["Our new books"], ["Title", "Author", "Copies", "Bought on"], ["Emma", None, 2, 45000], ["Dune", "Herbert", 3.5, None]], {(3, 3)}))
        self.assertEqual(found["columns"], ["Title", "Author", "Copies", "Bought on"])
        self.assertEqual(found["rows"][0], (3, {"Title": "Emma", "Copies": "2", "Bought on": "2023-03-15"}))
        self.assertEqual(found["rows"][1][1]["Copies"], "3.5")

    def test_columns_are_matched_and_problems_named(self):
        found = bulk_import.table("b.csv", "Book Name;Writer;Qty;Genre\nEmma;Austen;2;fiction\nDune;;1;Fiction\nEmil;Kästner;many;Poetry\n".encode("cp1252"))
        mapping = bulk_import.match(found["columns"], self.FIELDS)
        self.assertEqual(mapping, {"title": "Book Name", "author_name": "Writer", "copies": "Qty", "cat": "Genre"})
        records, problems = bulk_import.rows_for(found, mapping, self.FIELDS, ["title", "author_name"])
        self.assertEqual(records, [{"title": "Emma", "author_name": "Austen", "copies": 2, "cat": "7"}, {"title": "Emil", "author_name": "Kästner"}])
        self.assertEqual([p["row"] for p in problems], [3, 4])
        self.assertIn("missing Author", problems[0]["problem"])
        self.assertIn("Poetry", problems[1]["problem"])

    def test_google_links(self):
        key = "1AbCdEfGhIjKlMnOpQrStUvWxYz12345"
        asked = []
        with patch.object(bulk_import.ai_sources, "_get", side_effect=lambda url, **k: asked.append(url) or (url, "text/csv", b"Title,Author\nEmma,Austen\n")):
            self.assertEqual(len(bulk_import.read(url=f"https://docs.google.com/spreadsheets/d/{key}/edit#gid=42")["rows"]), 1)
            bulk_import.read(url=f"https://drive.google.com/file/d/{key}/view?usp=sharing")
        self.assertEqual(asked, [f"https://docs.google.com/spreadsheets/d/{key}/export?format=csv&gid=42", f"https://drive.google.com/uc?export=download&id={key}"])
        with patch.object(bulk_import.ai_sources, "_get", return_value=("u", "text/html; charset=utf-8", b"<!doctype html>Sign in")), self.assertRaisesRegex(ValueError, "Anyone with the link"):
            bulk_import.read(url=f"https://docs.google.com/spreadsheets/d/{key}/edit")
        for bad in ("http://docs.google.com/spreadsheets/d/" + key, "https://drive.google.com/drive/folders/" + key, "file:///etc/passwd", "https://127.0.0.1/list.csv"):
            with self.assertRaises(ValueError, msg=bad):
                bulk_import.read(url=bad)

    def test_only_details_from_the_request_are_kept(self):
        said = "Add book Dune by Frank Herbert, 3 copies, science"
        raw = [{"title": "Dune", "author_name": "Frank Herbert", "copies": 3, "cat": "9"}, {"title": "Foundation", "author_name": "Isaac Asimov", "cat": "7"}]
        self.assertEqual(agent_actions._only_stated(raw, self.FIELDS, said), [raw[0], {}])

    def test_every_use_case_builds_a_working_agent(self):
        for case in use_cases.USE_CASES:
            text = case["text"].replace("{app}", "our application")
            blueprint = agent_builder.design(text)
            self.assertFalse(blueprint.get("needs_details"), case["id"])
            self.assertEqual(blueprint["template"] == "custom", case["app"], case["id"])
            if case["app"]:
                self.assertGreaterEqual(len(app_agent.jobs(text)), 2, case["id"])
                self.assertEqual(case["adds"], any(app_agent.WRITE.match(j) for j in app_agent.jobs(text)), case["id"])
            self.assertTrue(set(case["businesses"]) <= {i for i, _ in use_cases.BUSINESSES})

    def test_a_reminder_belongs_to_the_list_before_it(self):
        self.assertEqual(app_agent.jobs("Each run: List overdue books and remind the members, Check active issues."),
                         ["List overdue books and remind the members", "Check active issues"])


class WorkTests(unittest.TestCase):
    def setUp(self):
        FakeApp.books, FakeApp.logins, FakeApp.posts = [], 0, 0
        FakeApp.mode, FakeApp.login_limit, FakeApp.busy_after = "list", None, None
        webapp_connector._POOL.clear()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeApp)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, {"AADHI_DB_PATH": folder.name + "/t.db", "AADHI_CONNECTOR_ALLOW_PRIVATE": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        creds = {"email": "owner@example.test", "password": "long-password-owner"}
        self.tenant = self.client.post("/api/register", json={**creds, "tenant_name": "City"}).json()["tenant_id"]
        self.h = {"Authorization": "Bearer " + self.client.post("/api/login", json=creds).json()["access_token"]}
        self.base = f"/api/tenants/{self.tenant}"
        self.conn = self.call("POST", "/connectors", {"template": "webapp_forms", "name": "City Library", "base_url": f"http://127.0.0.1:{self.server.server_port}",
                                                      "auth_type": "basic", "secret": "a@b.test:pw"})["id"]
        self.assertEqual(self.call("POST", f"/connectors/{self.conn}/test")["last_test"]["status"], "ok")
        self.call("PUT", f"/connectors/{self.conn}/tools/submit_add_book", {"enabled": True})
        self.where = {"connector_id": self.conn, "tool": "submit_add_book"}
        FakeApp.logins_before = FakeApp.logins

    def call(self, method, path, body=None, status=None):
        answer = self.client.request(method, self.base + path, json=body, headers=self.h)
        self.assertTrue(answer.status_code == status if status else answer.status_code < 300, answer.text)
        return answer.json()

    def batch(self, count, **more):
        return self.call("POST", "/agent-actions", {**self.where, "instruction": "Add books from my list",
                                                    "records": [{"title": f"Book {i}", "author_name": f"Writer {i}"} for i in range(count)], **more})

    def approve(self, item, **more):
        return self.call("POST", f"/approvals/action/{item['id']}", {"approve": True, **more})

    def work(self, item, turns=20):
        for _ in range(turns):
            if not agent_actions.run_due():
                break
        return self.call("GET", f"/agent-actions/{item['id']}")

    def test_sixty_records_use_one_sign_in(self):
        item = self.batch(60)
        self.approve(item)
        done = self.work(item)
        self.assertEqual((done["status"], done["posted"], len(FakeApp.books)), ("succeeded", 60, 60), done["error"])
        self.assertLessEqual(FakeApp.logins - FakeApp.logins_before, 1)
        listed = next(a for a in self.call("GET", "/agent-actions") if a["id"] == item["id"])
        self.assertEqual((len(listed["records"]), listed["total"], listed["posted"]), (50, 60, 60))

    def test_signed_out_in_between_signs_in_again(self):
        self.call("POST", f"/connectors/{self.conn}/tools/list_books/call", {"arguments": {}})
        FakeApp.logins += 1  # every earlier session is over
        item = self.batch(2)
        self.approve(item)
        self.assertEqual(self.work(item)["posted"], 2)

    def test_a_form_that_saves_nothing_is_never_a_success(self):
        for mode, expected in (("ignored", "shows no records either"), ("invalid", "already been taken")):
            FakeApp.mode = mode
            item = self.batch(8)
            self.approve(item)
            done = self.work(item)
            self.assertEqual((done["status"], done["posted"]), ("failed", 0), done)
            self.assertIn(expected, done["results"][0]["message"])
            self.assertEqual(len(done["results"]), 5)  # the other three are not sent for nothing
            self.assertEqual(self.call("GET", "/notifications")["items"][0]["kind"], "failure")

    def test_saved_without_a_message_is_found_in_the_list(self):
        FakeApp.mode = "quiet"
        item = self.batch(3)
        self.approve(item)
        done = self.work(item)
        self.assertEqual((done["status"], done["posted"]), ("succeeded", 3), done)
        self.assertIn("Found in “Books”", done["results"][0]["message"])

    def test_a_busy_application_is_waited_for_and_the_rest_continues(self):
        FakeApp.busy_after = 3
        item = self.batch(6)
        self.approve(item)
        waiting = self.work(item)
        self.assertEqual((waiting["status"], waiting["posted"]), ("running", 3), waiting)
        self.assertGreater(waiting["waiting_until"], time.time() * 1000 + 60_000)
        self.assertIn("slow down", waiting["note"])
        FakeApp.busy_after = None
        webapp_connector._POOL.clear()
        with storage.connection() as db:
            db.execute("UPDATE agent_actions SET available_at=1")
        done = self.work(item)
        self.assertEqual((done["status"], [b[0] for b in FakeApp.books]), ("succeeded", [f"Book {i}" for i in range(6)]))

    def test_sign_in_limit_and_wrong_password_do_not_hammer(self):
        webapp_connector._POOL.clear()
        FakeApp.login_limit = FakeApp.logins
        item = self.batch(3)
        self.approve(item)
        self.assertEqual(self.work(item)["status"], "running")
        busy = self.client.post(f"{self.base}/connectors/{self.conn}/tools/list_books/call", json={"arguments": {}}, headers=self.h)
        self.assertIn("limiting how often", busy.json()["detail"])
        FakeApp.login_limit = None
        self.call("PATCH", f"/connectors/{self.conn}", {"secret": "a@b.test:wrong"})
        with storage.connection() as db:
            db.execute("UPDATE agent_actions SET available_at=1")
        done = self.work(item)
        self.assertEqual((done["status"], done["attempted"], done["can_retry"]), ("failed", 0, True))
        self.assertIn("Update the sign-in", done["error"])
        self.call("PATCH", f"/connectors/{self.conn}", {"secret": "a@b.test:pw"})
        self.call("POST", f"/agent-actions/{item['id']}/retry")
        self.assertEqual(self.work(item)["posted"], 3)

    def test_a_restart_half_way_never_adds_a_record_twice(self):
        item = self.batch(3)
        self.approve(item)
        with storage.connection() as db:
            db.execute("UPDATE agent_actions SET status='running',started_at=1,heartbeat_at=1,current_index=1,results=? WHERE id=?",
                       (json.dumps([{"index": 0, "ok": True, "message": "Saved"}]), item["id"]))
        done = self.work(item)
        self.assertEqual([b[0] for b in FakeApp.books], ["Book 2"])
        self.assertEqual((done["status"], done["posted"], done["unsure"]), ("partial", 2, 1))
        self.assertFalse(done["can_retry"])
        self.call("POST", f"/agent-actions/{item['id']}/retry", status=422)
        self.call("POST", f"/agent-actions/{item['id']}/retry?unsure=true")
        self.assertEqual(self.work(item)["status"], "succeeded")

    def test_nothing_is_made_up_and_the_answer_says_what_is_needed(self):
        with patch.object(agent_actions, "_generate", return_value=[{"title": "Pride and Prejudice", "author_name": "Jane Austen"}] * 20):
            refused = self.call("POST", "/agent-actions", {**self.where, "instruction": "add 20 books to the system"}, status=422)
            self.assertIn("Book title, Author", refused["detail"])
            examples = self.call("POST", "/agent-actions", {**self.where, "instruction": "add 20 sample books to the system"})
        self.assertEqual((examples["total"], examples["invented"], examples["can_always_allow"]), (20, True, False))
        with patch.object(agent_actions, "_generate", return_value=[{"title": "Dune", "author_name": "Herbert"}]):
            started = self.call("POST", "/agent-actions", {**self.where, "instruction": "Add book Dune by Herbert", "background": True})
            self.assertEqual(started["status"], "preparing")
            for _ in range(100):
                item = self.call("GET", f"/agent-actions/{started['id']}")
                if item["status"] != "preparing":
                    break
                time.sleep(0.05)
        self.assertEqual((item["status"], item["records"]), ("awaiting_approval", [{"title": "Dune", "author_name": "Herbert"}]))
        self.assertTrue(any(i["id"] == started["id"] for i in self.call("GET", "/activity")["items"]))

    def test_missing_details_are_asked_where_the_person_checks_them(self):
        with patch.object(agent_actions, "_generate", return_value=[{"title": "Malgudi Days"}]):
            item = self.call("POST", "/agent-actions", {**self.where, "instruction": "Add the book Malgudi Days"}, status=201)
        self.assertEqual((item["status"], item["records"]), ("awaiting_approval", [{"title": "Malgudi Days"}]))
        refused = self.call("POST", f"/approvals/action/{item['id']}", {"approve": True}, status=422)
        self.assertIn("Author", refused["detail"])
        self.call("PUT", f"/agent-actions/{item['id']}/records", {"records": [{"title": "Malgudi Days", "author_name": "R K Narayan"}]})
        self.approve(item)
        self.assertEqual(self.work(item)["status"], "succeeded")
        self.assertIn(("Malgudi Days", "R K Narayan"), [tuple(b) for b in FakeApp.books])

    def test_import_a_file_then_always_allow_then_ask_again(self):
        sheet = base64.b64encode(workbook([["Book name", "Writer", "Copies"], *[[t, a, 1] for t, a in BOOKS], ["No writer", None, 1]])).decode()
        found = self.call("POST", "/agent-action-imports", {**self.where, "name": "books.xlsx", "data_base64": sheet})
        self.assertEqual((found["total"], len(found["records"]), found["problems"][0]["row"]), (4, 3, 5))
        item = self.call("POST", "/agent-actions", {**self.where, "instruction": "Add 3 rows from books.xlsx", "records": found["records"]})
        self.assertEqual(item["status"], "awaiting_approval")
        self.approve(item, always=True)
        self.assertEqual(self.work(item)["posted"], 3)
        second = self.batch(1)
        self.assertEqual((second["status"], second["always_allowed"]), ("queued", True))
        self.assertEqual(self.batch(201)["status"], "awaiting_approval")
        allowed = self.call("GET", "/standing-approvals")
        self.assertEqual([a["tool_title"] for a in allowed], ["Add Book"])
        self.assertEqual(self.call("DELETE", f"/standing-approvals/{allowed[0]['id']}"), [])
        self.assertEqual(self.batch(1)["status"], "awaiting_approval")

    def test_money_and_deletions_always_ask(self):
        for title in ("Create payout", "Add payment", "Refund order", "Delete customer", "Run payroll"):
            self.assertTrue(agent_actions.sensitive("submit_x", title), title)
        for title in ("Add book", "Create customer", "New sales order"):
            self.assertFalse(agent_actions.sensitive("submit_x", title), title)

    def test_an_agent_adds_only_the_new_rows_of_a_shared_list(self):
        FakeApp.books = [("Emma", "Austen")]
        rows = "Title,Author\n" + "".join(f"{t},{a}\n" for t, a in BOOKS)
        lists = {"text": rows}
        with patch.object(bulk_import, "fetch_link", side_effect=lambda url: ("list.csv", lists["text"].encode())):
            agent = self.call("POST", "/custom-agents", {"purpose": "Application: City Library. Each run: Add book, List books. Runs: every day at 9 am.",
                                                         "settings": {"app": {"connector_id": self.conn}, "list": {**self.where, "url": "https://docs.google.com/spreadsheets/d/x"}}})
            run = self.call("POST", f"/custom-agents/{agent['id']}/runs")
            self.assertIn("2 new, 1 already in City Library", run["items"][0]["subtitle"])
            item = self.call("GET", "/agent-actions")[0]
            self.assertEqual([r["title"] for r in item["records"]], ["The Hobbit", "Dune"])
            self.approve(item, always=True)
            self.work(item)
            lists["text"] += "Persuasion,Austen\n"
            run = self.call("POST", f"/custom-agents/{agent['id']}/runs")
            self.assertEqual(run["items"][0]["state"], "done")
            while agent_actions.run_due():
                pass
            self.assertEqual([b[0] for b in FakeApp.books], ["Emma", "The Hobbit", "Dune", "Persuasion"])
            self.assertIn("nothing new", self.call("POST", f"/custom-agents/{agent['id']}/runs")["items"][0]["subtitle"])
            lists["text"] = "Name of shelf\nA\n"
            bad = self.call("PATCH", f"/custom-agents/{agent['id']}", {"settings": {"list": {**self.where, "url": "https://docs.google.com/spreadsheets/d/x"}}}, status=422)
            self.assertIn("no column for", bad["detail"])


class PaymentTests(unittest.TestCase):
    def test_a_paid_bill_is_not_offered_again_and_payouts_are_followed(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"AADHI_DB_PATH": d + "/t.db"}), TestClient(app) as client:
            creds = {"email": "owner@example.test", "password": "long-password-owner"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            h = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            uid = client.get("/api/me", headers=h).json()
            uid = uid.get("id") or uid.get("user_id")
            now = int(time.time())
            with storage.connection() as db:
                db.execute("INSERT INTO custom_agents(id,tenant_id,name,template,purpose,blueprint,status,created_by,created_at,updated_at) VALUES ('a',?,'Bills','bill_pay','x','{}','active',?,?,?)", (tenant, uid, now, now))
                proposals = json.dumps({"items": [{"id": "LIVE-1-INV7", "title": "City Power", "outcome": {"status": "Payout processing"}}]})
                db.execute("INSERT INTO custom_agent_runs(id,tenant_id,agent_id,status,trigger,summary,proposals,created_at) VALUES ('r',?,'a','completed','manual','s',?,?)", (tenant, proposals, now))
                db.execute("""INSERT INTO custom_agent_actions(id,tenant_id,agent_id,run_id,item_id,action,target,amount,status,confirmation,approved_by,created_at)
                              VALUES ('x',?,'a','r','LIVE-1-INV7','Pay','City Power',500,'completed','pout_ABCDEF1',?,?)""", (tenant, uid, now))
                followups.follow_payout(db, tenant=tenant, agent_id="a", run_id="r", item={"id": "LIVE-1-INV7", "title": "City Power"}, connector_id="c", uid=uid, payout_id="pout_ABCDEF1", state="processing")

            def bill(id, amount=500.0):
                return {"id": id, "payee": "City Power", "amount": amount}
            moved, other, unnumbered = agent_builder._not_paid_twice(tenant, [bill("LIVE-4-INV7"), bill("LIVE-1-INV8"), bill("LIVE-2-Row2")])
            self.assertIn("pout_ABCDEF1", moved["match_issues"][0])
            self.assertNotIn("match_issues", other)
            self.assertIn("match_issues", unnumbered)
            answers = iter(["processing", "reversed"])
            with patch.object(connectors, "call_tool", side_effect=lambda *a, **k: {"is_error": False, "structured": {"status": next(answers)}}):
                followups.tick(now + 400)
                followups.tick(now + 4000)
                followups.tick(now + 90000)  # finished: not asked again
            run = client.get(f"/api/tenants/{tenant}/custom-agents/runs/r", headers=h).json()
            self.assertEqual(run["items"][0]["outcome"]["status"], "Payout reversed")
            self.assertIn("did not go through", client.get(f"/api/tenants/{tenant}/notifications", headers=h).json()["items"][0]["title"])
            self.assertNotIn("match_issues", agent_builder._not_paid_twice(tenant, [bill("LIVE-4-INV7")])[0])  # may be paid now


if __name__ == "__main__":
    unittest.main()
