import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core.main import app


class AgentTowerTests(unittest.TestCase):
    def test_tower_reports_plans_and_installs(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AADHI_DB_PATH": directory + "/t.db"}), TestClient(app) as client:
            creds = {"email": "o@example.test", "password": "long-password-owner"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            auth = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            base = f"/api/tenants/{tenant}"
            self.assertEqual(client.get(base + "/agent-tower").status_code, 401)
            empty = client.get(base + "/agent-tower", headers=auth).json()
            self.assertTrue(all(a["executable"] for a in empty["agents"]))
            self.assertEqual(empty["totals"]["awaiting_approval"], 0)
            job = client.post(base + "/jobs", json={"description": "Build a stock tracker"}, headers=auth).json()["id"]
            client.post(f"{base}/jobs/{job}/plans", json={"agent_id": "4"}, headers=auth)
            client.post(base + "/marketplace/installs/erp-operations", headers=auth)
            tower = client.get(base + "/agent-tower", headers=auth).json()
            agents = {a["id"]: a for a in tower["agents"]}
            self.assertEqual(agents["4"]["awaiting_approval"], 1)
            self.assertEqual(agents["4"]["health"], "needs_approval")
            self.assertEqual(tower["agents"][0]["id"], "4")  # needs approval sorts first
            self.assertTrue(agents["27"]["package"]["installed"])
            self.assertEqual(tower["totals"]["awaiting_approval"], 1)
