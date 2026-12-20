"""Agents that send email: Agent Builder email agents, tasks that send, and read-then-mail actions."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import agent_builder as ab
from services.core import email_delivery as ed
from services.core import orchestrator, runtime
from services.core.main import app
from services.core.storage import connection

PROMO = ("Create an agent to send daily promotion emails to this email id with list of ecommerce offer - "
         "webworklancer@gmail.com --> send an test email now")
WEATHER = "daily weather data need to send email to this id mechvignesh65@gmail.com"


def fake_weather(method, url, **_):
    if "geocoding" in url:
        body = {"results": [{"name": "Chennai", "admin1": "Tamil Nadu", "country": "India", "latitude": 13.08, "longitude": 80.27}]}
    else:
        body = {"current": {"temperature_2m": 31.2, "apparent_temperature": 35.0, "relative_humidity_2m": 70, "wind_speed_10m": 12.0, "weather_code": 2},
                "daily": {"time": ["2026-12-20", "2026-12-21", "2026-12-22"], "weather_code": [2, 61, 3], "temperature_2m_max": [31, 30, 29],
                          "temperature_2m_min": [24, 23, 23], "precipitation_probability_max": [10, 70, 20], "precipitation_sum": [0, 6.2, 0.4],
                          "sunrise": ["2026-12-20T06:22"] * 3, "sunset": ["2026-12-20T17:48"] * 3}}
    return 200, {}, json.dumps(body).encode()


def fake_model(messages):
    return json.dumps({"subject": "Today's offers", "title": "Today's offers", "paragraphs": ["Big savings today."],
                       "table": [{"Product": "Headphones", "Deal": "40% off"}]})


class ParsingTests(unittest.TestCase):
    def test_requests_that_send_email(self):
        self.assertTrue(ed.wants_email(PROMO))
        self.assertTrue(ed.wants_email(WEATHER))
        self.assertTrue(ed.wants_email("fetch products from the system and send email to mechvignesh65@gmail.com now"))
        self.assertFalse(ed.wants_email("Summarise our sales for the quarter"))
        self.assertFalse(ed.wants_email("Who is a@b.com?"))
        self.assertEqual(ed.recipients(PROMO), ["webworklancer@gmail.com"])
        self.assertEqual(ed.kind_of(PROMO), "offers")
        self.assertEqual(ed.kind_of(WEATHER), "weather")
        self.assertEqual(ed.city_of("weather in Coimbatore to a@b.com"), "Coimbatore")

    def test_email_request_designs_an_email_agent(self):
        blueprint = ab.design(PROMO)
        self.assertEqual(blueprint["template"], "email_report")
        self.assertEqual(blueprint["settings"]["recipients"], ["webworklancer@gmail.com"])
        self.assertEqual(blueprint["schedule"]["kind"], "daily")
        self.assertFalse(blueprint["preview"])
        self.assertEqual(ab.design("Monitor https://aadhi.io every hour and alert us")["template"], "web_monitor")

    def test_weather_content_uses_live_data(self):
        content = ed.compose(WEATHER, request=fake_weather)
        self.assertIn("Chennai", content["subject"])
        self.assertEqual(len(content["table"]), 3)
        self.assertIn("31.2°C", content["paragraphs"][1])

    def test_planner_routes_email_requests_to_one_sending_step(self):
        plan = orchestrator.plan(WEATHER, [{"id": "155", "name": "Notification Management Agent"}, {"id": "3", "name": "Business"}])
        self.assertEqual([s["agent_id"] for s in plan["steps"]], ["155"])


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"AADHI_DB_PATH": self.dir.name + "/t.db", "AADHI_SMTP_HOST": "smtp.example.test", "AADHI_EMAIL_VERIFICATION": "off"})
        self.env.start()
        self.sent = []
        self.smtp = patch("services.core.mailer._deliver", side_effect=lambda to, subject, text, markup: self.sent.append((to, subject, text, markup)))
        self.smtp.start()

    def tearDown(self):
        self.smtp.stop()
        self.env.stop()
        self.dir.cleanup()

    def finished(self, client, base, run, headers):
        import time
        for _ in range(100):
            if run["status"] != "running":
                return run
            time.sleep(0.05)
            run = client.get(f"{base}/runs/{run['id']}", headers=headers).json()
        self.fail("run did not finish")

    def account(self, client, name):
        creds = {"email": f"{name}@example.test", "password": "long-password-" + name}
        tenant = client.post("/api/register", json={**creds, "tenant_name": name}).json()["tenant_id"]
        token = client.post("/api/login", json=creds).json()["access_token"]
        return tenant, {"Authorization": "Bearer " + token}

    def test_email_agent_sends_on_deploy_and_run_now(self):
        with TestClient(app) as client, patch("services.core.email_delivery.written",
                                              side_effect=lambda text, kind, data=None, model_call=None: {**json.loads(fake_model([])), "source": "Aadhi AI"}):
            tenant, owner = self.account(client, "promo")
            base = f"/api/tenants/{tenant}/custom-agents"
            agent = client.post(base, json={"purpose": PROMO}, headers=owner).json()
            self.assertEqual(agent["template"], "email_report")
            self.assertEqual(agent["first_run"]["status"], "running")  # the page follows it
            self.assertEqual(self.finished(client, base, agent["first_run"], owner)["status"], "completed")  # "send a test email now"
            self.assertEqual([s[0] for s in self.sent], ["webworklancer@gmail.com"])
            self.assertIn("Headphones", self.sent[0][3])
            run = self.finished(client, base, client.post(f"{base}/{agent['id']}/runs", headers=owner).json(), owner)
            self.assertEqual(run["status"], "completed")
            self.assertEqual(run["items"][0]["outcome"]["status"], "Sent")
            self.assertIn("webworklancer@gmail.com", run["summary"])
            self.assertEqual(len(self.sent), 2)
            # A failing mail server is reported, not hidden.
            with patch("services.core.mailer._deliver", side_effect=OSError("refused")):
                failed = self.finished(client, base, client.post(f"{base}/{agent['id']}/runs", headers=owner).json(), owner)
            self.assertEqual(failed["status"], "failed")
            self.assertEqual(failed["items"][0]["outcome"]["status"], "Not sent")

    def test_old_draft_only_agents_now_send(self):
        with TestClient(app) as client, patch("services.core.email_delivery.written", side_effect=ValueError("no model")):
            tenant, owner = self.account(client, "old")
            base = f"/api/tenants/{tenant}/custom-agents"
            agent = client.post(base, json={"purpose": "Summarise competitor news from industry blogs each week"}, headers=owner).json()
            with connection() as db:  # an email agent saved before email agents existed
                db.execute("UPDATE custom_agents SET purpose=? WHERE id=?", ("Send daily offers to buyer@example.com", agent["id"]))
            run = self.finished(client, base, client.post(f"{base}/{agent['id']}/runs", headers=owner).json(), owner)
            self.assertEqual(run["status"], "completed")
            self.assertEqual(self.sent[0][0], "buyer@example.com")
            self.assertEqual(client.get(f"{base}/{agent['id']}", headers=owner).json()["template"], "email_report")
            # One saved as a website monitor because of the address's domain is upgraded too.
            monitor = client.post(base, json={"purpose": "Monitor https://aadhi.io every hour and alert us"}, headers=owner).json()
            with connection() as db:
                db.execute("UPDATE custom_agents SET purpose=? WHERE id=?", ("send daily promotion emails with offers - shop@example.com", monitor["id"]))
            again = self.finished(client, base, client.post(f"{base}/{monitor['id']}/runs", headers=owner).json(), owner)
            self.assertEqual(again["status"], "completed")
            self.assertEqual(self.sent[-1][0], "shop@example.com")

    def test_task_step_sends_once_per_run(self):
        with TestClient(app) as client, patch("services.core.connector_http.request", side_effect=fake_weather):
            tenant, _ = self.account(client, "tasks")
            from services.core.erp_agent import current_tenant
            scope = current_tenant.set(tenant)
            run = ed.current_run.set({"run": "run-1", "uid": None, "job": WEATHER})
            try:
                first = runtime.expert({"name": "Business Agent"}, "Prepare the daily weather report")
                again = runtime.expert({"name": "Notification Management Agent"}, WEATHER)
            finally:
                ed.current_run.reset(run)
                current_tenant.reset(scope)
            self.assertIn("Email sent", first["output"])
            self.assertIn("Already sent", again["output"])
            self.assertEqual(len(self.sent), 1)
            self.assertEqual(self.sent[0][0], "mechvignesh65@gmail.com")
            self.assertIn("Chennai", self.sent[0][1])
