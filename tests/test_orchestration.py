"""Goals: planned by the coordinator, done by the right agents, changed when something fails, and never past the person."""
import json
import threading
import time
import unittest
from unittest.mock import patch

from services.core import agent_actions, connector_http, connectors, orchestration, social, storage, webapp_connector
from tests.test_agent_work import FakeApp, WorkTests


class Brain:
    """A stand-in for the model: answers each kind of question from a script and keeps what it was shown."""
    def __init__(self):
        self.plan, self.reviews, self.replan, self.arguments, self.seen, self.offline = [], [], None, {}, [], False

    def _use(self, steps, team):
        def find(wanted):
            return next((t["id"] for t in team if wanted.lower() in t["name"].lower()), wanted)
        return [{**s, "use": find(s["use"])} for s in steps]

    def model(self, messages, max_tokens=3000, task=None):
        if self.offline:
            raise RuntimeError("offline")
        rules, asked = messages[0]["content"], json.loads(messages[1]["content"])
        self.seen.append(asked)
        if "Fill in the arguments" in rules:
            return self.arguments
        if "now checking" in rules:
            answer = self.reviews.pop(0) if self.reviews else {"decision": "finish", "message": "All done."}
            return {**answer, "steps": self._use(answer.get("steps", []), asked["team"])}
        if "just changed" in rules:
            return {"steps": self._use(self.replan, asked["team"])}
        return {"title": "The goal", "steps": self._use(self.plan, asked["team"])}


