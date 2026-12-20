import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import ai_plans
from services.core.main import app


class AiSettingsTests(unittest.TestCase):
    def test_model_choice_follows_plan_and_privacy(self):
        env = {"AADHI_DB_PATH": "", "AADHI_PREMIUM_MODEL": "premium",
               "AADHI_AI_ROUTES": '{"premium": {"provider": "anthropic", "model": "claude-sonnet-5-5", "key_env": "AADHI_ANTHROPIC_API_KEY"}}',
               "AADHI_ANTHROPIC_API_KEY": "test"}
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {**env, "AADHI_DB_PATH": directory + "/t.db"}), TestClient(app) as client:
            creds = {"email": "o@example.test", "password": "long-password-owner"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            headers = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            url = f"/api/tenants/{tenant}/ai-plan"
            data = client.get(url, headers=headers).json()
            self.assertEqual([m["id"] for m in data["modes"]], ["auto", "aadhi", "claude", "openai", "deepseek", "ollama_cloud", "local"])
            self.assertEqual(data["settings"]["effective_mode"], "auto")
            self.assertTrue(next(m for m in data["modes"] if m["id"] == "claude")["ready"])
            # Claude is a Pro choice.
            self.assertEqual(client.put(url + "/settings", json={"mode": "claude"}, headers=headers).status_code, 422)
            self.assertEqual(client.put(url + "/settings", json={"mode": "aadhi"}, headers=headers).json()["effective_mode"], "aadhi")
            ai_plans.set_plan(tenant, "pro")
            self.assertEqual(client.put(url + "/settings", json={"mode": "claude"}, headers=headers).json()["effective_mode"], "claude")
            token = ai_plans.use_tenant(tenant)
            try:
                self.assertEqual(ai_plans.model_for("local-default"), "premium")
                # Turning cloud models off keeps every agent on the local model.
                self.assertEqual(client.put(url + "/settings", json={"mode": "local", "allow_cloud": False}, headers=headers).json()["effective_mode"], "local")
                self.assertEqual(ai_plans.model_for("local-default"), "local-default")
                self.assertEqual(ai_plans.mode_of(), "local")
            finally:
                ai_plans._tenant.reset(token)
            self.assertEqual(client.put(url + "/settings", json={"mode": "openai"}, headers=headers).status_code, 422)


if __name__ == "__main__":
    unittest.main()
