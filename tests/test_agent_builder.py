import os
import tempfile
import time
import unittest
from datetime import date
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import agent_builder as ab
from services.core.main import app
from services.core.storage import connection

AS_OF = date(2026, 12, 18)


class DesignTests(unittest.TestCase):
    def test_examples_map_to_their_templates(self):
        for example in ab.EXAMPLES:
            self.assertEqual(ab.design(example["text"])["template"], example["template"], example["title"])

    def test_bill_request_is_understood(self):
        b = ab.design("Pay the bills across the entire system, nothing over ₹2 lakh without me, within 7 days, every Monday at 10 am")
        self.assertEqual(b["template"], "bill_pay")
        self.assertEqual(b["settings"]["per_item_limit"], 200000)
        self.assertEqual(b["settings"]["due_within_days"], 7)
        self.assertEqual(len(b["settings"]["categories"]), 6)
        self.assertEqual(b["schedule"], {"kind": "weekly", "weekday": 0, "hour": 10})
        self.assertEqual(b["mode"], "sandbox")
        self.assertIn("approve", [s["kind"] for s in b["steps"]])

    def test_parsing_details(self):
        self.assertEqual(ab.design("Pay only our electricity and internet bills")["settings"]["categories"], ["power", "telecom"])
        self.assertIsNone(ab.parse_limit("pay bills due in 60 days"))
        self.assertEqual(ab.parse_limit("hold anything above Rs 50,000"), 50000)
        self.assertEqual(ab.parse_schedule("on the 5th of every month")["day"], 5)
        self.assertIsNone(ab.parse_schedule("pay bills"))
        unknown = ab.design("Summarise competitor news from industry blogs each week")
        self.assertEqual(unknown["template"], "custom")
        self.assertTrue(unknown["preview"])
        with self.assertRaises(ValueError):
            ab.design("pay")

    def test_next_run_is_in_the_future_and_on_schedule(self):
        now = time.time()
        weekly = ab.next_run({"kind": "weekly", "weekday": 2, "hour": 9}, now)
        self.assertGreater(weekly, now)
        self.assertLessEqual(weekly - now, 7 * 86400)
        monthly = ab.next_run({"kind": "monthly", "day": 28, "hour": 23}, now)
        self.assertGreater(monthly, now)


