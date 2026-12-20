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


def fake_world(method, url, **_):
    """Open-Meteo, Frankfurter, Google News and two websites (one up, one down)."""
    if "open-meteo" in url:
        return fake_weather(method, url)
    if "frankfurter" in url:
        body = {"rates": {"2026-12-18": {"USD": 1.05, "INR": 89.0, "GBP": 0.83, "AED": 3.86},
                          "2026-12-19": {"USD": 1.05, "INR": 89.1, "GBP": 0.83, "AED": 3.86}}}
        return 200, {}, json.dumps(body).encode()
    if "news.google.com" in url:
        rss = ("<rss><channel><item><title>Chip makers rally - Mint</title><source>Mint</source>"
               "<pubDate>Sun, 20 Dec 2026 04:00:00 GMT</pubDate><link>https://example.com/a</link></item>"
               "<item><title>New AI laptops launch</title><source>ET</source><pubDate>Sun, 20 Dec 2026 03:00:00 GMT</pubDate>"
               "<link>https://example.com/b</link></item></channel></rss>")
        return 200, {}, rss.encode()
    if "down.example.com" in url:
        return 503, {}, b"<title>Unavailable</title>"
    return 200, {}, b"<title>Aadhi</title><body>Aadhi platform</body>"


class LiveSourceTests(unittest.TestCase):
    """Any request that needs live data gets live data, in email agents, custom agents and tasks alike."""

    def test_kinds(self):
        from services.core import live_sources as ls
        self.assertEqual(ls.kind("Send USD to INR exchange rate to a@b.com every day"), "fx")
        self.assertEqual(ls.kind("check the USD and AED rates against INR"), "fx")
        self.assertEqual(ls.kind("Notify a@b.com when aadhi.online is down"), "website")
        self.assertEqual(ls.kind("Share top tech news headlines with a@b.com"), "news")
        self.assertIsNone(ls.kind("Send happy birthday wishes to a@b.com"))
        self.assertTrue(ls.conditional("Check https://aadhi.online every hour and email ops@acme.com if it is down"))
        self.assertFalse(ls.conditional("Send the weather to a@b.com every morning"))
        self.assertEqual(ls.news_topic("Share top tech news headlines with a@b.com every morning"), "tech")

    def test_email_me_goes_to_the_person_asking(self):
        self.assertTrue(ed.wants_self("Email me the weather in Mumbai every morning"))
        self.assertTrue(ed.wants_self("send me the daily sales news by email"))
        self.assertFalse(ed.wants_self("Every hour check aadhi.online and alert me if anything is wrong"))
        self.assertEqual(ab.design("Email me the weather in Mumbai every morning")["template"], "email_report")
        plan = orchestrator.plan("Email me the weather in Mumbai every morning", {})
        self.assertEqual(plan["steps"][0]["agent_id"], orchestrator.EMAIL_AGENT)

    def test_live_content_never_comes_from_the_model(self):
        def model(_):
            raise AssertionError("live data must not be written by a model")
        with patch("services.core.connector_http.request", side_effect=fake_world):
            fx = ed.compose("Send USD and GBP to INR exchange rates to a@b.com", model_call=model)
            self.assertEqual(fx["source"], "ECB reference rates (Frankfurter)")
            self.assertEqual({r["Currency"] for r in fx["table"]}, {"USD", "GBP"})
            news = ed.compose("Share top tech news headlines with a@b.com every morning", model_call=model)
            self.assertEqual(news["table"][0]["Headline"], "Chip makers rally")
            site = ed.compose("Check https://down.example.com and https://ok.example.com hourly, email a@b.com if down", model_call=model)
            self.assertTrue(site["alert"])
            self.assertIn("1 of 2", site["subject"])

    def test_model_is_told_not_to_invent_figures(self):
        seen = []
        def model(messages):
            seen.append(messages[0]["content"])
            return json.dumps({"subject": "Gold", "title": "Gold", "paragraphs": ["Live figures were not available today."]})
        ed.compose("Send the gold rate to a@b.com daily", model_call=model)
        self.assertIn("Never invent live figures", seen[0])


