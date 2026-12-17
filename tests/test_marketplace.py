import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import marketplace
from services.core.main import app


class MarketplaceTests(unittest.TestCase):
    def setUp(self):
        marketplace._recent.clear()

    def test_catalogue_install_and_roles(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AADHI_DB_PATH": directory + "/t.db"}), TestClient(app) as client:
            catalogue = client.get("/api/marketplace/packages").json()
            ids = {p["id"]: p for p in catalogue["packages"]}
            self.assertEqual(ids["erp-operations"]["route"], "/erp")
            self.assertEqual(client.get("/api/marketplace/packages/nope").status_code, 404)
            creds = {"email": "owner@example.test", "password": "long-password-owner"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            auth = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            base = f"/api/tenants/{tenant}/marketplace/installs"
            self.assertEqual(client.get(base).status_code, 401)
            self.assertEqual(client.get(base, headers=auth).json(), [])
            self.assertEqual(client.post(base + "/crm-pipeline", headers=auth).status_code, 422)  # preview
            self.assertEqual(client.post(base + "/erp-operations", headers=auth).status_code, 201)
            self.assertEqual(client.post(base + "/erp-operations", headers=auth).status_code, 201)  # idempotent
            self.assertEqual([i["package_id"] for i in client.get(base, headers=auth).json()], ["erp-operations"])
            other = {"email": "x@example.test", "password": "long-password-xxxxx"}
            other_tenant = client.post("/api/register", json={**other, "tenant_name": "Other"}).json()["tenant_id"]
            other_auth = {"Authorization": "Bearer " + client.post("/api/login", json=other).json()["access_token"]}
            self.assertEqual(client.get(base, headers=other_auth).status_code, 403)
            self.assertEqual(client.delete(base + "/erp-operations", headers=auth).json()["installed"], False)
            self.assertTrue(other_tenant)

    def test_access_requests_validate_and_rate_limit(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AADHI_DB_PATH": directory + "/t.db"}), TestClient(app) as client:
            good = {"name": "Asha", "email": "asha@example.in", "company": "Shakti", "interest": "ERP Agent"}
            self.assertEqual(client.post("/api/access-requests", json={**good, "email": "bad"}).status_code, 422)
            self.assertEqual(client.post("/api/access-requests", json={**good, "website": "spam"}).status_code, 422)
            self.assertEqual(client.post("/api/access-requests", json={**good, "kind": "early_access", "interest": "nope"}).status_code, 422)
            for _ in range(5):
                self.assertEqual(client.post("/api/access-requests", json=good).status_code, 201)
            self.assertEqual(client.post("/api/access-requests", json=good).status_code, 429)

    def test_public_pages_by_host(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AADHI_DB_PATH": directory + "/t.db"}), TestClient(app) as client:
            self.assertIn("One Aadhi.", client.get("/").text)
            self.assertIn("Aadhi Marketplace", client.get("/", headers={"Host": "aadhi.shop"}).text)
            self.assertIn("Aadhi Marketplace", client.get("/shop").text)
            self.assertEqual(client.get("/marketplace").status_code, 200)
            self.assertEqual(client.get("/erp").status_code, 200)
            self.assertIn("Privacy", client.get("/privacy").text)