class RunTests(unittest.TestCase):
    def test_bill_run_holds_risky_bills(self):
        summary, items, totals = ab.prepare(ab.design(ab.EXAMPLES[0]["text"]), AS_OF)
        by_id = {i["id"]: i for i in items}
        self.assertEqual(by_id["B-PWR-1226"]["recommendation"], "hold")  # duplicate
        self.assertIn("higher than last cycle", by_id["B-WTR-1207"]["reasons"][0])
        self.assertEqual(by_id["B-SW-1232"]["recommendation"], "hold")  # bank details changed
        self.assertFalse(by_id["B-SW-1232"]["overridable"])
        self.assertTrue(by_id["B-RNT-0101"]["overridable"])  # only over the limit
        self.assertEqual(by_id["B-NET-1219"]["recommendation"], "act")
        self.assertTrue(any(i["source"] == "ERP vendor invoice" for i in items))
        self.assertEqual(len(by_id), len(items))  # ids are unique
        self.assertTrue(all(i["recommendation"] == "hold" for i in items if "Billed" in " ".join(i["reasons"])))
        self.assertEqual(totals["ready_total"], sum(i["amount"] for i in items if i["recommendation"] == "act"))

    def test_other_templates_produce_items(self):
        for example in [e for e in ab.EXAMPLES[1:] if not ab.TEMPLATES[e["template"]].get("live")]:
            summary, items, _ = ab.prepare(ab.design(example["text"]), AS_OF)
            self.assertTrue(items, example["title"])
            self.assertTrue(any(i["recommendation"] == "act" for i in items))

    def test_custom_agent_falls_back_without_a_model(self):
        def failing(messages):
            raise RuntimeError("offline")
        summary, items, totals = ab.prepare(ab.design("Draft a quarterly strategy memo for the leadership team each week"), AS_OF, failing)
        self.assertIn("did not answer", items[0]["draft"])
        self.assertEqual(totals["error"], "model unavailable")

    def test_custom_agent_returns_the_result_not_a_plan(self):
        seen = []
        def model(messages):
            seen.append(messages[0]["content"])
            return "<think>x</think>## Memo\nThe quarter closed well."
        summary, items, totals = ab.prepare(ab.design("Draft a quarterly strategy memo for the leadership team each week"), AS_OF, model)
        self.assertEqual(items[0]["draft"], "## Memo\nThe quarter closed well.")
        self.assertIn("return the result itself", seen[0])
        self.assertIn("Never invent live figures", seen[0])


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"AADHI_DB_PATH": self.dir.name + "/t.db"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def account(self, client, name):
        creds = {"email": f"{name}@example.test", "password": "long-password-" + name}
        tenant = client.post("/api/register", json={**creds, "tenant_name": name}).json()["tenant_id"]
        token = client.post("/api/login", json=creds).json()["access_token"]
        return tenant, {"Authorization": "Bearer " + token}

    def test_build_deploy_run_approve(self):
        with TestClient(app) as client:
            tenant, owner = self.account(client, "owner")
            base = f"/api/tenants/{tenant}/custom-agents"
            self.assertEqual(client.get("/agent-builder").status_code, 200)
            self.assertEqual(len(client.get("/api/agent-builder/examples").json()), 11)
            design = client.post("/api/agent-builder/design", json={"purpose": ab.EXAMPLES[0]["text"]}, headers=owner).json()
            self.assertEqual(design["template"], "bill_pay")

            agent = client.post(base, json={"purpose": ab.EXAMPLES[0]["text"], "name": "Acme bills"}, headers=owner).json()
            self.assertEqual(agent["status"], "active")
            self.assertIsNotNone(agent["next_run_at"])
            self.assertEqual({c["channel"] for c in agent["channels"]}, {"workspace", "desktop", "mobile", "api", "mcp", "schedule"})

            run = client.post(f"{base}/{agent['id']}/runs", headers=owner).json()
            self.assertEqual(run["status"], "awaiting_approval")
            tower = {a["id"]: a for a in client.get(f"/api/tenants/{tenant}/agent-tower", headers=owner).json()["agents"]}
            self.assertEqual(tower["built:" + agent["id"]]["health"], "needs_approval")
            self.assertEqual(tower["built:" + agent["id"]]["awaiting_approval"], 1)
            activity = client.get(f"/api/tenants/{tenant}/activity", headers=owner).json()
            shown = next(i for i in activity["items"] if i["id"] == run["id"])
            self.assertAlmostEqual(shown["started_at"] / 1000, time.time(), delta=120)  # milliseconds, like every other item
            self.assertFalse(activity["automation_stopped"])
            ready = [i["id"] for i in run["items"] if i["recommendation"] == "act"]
            held = next(i["id"] for i in run["items"] if i["recommendation"] == "hold" and not i["overridable"])
            over = next(i["id"] for i in run["items"] if i["overridable"])
            decision = f"{base}/runs/{run['id']}/decision"
            self.assertEqual(client.post(decision, json={"approve": [held]}, headers=owner).status_code, 422)
            self.assertEqual(client.post(decision, json={"approve": [over]}, headers=owner).status_code, 422)
            done = client.post(decision, json={"approve": ready[:2] + [over], "override": [over]}, headers=owner).json()
            self.assertEqual(done["status"], "completed")
            self.assertEqual(len(done["actions"]), 3)
            self.assertTrue(all(a["confirmation"].startswith("SBX-") and a["status"] == "completed_in_sandbox" for a in done["actions"]))
            self.assertEqual(client.post(decision, json={"approve": ready[:1]}, headers=owner).status_code, 409)

            tower = client.get(f"{base}/tower", headers=owner).json()
            self.assertEqual(tower["totals"]["agents"], 1)
            self.assertEqual(tower["totals"]["actions"], 3)
            self.assertIn("run.approved", [e["action"] for e in tower["events"]])
            summary = client.get(f"/api/tenants/{tenant}/control-summary", headers=owner).json()
            self.assertEqual(summary["built_agents"]["total"], 1)

            # Pause, organization stop and retire.
            client.patch(f"{base}/{agent['id']}", json={"status": "paused"}, headers=owner)
            self.assertEqual(client.post(f"{base}/{agent['id']}/runs", headers=owner).status_code, 403)
            client.patch(f"{base}/{agent['id']}", json={"status": "active"}, headers=owner)
            client.post(f"/api/tenants/{tenant}/control/stop", headers=owner)
            self.assertTrue(client.get(f"/api/tenants/{tenant}/activity", headers=owner).json()["automation_stopped"])
            self.assertEqual(client.post(f"{base}/{agent['id']}/runs", headers=owner).status_code, 403)
            client.post(f"/api/tenants/{tenant}/control/resume", headers=owner)
            pending = client.post(f"{base}/{agent['id']}/runs", headers=owner).json()
            self.assertEqual(client.delete(f"{base}/{agent['id']}", headers=owner).status_code, 204)
            self.assertEqual(client.get(f"{base}/runs/{pending['id']}", headers=owner).json()["status"], "cancelled")
            self.assertEqual(client.get(base, headers=owner).json(), [])

    def test_roles_tenancy_and_mcp(self):
        with TestClient(app) as client:
            tenant, owner = self.account(client, "owner")
            other_tenant, other = self.account(client, "other")
            base = f"/api/tenants/{tenant}/custom-agents"
            agent = client.post(base, json={"purpose": ab.EXAMPLES[1]["text"]}, headers=owner).json()
            self.assertEqual(client.get(base, headers=other).status_code, 403)
            self.assertEqual(client.post(f"{base}/{agent['id']}/runs", headers=other).status_code, 403)

            # A member can run but cannot approve or deploy.
            _, member = self.account(client, "member")
            with connection() as db:
                uid = db.execute("SELECT id FROM users WHERE email='member@example.test'").fetchone()["id"]
                db.execute("INSERT INTO memberships(tenant_id,user_id,role) VALUES (?,?,'member')", (tenant, uid))
            run = client.post(f"{base}/{agent['id']}/runs", headers=member).json()
            ids = [i["id"] for i in run["items"] if i["recommendation"] == "act"]
            self.assertEqual(client.post(f"{base}/runs/{run['id']}/decision", json={"approve": ids}, headers=member).status_code, 403)
            self.assertEqual(client.post(base, json={"purpose": ab.EXAMPLES[2]["text"]}, headers=member).status_code, 403)

            # MCP clients can list and start runs; approval stays in the workspace.
            token = client.post(f"/api/tenants/{tenant}/mcp-tokens", json={"name": "Claude", "scope": "write"}, headers=owner).json()["token"]
            call = lambda name, args: client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}},
                                                  headers={"Authorization": "Bearer " + token}).json()["result"]
            listed = call("list_custom_agents", {})
            self.assertEqual(listed["structuredContent"]["agents"][0]["id"], agent["id"])
            started = call("run_custom_agent", {"agent_id": agent["id"]})
            self.assertFalse(started["isError"])
            self.assertEqual(started["structuredContent"]["status"], "awaiting_approval")
            self.assertEqual(started["structuredContent"]["trigger"], "mcp")
            with self.assertRaises(PermissionError):
                ab.decide(None, tenant, started["structuredContent"]["id"], ids, channel="mcp")

    def test_scheduled_runs(self):
        with TestClient(app) as client:
            tenant, owner = self.account(client, "owner")
            agent = client.post(f"/api/tenants/{tenant}/custom-agents", json={"purpose": ab.EXAMPLES[3]["text"]}, headers=owner).json()
            self.assertEqual(ab.run_due(agent["next_run_at"] - 10), 0)
            self.assertEqual(ab.run_due(agent["next_run_at"] + 1), 1)
            runs = client.get(f"/api/tenants/{tenant}/custom-agents/runs", headers=owner).json()
            self.assertEqual([r["trigger"] for r in runs], ["schedule"])
            self.assertEqual(ab.run_due(agent["next_run_at"] + 2), 0)


if __name__ == "__main__":
    unittest.main()


class ClarifyTests(unittest.TestCase):
    VAGUE = "i have an existing application, i want to handle operations on daily basis."

    def test_vague_request_gets_questions_and_an_app_connection(self):
        blueprint = ab.design(self.VAGUE)
        self.assertTrue(blueprint["needs_details"])
        self.assertEqual([q["key"] for q in blueprint["questions"]], ["app", "task", "outcome"])
        self.assertEqual(blueprint["requirements"][0]["connect"], "webapp_forms")

    def test_concrete_requests_deploy_straight_away(self):
        for text in ("Draft a quarterly strategy memo for the leadership team each week",
                     "Every weekday at 9 am, list the DeskFlow records from our system",
                     self.VAGUE + "\nApplication: DeskFlow. Each run: check open tickets and flag the ones past their SLA."):
            self.assertFalse(ab.design(text)["needs_details"], text)

    def test_schedule_is_asked_when_missing(self):
        self.assertIn("schedule", [q["key"] for q in ab.design("help me with my app please")["questions"]])

    def test_vague_request_is_not_deployed(self):
        with self.assertRaisesRegex(ValueError, "Which application is it"):
            ab.create("u", "t", self.VAGUE)