class LiveAgentApiTests(ApiTests):
    def test_email_me_agent_sends_to_the_owner(self):
        with TestClient(app) as client, patch("services.core.connector_http.request", side_effect=fake_world):
            tenant, owner = self.account(client, "selfmail")
            base = f"/api/tenants/{tenant}/custom-agents"
            agent = client.post(base, json={"purpose": "Email me the weather in Chennai every morning"}, headers=owner).json()
            self.assertEqual(agent["template"], "email_report")
            self.assertEqual(agent["blueprint"]["settings"]["recipients"], ["selfmail@example.test"])
            run = self.finished(client, base, client.post(f"{base}/{agent['id']}/runs", headers=owner).json(), owner)
            self.assertEqual(run["status"], "completed")
            self.assertEqual(self.sent[0][0], "selfmail@example.test")

    def test_conditional_alert_only_sends_when_something_is_wrong(self):
        with TestClient(app) as client, patch("services.core.connector_http.request", side_effect=fake_world):
            tenant, owner = self.account(client, "alerts")
            base = f"/api/tenants/{tenant}/custom-agents"
            quiet = client.post(base, json={"purpose": "Check https://ok.example.com every hour and email ops@example.com if it is down"}, headers=owner).json()
            run = self.finished(client, base, client.post(f"{base}/{quiet['id']}/runs", headers=owner).json(), owner)
            self.assertEqual(run["status"], "no_action")
            self.assertIn("Nothing to report", run["summary"])
            self.assertEqual(self.sent, [])
            loud = client.post(base, json={"purpose": "Check https://down.example.com every hour and email ops@example.com if it is down"}, headers=owner).json()
            run = self.finished(client, base, client.post(f"{base}/{loud['id']}/runs", headers=owner).json(), owner)
            self.assertEqual(run["status"], "completed")
            self.assertIn("Website alert", self.sent[0][1])

    def test_custom_agent_and_task_return_live_data_not_a_how_to(self):
        with TestClient(app) as client, patch("services.core.connector_http.request", side_effect=fake_world):
            tenant, owner = self.account(client, "custom")
            base = f"/api/tenants/{tenant}/custom-agents"
            agent = client.post(base, json={"purpose": "Every morning collect the top tech news headlines for the leadership team"}, headers=owner).json()
            self.assertEqual(agent["template"], "custom")
            run = client.post(f"{base}/{agent['id']}/runs", headers=owner).json()
            self.assertEqual(run["status"], "completed")
            self.assertIn("Chip makers rally", run["items"][0]["draft"])
            from services.core.erp_agent import current_tenant
            scope = current_tenant.set(tenant)
            try:
                result = runtime.expert({"name": "Business Agent"}, "daily weather data for Chennai")
            finally:
                current_tenant.reset(scope)
            self.assertIn("Weather for Chennai", result["output"])
            self.assertIn("| Date |", result["output"])
            self.assertNotIn("Next steps", result["output"])


class ProviderTests(unittest.TestCase):
    def test_moved_rate_service_is_followed(self):
        from services.core import agent_live
        calls = []
        def moved(method, url, **_):
            calls.append(url)
            if "old.example" not in url and len(calls) == 1:
                return 301, {"location": "https://old.example/v1/rates"}, b""
            return 200, {}, json.dumps({"rates": {"2026-12-18": {"USD": 1.05, "INR": 89.0}, "2026-12-19": {"USD": 1.05, "INR": 89.2}}}).encode()
        summary, items, _ = agent_live.fx_watch_run({"base": "INR", "currencies": ["USD"]}, __import__("datetime").date(2026, 12, 20), moved)
        self.assertEqual(len(items), 1, summary)
        self.assertIn("base=EUR&symbols=USD,INR", calls[0])
        self.assertEqual(calls[1], "https://old.example/v1/rates")

    def test_weather_picks_the_city_not_a_namesake(self):
        def geo(method, url, **_):
            if "geocoding" in url:
                self.assertIn("name=Bengaluru", url)
                return 200, {}, json.dumps({"results": [
                    {"name": "Bangalore Town", "feature_code": "PPL", "population": 0, "latitude": 1, "longitude": 1},
                    {"name": "Bengaluru", "admin1": "Karnataka", "country": "India", "feature_code": "PPLA", "population": 8443675, "latitude": 12.97, "longitude": 77.59}]}).encode()
            return fake_weather(method, url)
        self.assertEqual(ed.weather("weather in Bangalore", request=geo)["city"], "Bengaluru")


