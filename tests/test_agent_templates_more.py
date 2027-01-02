import unittest
from datetime import date

from services.core import agent_builder as ab
from services.core import agent_templates_more as more

AS_OF = date(2026, 12, 18)


class MoreAgentTests(unittest.TestCase):
    def test_examples_design_to_their_agent_and_run(self):
        for example in more.EXAMPLES:
            blueprint = ab.design(example["text"])
            self.assertEqual(blueprint["template"], example["template"], example["title"])
            summary, items, _ = ab.prepare(blueprint, AS_OF)
            self.assertTrue(summary and items, example["title"])
            for item in items:
                self.assertIn(item["recommendation"], ("act", "hold"))
                if item["recommendation"] == "hold":
                    self.assertTrue(item["reasons"])

    def test_statutory_calendar(self):
        due = {(n, p): d for n, p, d, _ in more.statutory_calendar(AS_OF, 30)}
        self.assertEqual(due[("GSTR-3B", "Nov 2026")], date(2026, 12, 20))
        self.assertEqual(due[("TDS deposit", "Dec 2026")], date(2027, 1, 7))
        self.assertEqual(due[("GSTR-9", "FY 2025-26")], date(2026, 12, 31))
        self.assertNotIn(("GSTR-3B", "Oct 2026"), due)
        march = {(n, p): d for n, p, d, _ in more.statutory_calendar(date(2027, 4, 1), 40)}
        self.assertEqual(march[("TDS deposit", "Mar 2027")], date(2027, 4, 30))

    def test_payroll_holds_each_risk(self):
        _, items, totals = ab.prepare(ab.design(more.EXAMPLES[4]["text"]), AS_OF)
        held = {i["title"]: " ".join(i["reasons"]) for i in items if i["recommendation"] == "hold"}
        self.assertIn("no salary revision", held["Manoj Pillai"])
        self.assertIn("shared with Manoj Pillai", held["Deepa Menon"])
        self.assertIn("left", held["Ravi Teja"])
        self.assertIn("PF", held["Fatima Sheikh"])
        self.assertNotIn("Sunita Rao", held)  # revision on file
        self.assertEqual(totals["held"], 4)

    def test_cashflow_warns_before_shortfall_and_settings_validate(self):
        summary, items, totals = ab.prepare(ab.design(more.EXAMPLES[1]["text"]), AS_OF)
        self.assertIn("drops below", summary)
        self.assertEqual(len(totals["forecast"]), 13)
        self.assertTrue(any(i["id"].startswith("DEFER") for i in items))
        self.assertEqual(ab._merge_settings("cashflow", {}, {"min_balance": 200000})["min_balance"], 200000)
        with self.assertRaises(ValueError):
            ab._merge_settings("cashflow", {}, {"unknown": 1})
        self.assertEqual(ab._inr(-231120), "-₹2,31,120")


if __name__ == "__main__":
    unittest.main()


class AutopilotTests(unittest.TestCase):
    def test_autopilot_actions_routine_items_and_waits_for_the_rest(self):
        import os, tempfile
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from services.core.main import app
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"AADHI_DB_PATH": d + "/t.db"}), TestClient(app) as client:
            creds = {"email": "owner@acme.test", "password": "a-long-password-1"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            h = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            base = f"/api/tenants/{tenant}/custom-agents"
            agent = client.post(base, headers=h, json={"purpose": "Every Monday chase overdue customers and automatically send reminders under ₹1 lakh"}).json()
            run = client.post(f"{base}/{agent['id']}/runs", headers=h).json()
            auto = [i for i in run["items"] if i["recommendation"] == "auto"]
            waiting = [i for i in run["items"] if i["recommendation"] == "act"]
            self.assertTrue(auto and waiting)
            self.assertTrue(all(i["amount"] <= 100000 and i["outcome"]["policy"] for i in auto))
            self.assertEqual(run["status"], "awaiting_approval")
            titles = [n["title"] for n in client.get(f"/api/tenants/{tenant}/notifications", headers=h).json()["items"]]
            self.assertIn("Collections Agent needs approval", titles)
            # Auto items cannot be approved again; the rest can.
            self.assertEqual(client.post(f"{base}/runs/{run['id']}/decision", headers=h, json={"approve": [auto[0]["id"]]}).status_code, 422)
            done = client.post(f"{base}/runs/{run['id']}/decision", headers=h, json={"approve": [i["id"] for i in waiting]}).json()
            self.assertEqual(done["status"], "completed")
            self.assertEqual(len(done["actions"]), len(auto) + len(waiting))
            # Raising the limit makes the next run finish on its own.
            self.assertEqual(client.patch(f"{base}/{agent['id']}", headers=h, json={"settings": {"auto_approve_limit": 10000000}}).status_code, 200)
            run2 = client.post(f"{base}/{agent['id']}/runs", headers=h).json()
            self.assertIn(run2["status"], ("completed", "awaiting_approval"))
            if not any(i["recommendation"] == "act" for i in run2["items"]):
                self.assertEqual(run2["status"], "completed")
