import json
import os
import tempfile
import unittest
from datetime import date
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import runtime
from services.core.erp_agent import analyse, narrative, validate_dataset
from services.core.erp_sample import sample_dataset
from services.core.main import app


class ErpAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.data = validate_dataset(sample_dataset(date(2026, 12, 18)))
        self.review = analyse(self.data, "What needs attention?")

    def test_three_way_match_flags_each_exception(self):
        exceptions = {r["invoice_number"]: r for r in self.review["invoices"] if r["status"] == "exception"}
        self.assertEqual(set(exceptions), {"SLP-0950", "CBC-7781", "NC-3320", "KL-2290"})
        self.assertIn("Duplicate of an invoice line already billed", exceptions["SLP-0950"]["issues"])
        self.assertEqual(exceptions["CBC-7781"]["amount_at_risk"], 500 * 215.0)
        self.assertEqual(exceptions["NC-3320"]["amount_at_risk"], (262.0 - 245.0) * 1500)
        self.assertEqual(self.review["kpis"]["invoice_exceptions"], 4)

    def test_purchase_orders_and_reorders(self):
        overdue = {(r["po_number"], r["line"]) for r in self.review["purchase_orders"] if r["status"] == "overdue"}
        self.assertIn(("PO-24104", "1"), overdue)
        self.assertNotIn(("PO-24111", "1"), overdue)
        reorders = {r["sku"]: r for r in self.review["reorders"]}
        self.assertEqual(reorders["RM-PLY-005"]["quantity"], 1000)
        # Stock-out with enough incoming supply is expedited, not reordered twice.
        self.assertNotIn("RM-CST-004", reorders)
        self.assertTrue(all(a["priority"] in ("high", "medium", "low") for a in self.review["actions"]))

    def test_narrative_falls_back_to_rules(self):
        def failing(messages):
            raise OSError("model offline")
        summary = narrative(self.review, failing)
        self.assertEqual(summary["generated_by"], "rules")
        self.assertIn("₹", summary["text"])
        self.assertEqual(narrative(self.review, lambda m: "<think>x</think>Four invoices need a hold before payment run.")["generated_by"], "model")

    def test_validation_rejects_bad_references(self):
        broken = sample_dataset()
        broken["po_lines"][0]["sku"] = "UNKNOWN"
        with self.assertRaisesRegex(ValueError, "unknown SKU"):
            validate_dataset(broken)
        csv_like = sample_dataset()
        csv_like["items"][0]["on_hand"] = "4200"
        csv_like["po_lines"][0]["unit_price"] = "68.50"
        self.assertEqual(validate_dataset(csv_like)["items"][0]["on_hand"], 4200)


class ErpApiTests(unittest.TestCase):
    def test_review_run_and_requisitions(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {"AADHI_DB_PATH": directory + "/test.db", "AADHI_AI_BASE_URL": "http://127.0.0.1:9"}
            with patch.dict(os.environ, env), TestClient(app) as client:
                accounts = []
                for name in ("alice", "bob"):
                    credentials = {"email": name + "@example.test", "password": "long-password-" + name}
                    tenant = client.post("/api/register", json={**credentials, "tenant_name": name}).json()["tenant_id"]
                    token = client.post("/api/login", json=credentials).json()["access_token"]
                    accounts.append((tenant, {"Authorization": "Bearer " + token}))
                (tenant, a), (other, b) = accounts
                base = f"/api/tenants/{tenant}"
                dataset = client.post(base + "/erp/datasets/sample", headers=a)
                self.assertEqual(dataset.status_code, 201)
                dataset = dataset.json()
                self.assertEqual(dataset["summary"]["vendors"], 8)
                self.assertEqual(client.get(base + "/erp/datasets", headers=b).status_code, 403)
                self.assertEqual(client.get(f"/api/tenants/{other}/erp/datasets/{dataset['id']}", headers=b).status_code, 404)

                task = json.dumps({"dataset_id": dataset["id"], "digest": dataset["digest"], "question": "What should I act on this week?"})
                # Another tenant cannot plan against this tenant's dataset.
                foreign = client.post(f"/api/tenants/{other}/jobs", json={"description": task}, headers=b).json()["id"]
                self.assertEqual(client.post(f"/api/tenants/{other}/jobs/{foreign}/plans", json={"agent_id": "27"}, headers=b).status_code, 422)

                job = client.post(base + "/jobs", json={"description": task}, headers=a).json()["id"]
                plan = client.post(f"{base}/jobs/{job}/plans", json={"agent_id": "27"}, headers=a)
                self.assertEqual(plan.status_code, 201)
                plan = plan.json()
                self.assertEqual(client.post(f"{base}/plans/{plan['id']}/review", json={"decision": "approved"}, headers=a).status_code, 200)
                run = client.post(f"{base}/plans/{plan['id']}/execute", headers=a).json()
                self.assertTrue(runtime.run_once())
                result = client.get(f"{base}/runs/{run['id']}", headers=a).json()
                self.assertEqual(result["status"], "succeeded")
                review = result["results"][0]
                self.assertEqual(review["scope"], "erp_operations_review")
                self.assertEqual(review["summary"]["generated_by"], "rules")
                self.assertEqual(client.get(f"/api/tenants/{other}/runs/{run['id']}", headers=b).status_code, 404)

                sku = review["reorders"][0]["sku"]
                url = f"{base}/erp/runs/{run['id']}/requisitions"
                self.assertEqual(client.post(url, json={"skus": ["NOT-RECOMMENDED"]}, headers=a).status_code, 422)
                created = client.post(url, json={"skus": [sku]}, headers=a)
                self.assertEqual(created.status_code, 201)
                self.assertEqual(len(created.json()["created"]), 1)
                self.assertEqual(client.post(url, json={"skus": [sku]}, headers=a).json()["created"], [])
                self.assertEqual(client.get(base + "/erp/requisitions", headers=a).json()[0]["sku"], sku)


if __name__ == "__main__":
    unittest.main()
