import importlib.util
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import connectors, helpers, orchestration, storage
from services.core.main import app

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("helper_broker", ROOT / "services/helpers/broker.py")
broker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(broker)
TOKEN = "a-token-for-the-helper-server-0123456789"
KEY = "ahk_a-key-for-the-model-0123456789"
CUSTOMER = "0123456789abcdef01234567"


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class FakeServer(BaseHTTPRequestHandler):
    """The helper server and n8n as Aadhi sees them."""
    answers, seen = {}, []

    def _do(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        self.seen.append((self.command, self.path, body, self.headers.get("Authorization")))
        answer = next((v for k, v in self.answers.items() if self.path.endswith(k)), (200, {"state": "starting"}))
        if isinstance(answer, list):
            answer = answer.pop(0)
        if answer is None:
            self.connection.close()
            return
        data = json.dumps(answer[1]).encode()
        self.send_response(answer[0])
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    do_GET = do_PUT = do_POST = do_DELETE = _do

    def log_message(self, *args):
        pass


class ReadyHelperTests(unittest.TestCase):
    def setUp(self):
        FakeServer.answers, FakeServer.seen = {}, []
        self.server = serve(FakeServer)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.env = patch.dict(os.environ, {"AADHI_DB_PATH": self.directory.name + "/test.db", "AADHI_HELPERS_URL": url, "AADHI_HELPERS_TOKEN": TOKEN,
                                           "AADHI_N8N_URL": url, "AADHI_N8N_TOKEN": "n8n-token"})
        self.env.start()
        self.addCleanup(self.env.stop)
        context = TestClient(app)
        self.client = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        self.tenant, self.owner = self.account("alice")

    def account(self, name):
        creds = {"email": name + "@example.test", "password": "long-password-" + name}
        tenant = self.client.post("/api/register", json={**creds, "tenant_name": name}).json()["tenant_id"]
        return tenant, {"Authorization": "Bearer " + self.client.post("/api/login", json=creds).json()["access_token"]}

    def call(self, method, path, body=None, status=(200, 201, 204), who=None, tenant=None):
        answer = self.client.request(method, f"/api/tenants/{tenant or self.tenant}{path}", json=body, headers=who or self.owner)
        self.assertIn(answer.status_code, status if isinstance(status, tuple) else (status,), answer.text)
        return answer.json() if answer.content else None

    def turn_on(self, template, **k):
        made = self.call("POST", "/connectors", {"template": template}, **k)
        tested = self.call("POST", f"/connectors/{made['id']}/test", **k)
        self.assertEqual(tested["last_test"]["status"], "ok")
        return made["id"]

    def give(self, cid, tool, arguments, **k):
        return self.call("POST", f"/connectors/{cid}/tools/{tool}/call", {"arguments": arguments}, **k)

    def model(self, key):
        return self.client.get("/api/openai/v1/models", headers={"Authorization": "Bearer " + key}).status_code

    def test_offered_only_where_the_server_has_them(self):
        ready = lambda: {t["id"] for t in self.client.get("/api/connectors/directory").json() if t["ready"]}  # noqa: E731
        self.assertEqual(ready(), {"ready_hermes", "ready_openclaw", "ready_n8n"})
        with patch.dict(os.environ, {"AADHI_HELPERS_URL": ""}):
            self.assertEqual(ready(), {"ready_n8n"})
            self.call("POST", "/connectors", {"template": "ready_hermes"}, status=422)
        self.assertIn("rest_hermes", {t["id"] for t in self.client.get("/api/connectors/directory").json()})  # connecting your own stays

    def test_turn_on_use_and_remove(self):
        FakeServer.answers = {"/chat": (200, {"choices": [{"message": {"content": " Three suppliers. "}}]})}
        cid = self.turn_on("ready_hermes")
        self.call("POST", "/connectors", {"template": "ready_hermes"}, status=422)  # one for each organization
        self.assertEqual(self.give(cid, "give_task", {"task": "Find suppliers"})["structured"], {"answer": "Three suppliers."})
        put, chat = FakeServer.seen
        self.assertEqual((put[0], put[3], chat[1], chat[2]["messages"][0]["content"]), ("PUT", "Bearer " + TOKEN, put[1] + "/chat", "Find suppliers"))
        self.assertNotIn(self.tenant, put[1])
        other, stranger = self.account("mallory")
        self.turn_on("ready_hermes", who=stranger, tenant=other)
        self.assertNotEqual(FakeServer.seen[-1][1], put[1])
        self.give(cid, "give_task", {"task": "x"}, who=stranger, status=403)
        FakeServer.answers = {"/hermes": (500, {})}
        self.call("DELETE", f"/connectors/{cid}", status=502)  # what it kept is still there, so it is not reported as removed
        FakeServer.answers = {}
        self.call("DELETE", f"/connectors/{cid}")
        self.assertEqual(FakeServer.seen[-1][:2], ("DELETE", put[1]))

    def test_the_model_key_opens_the_model_and_nothing_else(self):
        cid = self.turn_on("ready_openclaw")
        key = FakeServer.seen[0][2]["model_key"]
        self.assertEqual((self.model(key), self.model(key[:-1] + ("0" if key[-1] != "0" else "1")), self.model("ahk_x.y"), self.model("ahk_" + cid)), (200, 401, 401, 401))
        self.assertEqual(self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={"Authorization": "Bearer " + key}).status_code, 401)
        self.assertEqual(self.client.get(f"/api/tenants/{self.tenant}/connectors", headers={"Authorization": "Bearer " + key}).status_code, 401)
        self.call("PATCH", f"/connectors/{cid}", {"status": "disabled"})
        self.assertEqual(self.model(key), 401)
        self.call("PATCH", f"/connectors/{cid}", {"status": "active"})
        self.assertEqual(self.model(key), 200)
        self.call("DELETE", f"/connectors/{cid}")
        self.assertEqual(self.model(key), 401)

    def test_problems_are_told_apart(self):
        cid = self.turn_on("ready_hermes")
        with storage.connection() as db:
            uid = db.execute("SELECT created_by FROM connectors WHERE id=?", (cid,)).fetchone()["created_by"]
        use = lambda: connectors.call_tool(uid, self.tenant, cid, "give_task", {"task": "Find suppliers"})  # noqa: E731
        for answer, error in (((503, {"code": "busy", "error": "All at work"}), connectors.Busy), ((502, {"code": "uncertain", "error": "Stopped"}), connectors.Uncertain),
                              (None, connectors.Uncertain), ((500, "?"), connectors.ConnectorError), ((200, {"choices": []}), connectors.ConnectorError)):
            FakeServer.answers = {"/chat": answer}
            with self.subTest(answer=answer), self.assertRaises(error) as caught:
                use()
            self.assertIs(type(caught.exception), error)
        with patch.dict(os.environ, {"AADHI_HELPERS_URL": "http://127.0.0.1:9"}), self.assertRaises(connectors.Busy):  # nothing was sent, so it can wait and try again
            use()
        # A rebuilt helper server does not know the customer yet.
        FakeServer.answers = {"/chat": [(404, {"code": "not_set_up"}), (200, {"choices": [{"message": {"content": "Done"}}]})]}
        self.assertEqual(use()["structured"], {"answer": "Done"})
        self.assertEqual([s[0] for s in FakeServer.seen[-3:]], ["POST", "PUT", "POST"])

    def test_workflows_only_read_and_need_no_approval(self):
        FakeServer.answers = {"/exchange_rates": (200, {"base": "USD", "rates": {"INR": 92.9}}), "/read_feed": (200, {"error": "Not a feed"})}
        cid = self.turn_on("ready_n8n")
        self.assertEqual(self.give(cid, "exchange_rates", {"base": "USD", "to": "INR,EUR"})["structured"]["rates"], {"INR": 92.9})
        self.assertEqual(FakeServer.seen[-1][1:], ("/webhook/aadhi/exchange_rates", {"base": "USD", "to": "INR,EUR"}, "Bearer n8n-token"))
        self.assertIn("Not a feed", self.give(cid, "read_feed", {"url": "https://news.example/rss"}, status=502)["detail"])
        self.give(cid, "read_feed", {"url": "file:///etc/passwd"}, status=422)
        self.give(cid, "exchange_rates", {"base": "usd; drop"}, status=422)

        def brain(messages, *a, **k):
            if "now checking" in messages[0]["content"]:
                return {"decision": "finish", "message": "Done."}
            team = json.loads(messages[-1]["content"])["team"]
            return {"title": "Rate", "steps": [{"title": "Rate", "use": next(m["id"] for m in team if "exchange" in m["name"]), "instruction": "Dollar in rupees", "arguments": {"base": "USD"}}]}
        with patch.object(orchestration, "_model", side_effect=brain):
            goal = self.call("POST", "/goals", {"goal": "What is the dollar rate today?"})
            for _ in range(6):
                orchestration.tick(wait=True)
            goal = self.call("GET", f"/goals/{goal['id']}")
        self.assertEqual((goal["status"], goal["steps"][0]["status"]), ("done", "done"))

    def test_a_goal_turns_on_the_helper_it_needs(self):
        FakeServer.answers = {"/check_website": (200, {"status": 200}), "/chat": (200, {"choices": [{"message": {"content": "Three suppliers."}}]})}
        refs = lambda: {o["ref"] for o in self.call("GET", "/orchestration/team")}  # noqa: E731
        made = lambda: [c["template"] for c in self.call("GET", "/connectors")]  # noqa: E731
        self.assertLessEqual({"tool:ready_n8n:check_website", "tool:ready_hermes:give_task", "tool:ready_openclaw:give_task"}, refs())
        self.assertEqual(made(), [])  # offering them sets nothing up

        def run(use, always=False, instruction="Check https://example.com"):
            goal = self.call("POST", "/goals", {"goal": "Check this for me", "steps": [{"title": "Check", "uses": use, "instruction": instruction}]})
            for _ in range(3):
                orchestration.tick(wait=True)
            goal = self.call("GET", f"/goals/{goal['id']}")
            step = goal["steps"][0]
            if step["need"]:
                self.assertEqual(step["need"]["kind"], "approval")
                self.assertNotIn("ready_hermes", made())  # nothing is set up before the yes
                self.call("POST", f"/goals/{goal['id']}/steps/{step['id']}", {"action": "approve", "always": always})
                for _ in range(3):
                    orchestration.tick(wait=True)
                step = self.call("GET", f"/goals/{goal['id']}")["steps"][0]
            return step
        with patch.object(orchestration, "_model", side_effect=lambda messages, *a, **k: {"arguments": {"url": "https://example.com"}, "decision": "finish", "message": "Done."}):
            self.assertEqual(run("tool:ready_n8n:check_website")["status"], "done")
            self.assertEqual(made(), ["ready_n8n"])
            step = run("tool:ready_hermes:give_task", always=True, instruction="Contact the suppliers and send them our list")
            self.assertEqual((step["status"], step["result"]), ("done", "Three suppliers."))
            self.assertEqual(sorted(made()), ["ready_hermes", "ready_n8n"])
            again = self.call("POST", "/goals", {"goal": "Check this for me", "steps": [{"title": "Check", "uses": "tool:ready_hermes:give_task", "instruction": "Call the suppliers"}]})
            for _ in range(3):
                orchestration.tick(wait=True)
            self.assertEqual(self.call("GET", f"/goals/{again['id']}")["steps"][0]["status"], "done")  # allowed from now on
        # Removed by hand: it stays away until somebody turns it on again, with the same reference.
        cid = next(c["id"] for c in self.call("GET", "/connectors") if c["template"] == "ready_n8n")
        self.call("DELETE", f"/connectors/{cid}")
        self.assertNotIn("tool:ready_n8n:check_website", refs())
        self.turn_on("ready_n8n")
        self.assertIn("tool:ready_n8n:check_website", refs())

    def test_research_after_a_look_at_a_website_needs_no_approval(self):
        FakeServer.answers = {"/check_website": (200, {"status": 200, "title": "Shop"}), "/chat": (200, {"choices": [{"message": {"content": "The title is good."}}]})}
        goal = {"goal": "Check my website https://example.com", "steps": [
            {"title": "Open it", "uses": "tool:ready_n8n:check_website", "instruction": "Check https://example.com"},
            {"title": "Audit", "uses": "tool:ready_hermes:give_task", "instruction": "Look at https://example.com and say what to improve"}]}
        with patch.object(orchestration, "_model", side_effect=lambda messages, *a, **k: {"arguments": {"url": "https://example.com"}, "decision": "finish", "message": "Done."}):
            made = self.call("POST", "/goals", goal)
            for _ in range(6):
                orchestration.tick(wait=True)
            goal = self.call("GET", f"/goals/{made['id']}")
        self.assertEqual([s["status"] for s in goal["steps"]], ["done", "done"], goal)
        task = next(body for _, path, body, _ in reversed(FakeServer.seen) if path.endswith("/chat"))
        self.assertIn("full web address", json.dumps(task))
        self.assertIn("Only look things up", json.dumps(task))

    def test_a_goal_waits_for_the_next_day_when_the_ai_limit_is_reached(self):
        goal = {"goal": "Find suppliers", "steps": [{"title": "Find", "uses": "tool:ready_hermes:give_task", "instruction": "Find 3 suppliers of cake boxes in Pune"}]}
        with patch("services.core.ai_budget.used_up", return_value=True), patch("services.core.connectors.call_tool") as sent:
            made = self.call("POST", "/goals", goal)
            orchestration.tick(wait=True)
            step = self.call("GET", f"/goals/{made['id']}")["steps"][0]
        sent.assert_not_called()
        self.assertEqual(step["status"], "waiting")
        self.assertIn("limit is used up", json.dumps(step))
        with storage.connection() as db:
            again = db.execute("SELECT available_at FROM mission_steps WHERE id=?", (step["id"],)).fetchone()["available_at"]
        self.assertLess(abs(again / 1000 - (time.time() // 86400 + 1) * 86400), 120)

    def test_the_workflow_files_match_what_is_offered(self):
        files = {json.loads(f.read_text())["nodes"][0]["parameters"]["path"] for f in (ROOT / "deploy/n8n/workflows").glob("*.json")}
        self.assertEqual(files, {"aadhi/" + o["name"] for o in connectors.catalogue.BY_ID["ready_n8n"]["operations"]})
        for file in (ROOT / "deploy/n8n/workflows").glob("*.json"):
            self.assertEqual(json.loads(file.read_text())["nodes"][0]["parameters"]["authentication"], "headerAuth")


class FakeDocker:
    """Remembers containers; a started one answers like a helper."""

    def __init__(self):
        self.made, self.running, self.created, self.servers = {}, [], [], {}

    def __call__(self, *args, timeout=60, check=True):
        what, name = args[0], args[-1]
        if what == "ps":
            return "\n".join(self.running)
        if what == "create":
            name = args[args.index("--name") + 1]
            self.made[name] = args[2].split("=", 1)[1]
            self.created.append(args)
        elif what == "start":
            self.running.append(name)
        elif what == "stop":
            self.running.remove(name)
        elif what == "rm":
            self.made.pop(name, None)
            self.running = [n for n in self.running if n != name]
        elif what == "port":
            return f"127.0.0.1:{self.port}"
        elif what == "inspect":
            return self.made.get(args[1], "")
        return ""


class Container(BaseHTTPRequestHandler):
    seen, hold = [], None

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Container.seen.append((self.headers["Authorization"], self.headers["X-Hermes-Session-Id"], body))
        if Container.hold:
            Container.hold.wait(5)
        data = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class BrokerTests(unittest.TestCase):
    def setUp(self):
        Container.seen, Container.hold = [], None
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.docker = FakeDocker()
        container = serve(Container)
        self.docker.port = container.server_address[1]
        p = patch.object(broker, "docker", self.docker)
        p.start()
        self.addCleanup(p.stop)
        self.broker = broker.Broker(self.directory.name + "/helpers", "https://aadhi.example/api/openai/v1", max_running=2, min_free=0)
        warm = patch.object(self.broker, "_warm")
        warm.start()
        self.addCleanup(warm.stop)
        self.server = serve(broker.handler(self.broker, TOKEN))
        for server in (container, self.server):
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)

    def ask(self, method, path, body=None, token=TOKEN):
        request = urllib.request.Request(f"http://127.0.0.1:{self.server.server_address[1]}{path}", None if body is None else json.dumps(body).encode(), {"Authorization": "Bearer " + token}, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def set_up(self, customer=CUSTOMER, helper="hermes"):
        self.assertEqual(self.ask("PUT", f"/customers/{customer}/{helper}", {"model_key": KEY})[0], 200)
        return f"/customers/{customer}/{helper}"

    def test_only_fixed_actions_for_checked_names(self):
        self.assertEqual(self.ask("GET", "/health", token="wrong")[0], 401)
        for path in ("/customers/../../etc/hermes", f"/customers/{CUSTOMER}/n8n", f"/customers/{CUSTOMER}/hermes/exec", f"/customers/{CUSTOMER}%20--privileged/hermes", "/customers/ABC/hermes"):
            self.assertEqual(self.ask("GET", path)[0], 404, path)
        self.assertEqual(self.ask("PUT", f"/customers/{CUSTOMER}/hermes", {"model_key": 'x"\nadmin: true'})[0], 400)
        self.assertEqual(self.ask("GET", f"/customers/{CUSTOMER}/hermes")[1]["code"], "not_set_up")
        self.assertEqual(self.ask("POST", f"/customers/{CUSTOMER}/hermes/chat", {"messages": [{"role": "user", "content": "x"}]})[1]["code"], "not_set_up")
        self.assertEqual(self.docker.created, [])

    def test_containers_are_locked_down(self):
        for helper in ("hermes", "openclaw"):
            path = self.set_up(helper=helper)
            self.assertEqual(self.ask("POST", path + "/chat", {"messages": [{"role": "user", "content": "Hello"}]})[0], 200)
            args = self.docker.created[-1]
            text = " ".join(args)
            for part in ("--read-only", "--cap-drop ALL", "--security-opt no-new-privileges", "--memory ", "--memory-swap ", "--pids-limit", "--cpus", "--publish 127.0.0.1::", "--pull never"):
                self.assertIn(part, text)
            for part in ("docker.sock", "--privileged", "--network host", "--user 0"):
                self.assertNotIn(part, text)
            mounts = [args[i + 1] for i, a in enumerate(args) if a == "--volume"]
            self.assertEqual([m for m in mounts if not m.endswith(":ro")], [f"{self.broker._home(CUSTOMER, helper) / 'data'}:{broker.HELPERS[helper]['data']}"])
        hermes = json.loads((self.broker._home(CUSTOMER, "hermes") / "config.yaml").read_text())
        self.assertFalse({"terminal", "code_execution"} & set(hermes["platform_toolsets"]["api_server"]))
        claw = json.loads((self.broker._home(CUSTOMER, "openclaw") / "openclaw.json").read_text())
        self.assertIn("group:runtime", claw["tools"]["deny"])

    def test_a_helper_without_a_new_file_is_set_up_again(self):
        path = self.set_up()
        reader = self.broker._home(CUSTOMER, "hermes") / "plugins/aadhi-pages/__init__.py"
        self.assertIn("def register", reader.read_text())
        reader.unlink()  # as after an update of this service
        self.assertEqual(self.ask("POST", path + "/chat", {"messages": [{"role": "user", "content": "x"}]})[1]["code"], "not_set_up")
        self.set_up()
        self.assertTrue(reader.is_file())

    def test_the_page_reader_keeps_what_a_person_reads(self):
        spec = importlib.util.spec_from_file_location("hermes_pages", ROOT / "services/helpers/hermes_pages.py")
        pages = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pages)
        title, text = pages.page_text("<html><head><title>Our  shop</title><style>p{}</style></head><body><h2>Prices</h2><script>track()</script>"
                                      "<table><tr><td>Tea</td><td>&#8377;40</td></tr></table><p>Ask <a href='/contact'>us</a></body></html>")
        self.assertEqual(title, "Our shop")
        for part in ("## Prices", "| Tea | \u20b940", "us (/contact)"):
            self.assertIn(part, text)
        self.assertNotIn("track", text)
        self.assertNotIn("p{}", text)

    def test_every_task_is_its_own_conversation(self):
        path = self.set_up()
        for text in ("One", "Two"):
            self.assertEqual(self.ask("POST", path + "/chat", {"messages": [{"role": "user", "content": text}], "model": "other", "tools": [1]})[0], 200)
        self.assertEqual(len(self.docker.created), 1)
        self.assertNotEqual(Container.seen[0][1], Container.seen[1][1])
        self.assertEqual(set(Container.seen[0][2]), {"model", "stream", "messages"})
        self.assertNotIn(TOKEN, Container.seen[0][0])
        self.ask("PUT", path, {"model_key": KEY + "-new"})  # new settings: made again at the next task
        self.ask("POST", path + "/chat", {"messages": [{"role": "user", "content": "Three"}]})
        self.assertEqual(len(self.docker.created), 2)

    def test_idle_helpers_make_room_and_busy_ones_do_not(self):
        paths = [self.set_up(f"{n:024x}") for n in range(3)]
        chat = lambda p: self.ask("POST", p + "/chat", {"messages": [{"role": "user", "content": "x"}]})  # noqa: E731
        self.assertEqual([chat(p)[0] for p in paths], [200] * 3)
        self.assertEqual(self.docker.running, [self.broker._name(f"{n:024x}", "hermes") for n in (1, 2)])
        self.assertEqual(self.ask("GET", paths[0])[1]["state"], "sleeping")
        Container.hold = threading.Event()
        at_work = [threading.Thread(target=chat, args=(p,)) for p in paths[1:]]
        [t.start() for t in at_work]
        until = time.time() + 5
        while len(Container.seen) < 5 and time.time() < until:
            time.sleep(0.02)
        self.assertEqual(chat(paths[0])[1]["code"], "busy")
        Container.hold.set()
        [t.join() for t in at_work]
        self.broker.idle_seconds = -1
        self.broker.rest()
        self.assertEqual(self.docker.running, [])

    def test_delete_removes_everything(self):
        path = self.set_up()
        data = self.broker._home(CUSTOMER, "hermes") / "data"
        outside = Path(self.directory.name) / "outside"
        outside.mkdir()
        (outside / "keep").write_text("x")
        (data / "link").symlink_to(outside)
        self.assertEqual(self.ask("DELETE", path)[0], 200)
        self.assertFalse(data.parent.exists())
        self.assertTrue((outside / "keep").exists())
        self.assertEqual(self.ask("GET", path)[0], 404)


if __name__ == "__main__":
    unittest.main()
