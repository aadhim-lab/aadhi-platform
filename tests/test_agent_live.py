import json
import os
import tempfile
import unittest
from datetime import date
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import agent_builder as ab, agent_live
from services.core.main import app

PAGES = {"https://shop.example.com/": b"<html><head><title>Shop</title></head><body>Welcome to Aadhi Shop</body></html>"}


def fake_request(method, url, headers=None, timeout=None, **_):
    if url.startswith(agent_live.FX_API):
        return 200, {}, json.dumps({"rates": {"2026-12-17": {"USD": 1.05, "INR": 90.0}, "2026-12-18": {"USD": 1.04, "INR": 90.1}}}).encode()
    if url in PAGES:
        return 200, {}, PAGES[url]
    if "down" in url:
        raise OSError("connection refused")
    return 503, {}, b"<title>Maintenance</title>"


class LiveAgentTests(unittest.TestCase):
    def test_requests_become_live_agents_with_settings(self):
        monitor = ab.design("Every 15 minutes check shop.example.com and down.example.com answer within 2 seconds and still show the word Aadhi")
        self.assertEqual((monitor["template"], monitor["mode"]), ("web_monitor", "live"))
        self.assertEqual(monitor["settings"], {"urls": ["https://shop.example.com", "https://down.example.com"], "must_contain": "Aadhi", "slow_ms": 2000})
        self.assertEqual(monitor["schedule"], {"kind": "interval", "minutes": 15})
        self.assertEqual(monitor["schedule_label"], "Every 15 minutes")
        fx = ab.design("Every weekday at 10 am check the USD and AED rates against INR and alert me on a move above 1%")
        self.assertEqual(fx["template"], "fx_watch")
        self.assertEqual(fx["settings"], {"base": "INR", "currencies": ["USD", "AED"], "threshold_percent": 1.0})
        self.assertEqual(fx["schedule_label"], "Every weekday at 10:00 AM IST")
        bills = ab.design(ab.EXAMPLES[0]["text"])
        self.assertEqual(bills["mode"], "sandbox")
        self.assertEqual([r["key"] for r in bills["requirements"]], ["bills", "payments", "email"])

    def test_monitor_checks_status_text_and_changes(self):
        settings = {"urls": ["https://shop.example.com/", "https://down.example.com/", "https://maint.example.com/"], "must_contain": "Aadhi", "slow_ms": 3000}
        summary, items, totals = agent_live.web_monitor_run(settings, date(2026, 12, 19), None, fake_request)
        by = {i["title"]: i for i in items}
        self.assertEqual(by["https://shop.example.com/"]["recommendation"], "info")
        self.assertIn("Shows “Aadhi”", by["https://shop.example.com/"]["checks"])
        self.assertTrue(by["https://down.example.com/"]["reasons"][0].startswith("Unreachable"))
        self.assertIn("Answered with HTTP 503", by["https://maint.example.com/"]["reasons"])
        self.assertIn("2 need attention", summary)
        PAGES["https://shop.example.com/"] = PAGES["https://shop.example.com/"].replace(b"Welcome", b"Closed")
        try:
            _, items, _ = agent_live.web_monitor_run(settings, date(2026, 12, 19), totals["fingerprints"], fake_request)
        finally:
            PAGES["https://shop.example.com/"] = PAGES["https://shop.example.com/"].replace(b"Closed", b"Welcome")
        self.assertIn("Page content changed since the last run", items[0]["reasons"])

    def test_fx_flags_moves_over_threshold(self):
        _, items, totals = agent_live.fx_watch_run({"base": "INR", "currencies": ["USD", "EUR"], "threshold_percent": 0.5}, date(2026, 12, 19), fake_request)
        by = {i["id"]: i for i in items}
        self.assertEqual(by["FX-USDINR"]["recommendation"], "act")  # 85.71 -> 86.63, about +1.07%
        self.assertEqual(by["FX-EURINR"]["recommendation"], "info")  # 90.0 -> 90.1, +0.11%
        self.assertEqual(totals["moved"], 1)

    def test_deploy_run_and_alert_with_connection_checklist(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AADHI_DB_PATH": directory + "/t.db"}), TestClient(app) as client, \
                patch.object(agent_live.connector_http, "request", fake_request):
            creds = {"email": "owner@example.test", "password": "long-password-owner"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            headers = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            base = f"/api/tenants/{tenant}/custom-agents"
            agent = client.post(base, json={"purpose": "Every hour check shop.example.com and down.example.com are up"}, headers=headers).json()
            self.assertEqual(agent["template"], "web_monitor")
            run = client.post(f"{base}/{agent['id']}/runs", headers=headers).json()
            self.assertEqual(run["status"], "awaiting_approval")
            down = [i["id"] for i in run["items"] if i["recommendation"] == "act"]
            decided = client.post(f"{base}/runs/{run['id']}/decision", json={"approve": down}, headers=headers).json()
            self.assertEqual(decided["status"], "completed")
            self.assertTrue(all(i["outcome"]["confirmation"].startswith("ALR-") for i in decided["items"] if i["id"] in down))
            notes = client.get(f"/api/tenants/{tenant}/notifications", headers=headers).json()["items"]
            self.assertTrue(any("down.example.com" in n["title"] for n in notes))
            # Settings are validated.
            bad = client.patch(f"{base}/{agent['id']}", json={"settings": {"urls": ["not an address"]}}, headers=headers)
            self.assertEqual(bad.status_code, 422)
            ok = client.patch(f"{base}/{agent['id']}", json={"settings": {"urls": ["https://shop.example.com/"], "slow_ms": 1500}}, headers=headers)
            self.assertEqual(ok.status_code, 200, ok.text)

            bills = client.post(base, json={"purpose": ab.EXAMPLES[0]["text"]}, headers=headers).json()
            needs = {n["key"]: n for n in bills["connections"]}
            self.assertFalse(needs["payments"]["ready"])
            self.assertEqual(needs["payments"]["connect"], "rest_razorpayx")
            client.post(f"/api/tenants/{tenant}/connectors", json={"template": "sample_erp"}, headers=headers)
            needs = {n["key"]: n for n in client.get(f"{base}/{bills['id']}", headers=headers).json()["connections"]}
            self.assertTrue(needs["bills"]["ready"])


if __name__ == "__main__":
    unittest.main()
