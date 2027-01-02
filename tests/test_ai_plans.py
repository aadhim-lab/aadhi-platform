import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import ai_plans
from services.core.main import app


class AiPlanTests(unittest.TestCase):
    def test_free_plan_upgrade_request_and_premium_routing(self):
        routes = json.dumps({"claude-pro": {"provider": "anthropic", "model": "claude-sonnet-5-5", "key_env": "TEST_CLAUDE_KEY"}})
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"AADHI_DB_PATH": d + "/t.db", "AADHI_AI_ROUTES": routes}), TestClient(app) as client:
            creds = {"email": "owner@acme.test", "password": "a-long-password-1"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            h = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            base = f"/api/tenants/{tenant}/ai-plan"
            data = client.get(base, headers=h).json()
            self.assertEqual(data["plan"], "free")
            self.assertEqual([p["id"] for p in data["plans"]], ["free", "pro", "enterprise"])
            self.assertFalse(data["premium_ready"])
            self.assertEqual(client.post(base + "/requests", json={"plan": "free"}, headers=h).status_code, 422)
            self.assertEqual(client.post(base + "/requests", json={"plan": "pro", "note": "20 users"}, headers=h).status_code, 201)
            self.assertEqual(client.get(base, headers=h).json()["requests"][0]["plan"], "pro")
            self.assertIn("Aadhi Pro requested", [n["title"] for n in client.get(f"/api/tenants/{tenant}/notifications", headers=h).json()["items"]])

            ai_plans.use_tenant(tenant)
            self.assertIsNone(ai_plans.model_for(None))  # still free
            ai_plans.set_plan(tenant, "pro")
            self.assertIsNone(ai_plans.model_for(None))  # no premium model configured
            with patch.dict(os.environ, {"AADHI_PREMIUM_MODEL": "claude-pro"}):
                self.assertIsNone(ai_plans.model_for(None))  # key missing
                with patch.dict(os.environ, {"TEST_CLAUDE_KEY": "x"}):
                    self.assertEqual(ai_plans.model_for(None), "claude-pro")
                    ai_plans.use_tenant(None)
                    self.assertEqual(ai_plans.model_for("default"), "default")


if __name__ == "__main__":
    unittest.main()