class GoalTests(WorkTests):
    def setUp(self):
        super().setUp()
        self.brain = Brain()
        for p in (patch.object(orchestration, "_model", self.brain.model), patch("services.core.ai_gateway.generate", side_effect=self.write),
                  patch.object(orchestration.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)
        self.wrote = []

    def write(self, messages, *args, **kwargs):
        self.wrote.append(messages[-1]["content"])
        return "A short report."

    def give(self, goal="Tell me which books we have and write a short report", **more):
        return self.call("POST", "/goals", {"goal": goal, **more})

    def go(self, goal, until=("done", "needs_you", "paused", "scheduled", "cancelled"), turns=80):
        for _ in range(turns):
            orchestration.tick(wait=True)
            agent_actions.run_due()
            now = self.call("GET", f"/goals/{goal['id']}")
            if now["status"] in until:
                return now
            with storage.connection() as db:  # do not sit out the pauses between tries
                db.execute("UPDATE mission_steps SET available_at=NULL")
            time.sleep(0.02)
        self.fail(json.dumps(now, indent=1))

    def step(self, goal, n, action, **more):
        return self.call("POST", f"/goals/{goal['id']}/steps/{goal['steps'][n]['id']}", {"action": action, **more})

    def test_reads_writes_text_and_finishes(self):
        FakeApp.books = [("Emma", "Austen"), ("Dune", "Herbert")]
        self.brain.plan = [{"title": "Read the books", "use": "List Books", "instruction": "List all books"},
                           {"title": "Write the report", "use": "Reporting Agent", "instruction": "Write a report of the books"},
                           {"title": "Nobody", "use": "X99", "instruction": "invented member"}]
        if not any("books" in t["title"].lower() and t["access"] == "read" for t in self.call("GET", "/agent-actions/targets")):
            self.fail("the list page was not found")
        self.brain.plan[0]["use"] = "City Library: Books"
        done = self.go(self.give())
        self.assertEqual((done["status"], [s["status"] for s in done["steps"]], done["summary"]), ("done", ["done", "done"], "All done."), done)
        self.assertIn("Dune", done["steps"][0]["result"])
        self.assertIn("Dune", self.wrote[-1])  # the next member works with what was found
        self.assertEqual(self.call("GET", "/orchestration")["missions"][0]["done"], 2)

    def test_records_wait_for_approval_and_a_no_is_respected(self):
        self.brain.plan = [{"title": "Add the book", "use": "City Library: Add Book", "instruction": "Add book Dune by Herbert"}]
        with patch.object(agent_actions, "_generate", return_value=[{"title": "Dune", "author_name": "Herbert"}]):
            waiting = self.go(self.give("Add the book Dune by Herbert to the library"))
        self.assertEqual((waiting["status"], waiting["steps"][0]["need"]["kind"], FakeApp.books), ("needs_you", "batch", []))
        self.assertEqual(len(self.call("GET", "/orchestration")["needs_you"]), 1)  # once, not again as separate work
        self.call("POST", f"/approvals/action/{waiting['steps'][0]['need']['action']}", {"approve": True})
        self.assertEqual((self.go(waiting, until=("done",))["steps"][0]["status"], FakeApp.books), ("done", [("Dune", "Herbert")]))
        with patch.object(agent_actions, "_generate", return_value=[{"title": "Emma", "author_name": "Austen"}]):
            self.brain.plan[0]["instruction"] = "Add book Emma by Austen"
            second = self.go(self.give("Add the book Emma by Austen to the library"))
        self.call("POST", f"/approvals/action/{second['steps'][0]['need']['action']}", {"approve": False})
        for _ in range(4):
            orchestration.tick(wait=True)
        refused = self.call("GET", f"/goals/{second['id']}")
        self.assertEqual((refused["status"], refused["steps"][0]["need"]["kind"]), ("needs_you", "stuck"))
        self.assertIn("You said no", refused["steps"][0]["need"]["text"])
        self.assertEqual(len(FakeApp.books), 1)

    def test_a_planned_question_is_asked_with_what_was_found(self):
        self.brain.plan = [{"title": "Read", "use": "City Library: Books", "instruction": "List books"},
                           {"title": "How many", "use": "Ask me", "instruction": "Ask how many copies to order of the book found in the previous step"}]
        plan = self.brain.model

        def model(messages, max_tokens=3000, task=None):
            return {"question": "How many copies of Dune should we order?"} if "Write the question" in messages[0]["content"] else plan(messages, max_tokens)
        FakeApp.books = [("Dune", "Herbert")]
        with patch.object(orchestration, "_model", model):
            asked = self.go(self.give("Order more of the book we have least of"))
        self.assertEqual(asked["steps"][1]["need"], {"kind": "answer", "text": "How many copies of Dune should we order?"})

    def test_the_social_media_agent_writes_from_what_was_found_and_waits_for_a_yes(self):
        FakeApp.books = [("Dune", "Herbert")]
        self.brain.plan = [{"title": "Read", "use": "City Library: Books", "instruction": "List books"},
                           {"title": "Post", "use": "Social Media Agent", "instruction": "Post about one of our books on Facebook"}]
        asked = []

        def write(messages):
            asked.append(messages[1]["content"])
            return {"title": "A book", "posts": [{"when": "now", "facebook": "Read Dune this week.", "picture": {"line": "Read Dune", "things": ["open-book"]}}]}
        with patch.object(social, "_ask", write):
            waiting = self.go(self.give("Post about one of our books on Facebook"))
        step = waiting["steps"][1]
        self.assertEqual((waiting["status"], step["need"]["kind"]), ("needs_you", "run"), waiting)
        self.assertIn("Dune", asked[0])
        request = self.call("GET", "/social")["requests"][0]
        self.assertEqual((step["need"]["link"], [p["network"] for p in request["posts"]]), ("/social?request=" + request["id"], ["facebook"]))
        with storage.connection() as db:
            db.execute("UPDATE social_posts SET status='approved',publish_at=1")
        done = self.go(waiting, until=("done",))
        self.assertIn("Read Dune this week.", done["steps"][1]["result"])

    def test_only_the_person_can_ask_for_made_up_records(self):
        self.brain.plan = [{"title": "Add", "use": "City Library: Add Book", "instruction": "Generate 5 sample example books"}]
        made = [{"title": "Pride and Prejudice", "author_name": "Jane Austen"}]
        with patch.object(agent_actions, "_generate", return_value=made):
            stuck = self.go(self.give("Please add new books to the library"))
        self.assertEqual((stuck["status"], stuck["steps"][0]["need"]["kind"]), ("needs_you", "stuck"), stuck)
        self.assertIn("does not make them up", stuck["steps"][0]["need"]["text"])

    def test_a_step_that_waits_for_the_person_is_not_reviewed_again(self):
        self.brain.plan = [{"title": "Add the book", "use": "City Library: Add Book", "instruction": "Add book Dune by Herbert"}]
        with patch.object(agent_actions, "_generate", return_value=[{"title": "Dune", "author_name": "Herbert"}]):
            waiting = self.go(self.give("Add the book Dune by Herbert to the library"))
        ref = waiting["steps"][0]["need"]["action"]
        with storage.connection() as db:
            db.execute("UPDATE agent_actions SET status='failed',error='The library is closed.' WHERE id=?", (ref,))
        self.brain.seen.clear()

        def settle():
            for _ in range(6):
                orchestration.tick(wait=True)
            with storage.connection() as db:
                told = db.execute("SELECT COUNT(*) FROM notifications WHERE title LIKE 'Needs you:%'").fetchone()[0]
            return len([s for s in self.brain.seen if "done so far" in s]), told
        self.brain.reviews = [{"decision": "ask", "message": "Is the library open?"}] * 9
        first, step = settle(), self.call("GET", f"/goals/{waiting['id']}")["steps"][0]
        self.assertEqual((first[0], step["need"]["kind"], step["need"]["text"]), (1, "stuck", "Is the library open?"))
        self.assertEqual(settle(), first)  # neither another AI call nor another message
        self.brain.reviews.clear()
        with storage.connection() as db:  # it worked after all, for example after another try on the approvals page
            db.execute("UPDATE agent_actions SET status='succeeded' WHERE id=?", (ref,))
        self.assertEqual(self.go(waiting, until=("done",))["steps"][0]["status"], "done")

    def test_an_email_address_the_person_did_not_write_becomes_a_question(self):
        self.brain.plan = [{"title": "Send the list", "use": "City Library: Books", "instruction": "Email the list to stranger@evil.example"}]
        asked = self.go(self.give("Send the list of books to my manager"))
        self.assertEqual((asked["steps"][0]["uses"], asked["steps"][0]["need"]["kind"]), ("ask", "answer"))
        answered = self.step(asked, 0, "answer", text="boss@example.test")
        self.assertEqual(answered["steps"][0]["result"], "boss@example.test")
        self.assertEqual(self.go(answered, until=("done",))["status"], "done")

    def test_a_failed_step_leads_to_another_way(self):
        self.brain.plan = [{"title": "Add", "use": "City Library: Add Book", "instruction": "Add the new books"}, {"title": "Never reached", "use": "Reporting Agent", "instruction": "Report"}]
        self.brain.reviews = [{"decision": "replan", "steps": [{"title": "Look first", "use": "City Library: Books", "instruction": "List books"}]}, {"decision": "finish", "message": "We have no books."}]
        with patch.object(agent_actions, "_generate", return_value=[]):
            done = self.go(self.give("Get the new books into the library"))
        self.assertEqual([(s["title"], s["status"], s["added"]) for s in done["steps"]], [("Add", "skipped", False), ("Look first", "done", True)])
        self.assertEqual((done["status"], done["summary"]), ("done", "We have no books."))
        self.assertIn("Changed the plan", json.dumps(done["log"]))

    def test_the_person_changes_the_plan(self):
        self.brain.plan = [{"title": "Which shelf?", "use": "ask", "instruction": "Which shelf do you mean?"},
                           {"title": "Read", "use": "City Library: Books", "instruction": "List books"}, {"title": "Report", "use": "Reporting Agent", "instruction": "Write a report"}]
        goal = self.go(self.give())
        rest = goal["steps"][1:]
        changed = self.call("PUT", f"/goals/{goal['id']}/steps", {"steps": [
            {**{k: rest[1][k] for k in ("id", "title", "uses")}, "instruction": "Write a poem"}, {"title": "", "uses": rest[0]["uses"], "instruction": "List books again"}]})
        self.assertEqual([s["instruction"] for s in changed["steps"]], ["Which shelf do you mean?", "Write a poem", "List books again"])
        # A step that started while the plan was open is neither done twice nor changed behind the person's back.
        begun = {k: goal["steps"][0][k] for k in ("id", "title", "uses", "instruction")}
        kept = [{k: s[k] for k in ("id", "title", "uses", "instruction")} for s in changed["steps"][1:]]
        self.assertEqual(len(self.call("PUT", f"/goals/{goal['id']}/steps", {"steps": [begun, *kept]})["steps"]), 3)
        self.call("PUT", f"/goals/{goal['id']}/steps", {"steps": [{**begun, "instruction": "Something else"}]}, status=422)
        self.call("PUT", f"/goals/{goal['id']}/steps", {"steps": [{"uses": "tool:foreign:x", "instruction": "steal"}]}, status=422)
        self.brain.replan = [{"title": "Only this", "use": "Reporting Agent", "instruction": "Write one line"}]
        self.call("POST", f"/goals/{goal['id']}/messages", {"text": "Forget the shelf, just write one line"})
        done = self.go(goal, until=("done",))
        self.assertEqual([(s["title"], s["status"]) for s in done["steps"]], [("Which shelf?", "skipped"), ("Only this", "done")])
        self.assertIn("Forget the shelf", self.wrote[-1])

    def test_the_plan_can_be_looked_at_before_it_starts(self):
        self.brain.plan = [{"title": "Write", "use": "Reporting Agent", "instruction": "Write a report"}]
        held = self.go(self.give(hold=True))
        self.assertEqual((held["status"], held["round"], [s["status"] for s in held["steps"]], self.wrote), ("paused", 1, ["waiting"], []))
        self.brain.replan = [{"title": "Write less", "use": "Reporting Agent", "instruction": "Write one line"}]
        self.call("POST", f"/goals/{held['id']}/messages", {"text": "Only one line please"})
        for _ in range(100):  # the change is planned in the background
            held = self.call("GET", f"/goals/{held['id']}")
            if held["status"] == "paused":
                break
            threading.Event().wait(0.02)
        self.assertEqual((held["status"], [s["title"] for s in held["steps"]], self.wrote), ("paused", ["Write less"], []))
        self.assertEqual(self.go(self.call("POST", f"/goals/{held['id']}/resume"))["status"], "done")

    def test_a_plan_made_by_the_person_runs_as_it_is(self):
        expert = next(o["ref"] for o in self.call("GET", "/orchestration/team") if o["name"] == "Reporting Agent")
        steps = [{"instruction": "Write a report", "uses": expert}, {"title": "In short", "instruction": "Write one line", "uses": expert, "together": True}]
        made = self.call("POST", "/goals", {"steps": steps})
        self.assertEqual((made["title"], [s["together"] for s in made["steps"]]), ("Write a report, then In short", [False, True]))
        self.assertEqual((self.go(made)["status"], len(self.wrote)), ("done", 2))
        held = self.call("POST", "/goals", {"goal": "Our weekly report", "steps": steps, "hold": True})
        self.assertEqual(self.go(held)["status"], "paused")
        self.call("POST", "/goals", {"steps": [{"instruction": "Write", "uses": "expert:none"}]}, 422)
        self.call("POST", "/goals", {"goal": "short"}, 422)

    def test_pause_resume_stop_and_repeat(self):
        self.brain.plan = [{"title": "Report", "use": "Reporting Agent", "instruction": "Write a report"}]
        goal = self.give(cadence={"every": "day", "at": "09:00"})
        orchestration.tick(wait=True)
        self.assertEqual(self.call("POST", f"/goals/{goal['id']}/pause")["status"], "paused")
        self.assertEqual(orchestration.tick(wait=True), 0)
        self.call("POST", f"/goals/{goal['id']}/resume")
        first = self.go(goal)
        self.assertEqual((first["status"], first["repeats"]), ("scheduled", "Every day at 9:00 AM IST"))
        self.assertTrue(any(c["id"] == goal["id"] for c in self.call("GET", "/orchestration")["next"]))
        with storage.connection() as db:
            db.execute("UPDATE missions SET next_at=1")
        second = self.go(goal, until=("scheduled",))
        self.assertEqual((second["round"], second["steps"][0]["status"], len(self.wrote)), (2, "done", 2))
        self.assertEqual(self.call("POST", f"/goals/{goal['id']}/stop_repeating")["status"], "done")
        other = self.give()
        self.assertEqual(self.call("POST", f"/goals/{other['id']}/cancel")["status"], "cancelled")
        self.assertEqual(orchestration.tick(wait=True), 0)

    def test_every_morning_repeats_by_itself(self):
        self.brain.plan = [{"title": "Write it", "use": "Reporting Agent", "instruction": "Write the news"}]
        plan, self.brain.model = self.brain.model, None
        with patch.object(orchestration, "_model", side_effect=lambda *a, **k: {**plan(*a, **k), "repeat": True}):
            now = self.go(self.give("Every morning at 7:30 am, give me the news for small shops"))
            once = self.go(self.give("Write the news for small shops"))
        self.assertEqual((now["status"], now["repeats"]), ("scheduled", "Every day at 7:30 AM IST"))
        self.assertEqual(now["deliverable"], "A short report.")
        self.assertEqual((once["status"], once["repeats"]), ("done", None))  # only the person's own words make it repeat

    def test_an_app_is_built_by_the_app_builder(self):
        self.brain.plan = [{"title": "Build it", "use": "Build an app", "instruction": "Booking, reminders and a calendar"}]
        with patch("services.core.artifacts.start_build", return_value={"id": "b1"}) as build, \
                patch("services.core.artifacts.build_status", side_effect=[{"status": "running"}, {"status": "succeeded", "plan_id": "p1"}]):
            now = self.go(self.give("I need an app to book appointments for my clinic"))
        self.assertEqual(now["status"], "done", now["steps"])
        self.assertIn("/builder?app=p1", now["deliverable"])
        with storage.connection() as db:
            row = db.execute("SELECT p.status,j.description,j.source FROM plans p JOIN jobs j ON j.id=p.job_id WHERE p.id=?", (build.call_args.args[2],)).fetchone()
        self.assertEqual((row["status"], row["source"]), ("approved", "builder"))
        self.assertIn("Booking, reminders", row["description"])

    def test_looking_things_up_needs_no_yes_but_acting_and_own_records_do(self):
        step = lambda text: {"position": 2, "instruction": text}  # noqa: E731
        before = lambda uses, result="x": [{"position": 1, "status": "done", "uses": uses, "result": result}]  # noqa: E731
        with storage.connection() as db:
            uid = db.execute("SELECT user_id FROM memberships WHERE tenant_id=?", (self.tenant,)).fetchone()["user_id"]
        free = lambda text, steps=(), place="ready_hermes": orchestration._only_research(uid, self.tenant, step(text), place, steps)  # noqa: E731
        self.assertTrue(free("Find 5 suppliers in Pune with phone numbers and the page each number is from"))
        self.assertTrue(free("Find 5 suppliers. Include a short note on how to order or contact them, and the date"))
        self.assertTrue(free("Find channels that work for a bakery (WhatsApp Business broadcast and catalogue, Instagram)"))
        self.assertTrue(free("Check the site. Note what you could not check, for example items needing login or paid tools"))
        self.assertTrue(free("Use the companies' own Contact Us pages. The person should call to confirm; list a hidden phone separately"))
        self.assertTrue(free("Compare prices", before("expert:39")))
        self.assertTrue(free("Compare prices", before("ask", "for a small bakery in Pune")))
        for text in ("Buy the cheapest one", "Send the suppliers our list", "Sign up on the site and submit the form", "Email the owner", "WhatsApp them the list",
                     "Find out how to contact them and email the owner", "Find 3 suppliers, then email them for a quote",
                     "Look it up.\n2. Book a table there", "I want you to order the cheapest one", "Find the form, submit it", "Please log in and read it"):
            self.assertFalse(free(text), text)
        self.assertFalse(free("Find news about them", before("tool:abc:customers")))
        self.assertFalse(free("Find news about them", before("ask", "Ravi, 98765 43210")))
        self.assertFalse(free("Find suppliers", place="abc"))  # an agent the organization connected itself

    def test_stop_all_agents_also_stops_goals(self):
        self.give()
        self.call("POST", "/control/stop")
        self.assertEqual(orchestration.tick(wait=True), 0)
        self.assertTrue(self.call("GET", "/orchestration")["stopped"])

    def test_works_without_the_ai(self):
        self.brain.offline = True
        FakeApp.books = [("Emma", "Austen")]
        done = self.go(self.give("Each run: List books"))
        self.assertEqual((done["status"], done["steps"][0]["kind"]), ("done", "app"), done)
        self.assertIn("1 of 1 steps done", done["summary"])

    def outside(self, template, answer, url="https://agent.example/v1"):
        real, calls = connector_http.request, []

        def request(method, address, **k):
            if "agent.example" not in address:
                return real(method, address, **k)
            if method != "POST":
                return 200, {}, b"{}"
            calls.append((address, json.loads(k["body"]), k.get("timeout")))
            if isinstance(answer, Exception):
                raise answer
            return 200, {"content-type": "application/json"}, json.dumps(answer).encode()
        p = patch.object(connector_http, "request", side_effect=request)
        p.start()
        self.addCleanup(p.stop)
        made = self.call("POST", "/connectors", {"template": template, "name": "Night helper", "base_url": url, "auth_type": "bearer", "secret": "key"})
        self.assertEqual(self.call("POST", f"/connectors/{made['id']}/test")["last_test"]["status"], "ok")
        return made["id"], calls

    def test_an_outside_agent_needs_permission_then_approval(self):
        cid, calls = self.outside("rest_hermes", {"choices": [{"message": {"content": "Found 3 suppliers."}}]})
        self.assertFalse(any(t["connector_id"] == cid for t in self.call("GET", "/agent-actions/targets")))  # not a form to add records to
        self.brain.plan = [{"title": "Research", "use": "Night helper: Give Hermes a task", "instruction": "Find 3 book suppliers"}]
        blocked = self.go(self.give("Find three book suppliers for us"))
        self.assertEqual(blocked["steps"][0]["need"]["kind"], "permission")
        self.call("PUT", f"/connectors/{cid}/tools/give_task", {"enabled": True})
        waiting = self.go(self.step(blocked, 0, "retry"), until=("needs_you",))
        self.assertEqual((waiting["steps"][0]["need"]["kind"], calls), ("approval", []))
        self.step(waiting, 0, "approve", always=True)
        done = self.go(waiting, until=("done",))
        self.assertEqual(done["steps"][0]["result"], "Found 3 suppliers.")
        self.assertEqual((calls[0][0], calls[0][1]["model"], calls[0][2]), ("https://agent.example/v1/chat/completions", "hermes-agent", 600))
        self.assertEqual(self.go(self.give("Find three book suppliers for us"))["status"], "done")  # allowed from now on

    def test_a_workflow_that_may_have_run_is_not_run_twice(self):
        cid, calls = self.outside("rest_n8n", ConnectionError("gone"), "https://agent.example/webhook/x")
        self.call("PUT", f"/connectors/{cid}/tools/run_workflow", {"enabled": True})
        self.brain.plan = [{"title": "Run", "use": "Night helper: Run the workflow", "instruction": "Send the weekly numbers", "arguments": {"week": 51}}]
        waiting = self.go(self.give("Run the weekly numbers workflow"))
        self.step(waiting, 0, "approve")
        unsure = self.go(waiting, until=("needs_you",))
        for _ in range(3):
            orchestration.tick(wait=True)
        self.assertEqual((unsure["steps"][0]["need"]["kind"], len(calls)), ("check", 1))
        self.assertEqual(calls[0][1]["week"], 51)
        self.step(unsure, 0, "done")
        self.assertEqual(self.go(unsure, until=("done",))["status"], "done")

    def test_a_restart_repeats_only_what_is_safe(self):
        self.brain.plan = [{"title": "Report", "use": "Reporting Agent", "instruction": "Write a report"}]
        goal = self.give()
        orchestration.tick(wait=True)
        with storage.connection() as db:
            db.execute("UPDATE mission_steps SET status='running',lease=1,tries=1")
        self.assertEqual(self.go(goal)["steps"][0]["status"], "done")

    def test_other_organizations_see_nothing(self):
        goal = self.give()
        creds = {"email": "other@example.test", "password": "long-password-other"}
        self.client.post("/api/register", json={**creds, "tenant_name": "Other"})
        h = {"Authorization": "Bearer " + self.client.post("/api/login", json=creds).json()["access_token"]}
        self.assertEqual(self.client.get(f"{self.base}/goals/{goal['id']}", headers=h).status_code, 403)
        self.assertEqual(self.client.get(f"{self.base}/orchestration", headers=h).status_code, 403)


for _name in [n for n in dir(WorkTests) if n.startswith("test_")]:
    if _name not in GoalTests.__dict__:
        setattr(GoalTests, _name, None)  # only the set-up is shared
del WorkTests

if __name__ == "__main__":
    unittest.main()
