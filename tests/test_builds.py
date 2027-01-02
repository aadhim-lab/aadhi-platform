import os
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import artifacts
from services.core.main import app

APP = {"index.html": '<!doctype html><html><head><link rel="stylesheet" href="styles.css"></head><body><h1>Stock</h1><script src="app.js"></script></body></html>',
       "styles.css": "h1{color:#333}", "app.js": "document.title='Stock';"}


class BuildTests(unittest.TestCase):
    def wait(self, client, base, build_id, headers):
        for _ in range(100):
            result = client.get(f"{base}/builds/{build_id}", headers=headers).json()
            if result["status"] != "running":
                return result
            time.sleep(0.05)
        self.fail("build did not finish")

    def test_background_build_and_revision(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AADHI_DB_PATH": directory + "/t.db"}), TestClient(app) as client:
            ids = []
            for name in ("alice", "bob"):
                credentials = {"email": name + "@example.test", "password": "long-password-" + name}
                tenant = client.post("/api/register", json={**credentials, "tenant_name": name}).json()["tenant_id"]
                token = client.post("/api/login", json=credentials).json()["access_token"]
                ids.append((tenant, {"Authorization": "Bearer " + token}))
            (tenant, a), (other, b) = ids
            base = f"/api/tenants/{tenant}"
            job = client.post(base + "/jobs", json={"description": "Build a stock tracker"}, headers=a).json()["id"]
            plan = client.post(f"{base}/jobs/{job}/plans", json={"agent_id": "4"}, headers=a).json()["id"]
            # A build needs an approved plan.
            self.assertEqual(client.post(f"{base}/plans/{plan}/builds", json={}, headers=a).status_code, 404)
            client.post(f"{base}/plans/{plan}/review", json={"decision": "approved"}, headers=a)
            with patch.object(artifacts, "blueprint", return_value={"title": "Stock", "summary": "s", "features": ["f"]}), \
                 patch.object(artifacts, "source", return_value={"files": APP}), \
                 patch.object(artifacts, "revise_source", return_value={**APP, "styles.css": "h1{color:#000}"}):
                started = client.post(f"{base}/plans/{plan}/builds", json={}, headers=a)
                self.assertEqual(started.status_code, 202)
                build = self.wait(client, base, started.json()["id"], a)
                self.assertEqual(build["status"], "succeeded", build)
                self.assertEqual(client.get(f"{base}/artifacts/{build['artifact_id']}", headers=a).json()["digest"], build["digest"])
                # Other tenants cannot read the build.
                self.assertIn(client.get(f"/api/tenants/{other}/builds/{started.json()['id']}", headers=b).status_code, (403, 404))
                self.assertIn(client.get(f"{base}/builds/{started.json()['id']}", headers=b).status_code, (403, 404))
                self.assertEqual(client.post(f"{base}/plans/{plan}/builds", json={"base_id": build["artifact_id"]}, headers=a).status_code, 422)
                revised = client.post(f"{base}/plans/{plan}/builds", json={"base_id": build["artifact_id"], "change_request": "Darker header"}, headers=a)
                result = self.wait(client, base, revised.json()["id"], a)
                self.assertEqual(result["status"], "succeeded", result)
                self.assertEqual(result["base_id"], build["artifact_id"])
            with patch.object(artifacts, "blueprint", side_effect=TimeoutError("slow")):
                failed = self.wait(client, base, client.post(f"{base}/plans/{plan}/builds", json={}, headers=a).json()["id"], a)
                self.assertEqual(failed["status"], "failed")
                self.assertIn("retry", failed["error"])


if __name__ == "__main__":
    unittest.main()
