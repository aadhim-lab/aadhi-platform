import os
import tempfile
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import agent_builder as ab, agent_sources, connectors
from services.core.main import app

TODAY = date.today()
SHEET = {"values": [["Bill No", "Vendor", "Amount (INR)", "Due Date", "Status", "Fund Account ID"],
                    ["B-1", "Metro Power", "1,84,350", (TODAY + timedelta(days=2)).isoformat(), "Open", "fa_power"],
                    ["B-2", "CityNet", "41300", (TODAY + timedelta(days=4)).strftime("%d/%m/%Y"), "Open", ""],
                    ["B-3", "Old Vendor", "9000", TODAY.isoformat(), "Paid", "fa_old"],
                    ["B-1", "Metro Power", "184350", (TODAY + timedelta(days=2)).isoformat(), "Open", "fa_power"]]}


class MappingTests(unittest.TestCase):
    def test_rows_from_sheets_lists_and_tables(self):
        rows = agent_sources.records_from({"structured": SHEET})
        bills = agent_sources.bills_from(rows, TODAY, "Bills sheet")
        self.assertEqual([b["payee"] for b in bills], ["Metro Power", "CityNet", "Metro Power"])  # paid row skipped
        self.assertEqual(bills[0]["amount"], 184350.0)
        self.assertEqual(bills[1]["due_date"], (TODAY + timedelta(days=4)).isoformat())
        self.assertEqual(bills[2]["duplicate_of"], bills[0]["id"])
        self.assertIsNone(bills[1]["fund_account_id"])
        web = {"structured": {"records": [{"Sl": "1", "Customer Name": "Asha Retail", "Email": "ap@asha.example", "Balance Due": "₹ 48,200", "Due Date": "2026-11-01"}]}}
        rows = agent_sources.receivables_from(agent_sources.records_from(web), date(2026, 12, 19))
        self.assertEqual(rows, [("1", "Asha Retail", "ap@asha.example", 48200.0, "2026-11-01", None)])


class LiveBillPayTests(unittest.TestCase):
    def test_bill_agent_reads_own_sheet_and_pays_approved_bills_through_razorpayx(self):
        calls = []
        real_call = connectors.call_tool

        def fake_call(uid, tenant, cid, tool, arguments, channel="workspace"):
            calls.append((tool, arguments))
            if tool == "read_bills":
                return {"is_error": False, "structured": SHEET, "content": []}
            if tool == "create_payout":
                return {"is_error": False, "structured": {"id": "pout_123", "status": "processing"}, "content": []}
            return real_call(uid, tenant, cid, tool, arguments, channel=channel)

        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AADHI_DB_PATH": directory + "/t.db"}), TestClient(app) as client:
            creds = {"email": "o@example.test", "password": "long-password-owner"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            headers = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            base = f"/api/tenants/{tenant}"
            sheet = client.post(base + "/connectors", json={"template": "rest_google_sheets", "name": "Bills sheet", "auth_type": "bearer", "secret": "t"}, headers=headers).json()
            tools = [t["name"] for t in client.get(f"{base}/connectors/{sheet['id']}", headers=headers).json()["tools"]]
            pay = client.post(base + "/connectors", json={"template": "rest_razorpayx", "name": "RazorpayX", "auth_type": "basic", "secret": "k:s"}, headers=headers).json()
            agent = client.post(base + "/custom-agents", json={"purpose": ab.EXAMPLES[0]["text"]}, headers=headers).json()
            url = f"{base}/custom-agents/{agent['id']}"
            read_tool = next(t for t in tools if t.startswith("read") or t.startswith("get"))
            # Payouts need the write tool switched on first.
            refused = client.patch(url, json={"settings": {"payout": {"connector_id": pay["id"], "account_number": "7878780080316316"}}}, headers=headers)
            self.assertEqual(refused.status_code, 422)
            client.put(f"{base}/connectors/{pay['id']}/tools/create_payout", json={"enabled": True}, headers=headers)
            with patch.object(connectors, "call_tool", fake_call):
                updated = client.patch(url, json={"settings": {"data_source": {"connector_id": sheet["id"], "tool": read_tool},
                                                               "payout": {"connector_id": pay["id"], "account_number": "7878780080316316"}}}, headers=headers)
                self.assertEqual(updated.status_code, 200, updated.text)
                self.assertEqual(updated.json()["blueprint"]["mode"], "live")
                calls_before = len(calls)
                with patch.object(agent_sources, "read", lambda uid, tenant, source: agent_sources.records_from({"structured": SHEET})):
                    run = client.post(url + "/runs", headers=headers).json()
                self.assertIn("Read 4 rows from Bills sheet", run["summary"])
                ready = [i for i in run["items"] if i["recommendation"] == "act"]
                self.assertEqual({i["title"] for i in ready}, {"Metro Power", "CityNet"})
                decided = client.post(f"{base}/custom-agents/runs/{run['id']}/decision", json={"approve": [i["id"] for i in ready]}, headers=headers).json()
            outcomes = {i["title"]: i["outcome"] for i in decided["items"] if i["id"] in {r["id"] for r in ready}}
            self.assertEqual(outcomes["Metro Power"]["status"], "Payout processing")
            self.assertEqual(outcomes["Metro Power"]["confirmation"], "pout_123")
            self.assertEqual(outcomes["CityNet"]["status"], "Approved, pay manually")
            payouts = [a for t, a in calls[calls_before:] if t == "create_payout"]
            self.assertEqual(len(payouts), 1)
            self.assertEqual(payouts[0]["payout"]["amount"], 18435000)
            self.assertEqual(payouts[0]["payout"]["fund_account_id"], "fa_power")
            # Autopilot stays off for live agents.
            self.assertEqual(client.patch(url, json={"settings": {"auto_approve_limit": 50000}}, headers=headers).status_code, 422)


if __name__ == "__main__":
    unittest.main()
