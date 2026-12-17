import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import artifacts
from services.core.main import app

APP = {"index.html": '<!doctype html><html><head><link rel="stylesheet" href="styles.css"></head><body><h1>Stock</h1><script src="app.js"></script></body></html>',
       "styles.css": "h1{color:#333}", "app.js": "document.title='Stock';"}


class SiteTests(unittest.TestCase):
    def test_publish_preview_and_unpublish(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AADHI_DB_PATH": directory + "/t.db", "AADHI_SITES_DOMAIN": "apps.example.test"}), TestClient(app) as client:
            accounts = []
            for name in ("alice", "bob"):
                credentials = {"email": name + "@example.test", "password": "long-password-" + name}
                tenant = client.post("/api/register", json={**credentials, "tenant_name": name}).json()["tenant_id"]
                token = client.post("/api/login", json=credentials).json()["access_token"]
                accounts.append((tenant, {"Authorization": "Bearer " + token}))
            (tenant, a), (other, b) = accounts
            base = f"/api/tenants/{tenant}"
            job = client.post(base + "/jobs", json={"description": "Build a stock tracker"}, headers=a).json()["id"]
            plan = client.post(f"{base}/jobs/{job}/plans", json={"agent_id": "4"}, headers=a).json()
            client.post(f"{base}/plans/{plan['id']}/review", json={"decision": "approved"}, headers=a)
            with patch.object(artifacts, "blueprint", return_value={"title": "Stock tracker", "summary": "s", "features": ["f"]}), \
                 patch.object(artifacts, "source", return_value={"files": APP}):
                artifact = client.post(f"{base}/plans/{plan['id']}/artifacts", headers=a).json()["id"]
            publish = {"artifact_id": artifact, "slug": "stock-tracker"}
            # Unvalidated bundles cannot be published.
            self.assertEqual(client.post(base + "/sites", json=publish, headers=a).status_code, 422)
            validation = client.post(f"{base}/artifacts/{artifact}/validations", headers=a).json()
            self.assertEqual(validation["status"], "static_passed", validation)
            self.assertEqual(client.post(base + "/sites", json={**publish, "slug": "Bad Slug"}, headers=a).status_code, 422)
            self.assertEqual(client.post(f"/api/tenants/{other}/sites", json=publish, headers=b).status_code, 404)
            live = client.post(base + "/sites", json=publish, headers=a)
            self.assertEqual(live.status_code, 201)
            page = client.get("/sites/stock-tracker/")
            self.assertEqual(page.status_code, 200)
            self.assertIn("<h1>Stock</h1>", page.text)
            self.assertIn("sandbox", page.headers["content-security-policy"])
            self.assertNotIn("allow-same-origin", page.headers["content-security-policy"])
            self.assertEqual(client.get("/sites/stock-tracker/app.js").headers["content-type"].split(";")[0], "text/javascript")
            self.assertEqual(client.get("/sites/stock-tracker/missing.js").status_code, 404)
            self.assertIn("<h1>Stock</h1>", client.get("/", headers={"host": "stock-tracker.apps.example.test"}).text)
            self.assertEqual(client.get("/sites/stock-tracker").status_code, 200)
            # Another tenant cannot take the address.
            job_b = client.post(f"/api/tenants/{other}/jobs", json={"description": "x"}, headers=b).json()["id"]
            self.assertEqual(len(client.get(base + "/sites", headers=a).json()[0]["releases"]), 1)
            token = client.post(f"{base}/artifacts/{artifact}/preview-token", headers=a).json()["token"]
            self.assertEqual(client.get(f"/preview/{tenant}/{token}/").status_code, 200)
            self.assertEqual(client.get(f"/preview/{other}/{token}/").status_code, 404)
            self.assertEqual(client.get(f"/preview/{tenant}/{token[:-1]}x/").status_code, 404)
            self.assertEqual(client.delete(base + "/sites/stock-tracker", headers=b).status_code, 403)
            self.assertEqual(client.delete(base + "/sites/stock-tracker", headers=a).status_code, 200)
            self.assertEqual(client.get("/sites/stock-tracker/").status_code, 404)
            self.assertTrue(job_b)


if __name__ == "__main__":
    unittest.main()