class PegTests(unittest.TestCase):
    def test_dollar_pegged_currencies_are_included(self):
        from datetime import date
        from services.core import agent_live
        seen = []
        def rates(method, url, **_):
            seen.append(url)
            return 200, {}, json.dumps({"rates": {"2026-12-18": {"USD": 1.07, "INR": 98.8}, "2026-12-19": {"USD": 1.07, "INR": 98.8}}}).encode()
        summary, items, _ = agent_live.fx_watch_run({"base": "INR", "currencies": ["USD", "AED", "KWD"]}, date(2026, 12, 20), rates)
        self.assertNotIn("AED", seen[0])
        aed = next(i for i in items if i["id"] == "FX-AEDINR")
        self.assertAlmostEqual(aed["rate"], 98.8 / 1.07 / 3.6725, places=3)
        self.assertIn("peg", aed["source"])
        self.assertIn("No reference rate is published for KWD", summary)

    def test_email_says_which_rates_come_from_a_peg(self):
        def rates(method, url, **_):
            return 200, {}, json.dumps({"rates": {"2026-12-18": {"USD": 1.07, "INR": 98.8}, "2026-12-19": {"USD": 1.07, "INR": 98.8}}}).encode()
        content = ed.compose("Send USD and AED to INR exchange rates to a@b.com", request=rates)
        self.assertIn("AED is worked out from its official US dollar peg (3.6725 per USD)", " ".join(content["paragraphs"]))
        self.assertEqual(content["source"], "ECB reference rates (Frankfurter), with dollar pegs")


class EndToEndRegressionTests(unittest.TestCase):
    def test_news_topic_is_what_the_news_is_about(self):
        from services.core import live_sources as ls
        self.assertEqual(ls.news_topic("Every morning collect the top tech news headlines for the leadership team"), "tech")
        self.assertEqual(ls.news_topic("news about electric vehicles daily"), "electric vehicles")

    def test_a_mention_of_currency_is_not_an_exchange_rate_request(self):
        from services.core import live_sources as ls
        self.assertIsNone(ls.kind("Analyse competitor prices and currency impact for imported electronics"))
        self.assertEqual(ls.kind("Send the dollar to rupee and USD to INR exchange rate daily"), "fx")

    def test_a_step_of_a_larger_plan_is_not_replaced_by_live_data(self):
        from services.core.erp_agent import current_tenant
        run = ed.current_run.set({"run": "r", "uid": None, "job": "Prepare a competitive pricing checklist for an online electronics store"})
        scope = current_tenant.set("t")
        try:
            with patch("services.core.runtime.generate", return_value="## Checklist\n1. Compare prices"), \
                    patch("services.core.connector_http.request", side_effect=AssertionError("no live call")):
                result = runtime.expert({"name": "Pricing Agent"}, "Review the weather of competitor pricing and currency news for the store")
        finally:
            current_tenant.reset(scope)
            ed.current_run.reset(run)
        self.assertEqual(result["output"], "## Checklist\n1. Compare prices")

    def test_offers_feature_the_real_catalogue_and_retry_the_model_once(self):
        calls = []
        def model(messages):
            calls.append(json.loads(messages[1]["content"]).get("records"))
            if len(calls) == 1:
                raise TimeoutError("slow")
            return json.dumps({"subject": "Today's picks", "title": "Today's picks", "paragraphs": ["Bearings at 120."]})
        with patch("services.core.live_sources.catalogue", return_value=[{"Product": "Ball bearing", "Price": "120"}]):
            content = ed.compose("Send daily promotion emails with offers to a@b.com", model_call=model, uid="u", tenant="t")
        self.assertEqual(content["subject"], "Today's picks")
        self.assertEqual(calls[1], [{"Product": "Ball bearing", "Price": "120"}])
