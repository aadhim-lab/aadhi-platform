"""Demo agents: Aadhi's own agents on public sources. The sources are faked in the shape they really answer."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import agent_builder as ab, agent_samples as samples, connector_http, runtime
from services.core.main import app

NOW = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)
SEEN = []


def answer(url):
    if "bugzilla.mozilla.org" in url:
        return {"bugs": [
            {"id": 3, "summary": "Typing is slow", "status": "NEW", "severity": "S3", "component": "Tabs", "creation_time": "2026-12-24T08:00:00Z"},
            {"id": 2, "summary": "Crash | on start", "status": "NEW", "severity": "S1", "component": "General", "creation_time": "2026-12-24T01:00:00Z"}]}
    if "api.worldbank.org" in url:
        codes = url.split("/country/")[1].split("/")[0].split(";")
        return [{"page": 1}, [{"country": {"id": c}, "date": str(y), "value": None if y == 2025 else float(y - 2000 + n)}
                              for n, c in enumerate(codes) for y in range(2025, 2009, -1)]]
    if "api.fda.gov" in url:
        return {"results": [
            {"recall_number": "F-0002-2027", "classification": "Class II", "recalling_firm": "B Foods", "product_description": "Bread [loaf]", "reason_for_recall": "Milk", "report_date": "20261223"},
            {"recall_number": "F-0001-2027", "classification": "Class I", "recalling_firm": "A | Foods", "product_description": "Cheese", "reason_for_recall": "Listeria", "report_date": "20261223"}]}
    if "earthquake.usgs.gov" in url:
        return {"features": [{"id": f"us{n}", "properties": {"mag": m, "place": f"place {n}", "time": 1798077851887}, "geometry": {"coordinates": [1, 2, 10.4]}}
                             for n, m in enumerate((4.5, 6.1, 5.0))]}
    if "frankfurter" in url:
        return {"rates": {"2026-12-22": {"USD": 1.05, "GBP": .83, "INR": 90.0}, "2026-12-23": {"USD": 1.04, "GBP": .83, "INR": 90.1}}}
    return None


def fake_request(method, url, headers=None, **_):
    SEEN.append(url)
    connector_http.validate_url(url)
    data = answer(url)
    return (200, {}, json.dumps(data).encode()) if data is not None else (200, {}, b"<title>Site</title>Hello")


class SampleTests(unittest.TestCase):
    def setUp(self):
        samples._cache.clear()
        SEEN.clear()

    def run_one(self, id, **options):
        return samples.run({"id": id, "options": options}, samples.BY_ID[id]["text"], False, fake_request, NOW)

    def test_every_demo_uses_an_agent_of_the_platform(self):
        library = {int(k): a["name"] for k, a in runtime._catalogue().items()}
        for s in samples.SAMPLES:
            blueprint = ab.design(s["text"], {"id": s["id"]})
            self.assertEqual(blueprint["template"], s["template"], s["id"])
            self.assertEqual(blueprint["name"], s["agent"])
            self.assertEqual((blueprint["mode"], blueprint["needs_details"]), ("live", False), s["id"])
            self.assertIsNotNone(blueprint["schedule"], s["id"])
            self.assertTrue(s["source"]["url"].startswith("https://"))
            if s.get("library"):
                self.assertEqual(library[s["library"]], s["agent"])
            else:
                self.assertEqual(ab.TEMPLATES[s["template"]]["name"], s["agent"])
            self.assertEqual(s["id"] in samples.READERS, not s.get("live"))

    def test_results_link_to_the_original_records(self):
        summary, items, totals = self.run_one("support-tickets")
        self.assertIn("2 open, 1 past their SLA", summary)
        self.assertEqual((items[0]["id"], items[0]["url"]), ("2", "https://bugzilla.mozilla.org/show_bug.cgi?id=2"))
        _, items, _ = self.run_one("earthquakes", period="day")
        self.assertIn("| 3 | 5.20 | 5.00 | 6.1 |", items[0]["draft"])
        self.assertLess(items[0]["draft"].index("us1"), items[0]["draft"].index("us2"))
        summary, items, _ = self.run_one("product-recalls", kind="food")
        self.assertIn("1 in Class I", summary)
        self.assertLess(items[0]["draft"].index("F-0001"), items[0]["draft"].index("F-0002"))
        self.assertIn("A / Foods", items[0]["draft"])  # a pipe in the source would break the table
        summary, items, _ = self.run_one("country-compare", measure="FP.CPI.TOTL.ZG")
        self.assertIn("highest in South Africa (32.00), lowest in India (24.00)", summary)
        for id in samples.READERS:
            source = self.run_one(id)[2]["sources"][0]
            self.assertTrue(source["url"].startswith("https://") and source["data_url"].startswith("https://") and source["read_at"], id)

    def test_forecast_uses_the_newest_unbroken_years(self):
        summary, items, _ = self.run_one("country-forecast", country="IN", measure="FP.CPI.TOTL.ZG")
        self.assertIn("24.00 in 2024. The trend leads to 27.00 in 2027.", summary)  # 2025 is not published yet
        self.assertIn("15 years of published figures, 2010 to 2024", items[0]["draft"])

    def test_a_silent_source_never_gets_made_up_records(self):
        for reply in ((503, {}, b""), (429, {}, b""), (200, {}, b"<html>"), (200, {}, b"{}"), (200, {}, b"[]")):
            for id in samples.READERS:
                summary, items, totals = samples.run({"id": id}, "x", False, lambda *a, **k: reply)
                self.assertEqual(items, [])
                self.assertIn("Nothing was produced", summary)
                self.assertTrue(totals["error"])

    def test_choices_outside_the_list_are_refused(self):
        for bad in ({"id": "nope"}, {"id": "earthquakes", "options": {"period": "../x"}}, {"id": "earthquakes", "options": {"url": "https://x"}}, None):
            with self.assertRaises(ValueError):
                samples.validate(bad)

    def test_the_brief_is_extra_and_only_from_the_records(self):
        prompts = []
        def model(messages):
            prompts.append(messages)
            return "<think>x</think>Mostly allergens."
        _, items, _ = samples.run({"id": "product-recalls"}, "list recalls", model, fake_request, NOW)
        self.assertEqual([i["id"] for i in items], ["BRIEF", "RESULT-1"])
        self.assertEqual(items[0]["draft"], "Mostly allergens.")
        self.assertIn("F-0001-2027", prompts[0][1]["content"])
        def broken(messages):
            raise TimeoutError
        self.assertEqual([i["id"] for i in samples.run({"id": "product-recalls"}, "list recalls", broken, fake_request, NOW)[1]], ["RESULT-1"])


class SampleApiTests(unittest.TestCase):
    def test_try_then_make_your_own(self):
        samples._cache.clear()
        SEEN.clear()
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"AADHI_DB_PATH": folder + "/t.db"}), \
                patch.object(connector_http, "request", fake_request), TestClient(app) as client:
            creds = {"email": "demo@example.test", "password": "long-password-demo"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            h = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            base = f"/api/tenants/{tenant}"
            self.assertEqual(client.get("/demo-agents").status_code, 200)
            for sample in client.get("/api/agent-samples").json():
                run = client.post(base + "/agent-samples/try", json={"id": sample["id"]}, headers=h)
                self.assertEqual(run.status_code, 200, run.text)
                self.assertEqual(run.json()["status"], "completed", run.text)
                self.assertTrue(run.json()["items"])
            self.assertEqual(client.get(base + "/custom-agents", headers=h).json(), [])  # trying saves nothing
            read = len(SEEN)
            client.post(base + "/agent-samples/try", json={"id": "earthquakes"}, headers=h)
            self.assertEqual(len(SEEN), read)  # shared for ten minutes
            self.assertEqual(client.post(base + "/agent-samples/try", json={"id": "earthquakes"}).status_code, 401)
            self.assertEqual(client.post(base + "/agent-samples/try", json={"id": "nope"}, headers=h).status_code, 422)

            sample = {"id": "country-forecast", "options": {"country": "AE"}}
            text = "Every Monday at 8 am, email-free check of where the figures lead"
            design = client.post("/api/agent-builder/design", json={"purpose": text, "sample": sample}, headers=h).json()
            self.assertEqual(design["settings"]["sample"]["options"], {"country": "AE", "measure": "FP.CPI.TOTL.ZG"})
            agent = client.post(base + "/custom-agents", json={"purpose": text, "name": "Mine", "schedule": design["schedule"], "settings": design["settings"]}, headers=h)
            self.assertEqual(agent.status_code, 201, agent.text)
            agent = agent.json()
            self.assertEqual(agent["schedule_label"], "Every Monday at 8:00 AM IST")
            run = client.post(f"{base}/custom-agents/{agent['id']}/runs", headers=h).json()
            self.assertEqual(run["status"], "completed", run)
            self.assertIn("United Arab Emirates", run["summary"])
            refused = client.patch(f"{base}/custom-agents/{agent['id']}", json={"settings": {"app": {"connector_id": None}}}, headers=h)
            self.assertEqual(refused.status_code, 422)
            triage = client.post(base + "/custom-agents", json={"purpose": samples.BY_ID["support-tickets"]["text"], "settings": {"sample": {"id": "support-tickets"}}}, headers=h).json()
            run = client.post(f"{base}/custom-agents/{triage['id']}/runs", headers=h).json()
            self.assertEqual(run["status"], "completed")
            self.assertTrue(all(i["url"].startswith("https://bugzilla") for i in run["items"] if i["id"] != "ADVICE"))


if __name__ == "__main__":
    unittest.main()
