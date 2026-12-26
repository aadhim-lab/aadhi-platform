import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core.main import app


class AgentHostTests(unittest.TestCase):
    def test_each_agent_gets_its_own_workspace_address(self):
        env = {"AADHI_SITES_DOMAIN": "aadhi.online", "AADHI_AGENT_SUBDOMAINS": "1"}
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"AADHI_DB_PATH": d + "/t.db", **env}), TestClient(app) as client:
            creds = {"email": "owner@acme.test", "password": "a-long-password-1"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme Traders"}).json()["tenant_id"]
            h = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            other = {"email": "other@globex.test", "password": "a-long-password-2"}
            other_tenant = client.post("/api/register", json={**other, "tenant_name": "Acme Traders"}).json()["tenant_id"]
            oh = {"Authorization": "Bearer " + client.post("/api/login", json=other).json()["access_token"]}

            data = client.get(f"/api/tenants/{tenant}/agent-hosts", headers=h).json()
            self.assertEqual(data["workspace"], "acme-traders")
            hosts = {x["agent"]: x for x in data["hosts"]}
            self.assertEqual(hosts["erp"]["host"], "acme-traders-erp.aadhi.online")
            self.assertEqual(hosts["erp"]["path"], "/erp")
            self.assertEqual(hosts["apps"]["url"], "https://acme-traders-apps.aadhi.online")
            # A second workspace with the same name gets a different handle.
            self.assertEqual(client.get(f"/api/tenants/{other_tenant}/agent-hosts", headers=oh).json()["workspace"], "acme-traders-2")
            self.assertEqual(client.get(f"/api/tenants/{tenant}/agent-hosts", headers=oh).status_code, 403)

            # Custom agents get an address too.
            agent = client.post(f"/api/tenants/{tenant}/custom-agents", headers=h,
                                json={"purpose": "Remind customers about overdue invoices every Monday"}).json()
            data = client.get(f"/api/tenants/{tenant}/agent-hosts", headers=h).json()
            custom = [x for x in data["hosts"] if x["kind"] == "custom"]
            self.assertEqual(len(custom), 1)
            self.assertEqual(custom[0]["path"], "/agent-builder?agent=" + agent["id"])
            self.assertTrue(custom[0]["host"].startswith("acme-traders-collections-agent"))

            # The address serves the workspace and resolves publicly without the organization id.
            agent_host = {"host": "acme-traders-erp.aadhi.online"}
            page = client.get("/", headers=agent_host)
            self.assertEqual(page.status_code, 200)
            self.assertIn("Aadhi Workspace", page.text)
            public = client.get("/api/agent-host", headers=agent_host).json()
            self.assertEqual((public["title"], public["member"]), ("ERP Operations Agent", False))
            self.assertNotIn("tenant_id", public)
            self.assertEqual(client.get("/api/agent-host", headers={**agent_host, **h}).json()["tenant_id"], tenant)
            self.assertNotIn("tenant_id", client.get("/api/agent-host", headers={**agent_host, **oh}).json())
            self.assertEqual(client.get("/api/agent-host", headers={"host": "nobody-erp.aadhi.online"}).status_code, 404)
            self.assertEqual(client.get("/", headers={"host": "nobody-erp.aadhi.online"}).status_code, 404)

            # Renaming the workspace moves every address; members only, and names are unique.
            self.assertEqual(client.put(f"/api/tenants/{tenant}/agent-hosts/workspace", headers=h, json={"handle": "acme-traders-2"}).status_code, 409)
            self.assertEqual(client.put(f"/api/tenants/{tenant}/agent-hosts/workspace", headers=h, json={"handle": "Bad Name"}).status_code, 422)
            renamed = client.put(f"/api/tenants/{tenant}/agent-hosts/workspace", headers=h, json={"handle": "acme"}).json()
            self.assertIn("acme-erp.aadhi.online", [x["host"] for x in renamed["hosts"]])
            self.assertEqual(client.get("/api/agent-host", headers={"host": "acme-erp.aadhi.online"}).status_code, 200)
            self.assertEqual(client.get("/api/agent-host", headers=agent_host).status_code, 404)

    def test_opening_an_agent_address_from_the_workspace_signs_in_once(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"AADHI_DB_PATH": d + "/t.db", "AADHI_SITES_DOMAIN": "aadhi.online", "AADHI_AGENT_SUBDOMAINS": "1"}), TestClient(app) as client:
            creds = {"email": "owner@acme.test", "password": "a-long-password-1"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Acme"}).json()["tenant_id"]
            h = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            other = {"email": "other@globex.test", "password": "a-long-password-2"}
            client.post("/api/register", json={**other, "tenant_name": "Globex"})
            oh = {"Authorization": "Bearer " + client.post("/api/login", json=other).json()["access_token"]}
            client.get(f"/api/tenants/{tenant}/agent-hosts", headers=h)
            self.assertEqual(client.post("/api/session/handoff", json={"host": "acme-erp.aadhi.online"}, headers=oh).status_code, 403)
            code = client.post("/api/session/handoff", json={"host": "acme-erp.aadhi.online"}, headers=h).json()["code"]
            # Only the address it was made for can redeem it, and only once.
            self.assertEqual(client.post("/api/session/handoff/redeem", json={"code": code}, headers={"Host": "acme-apps.aadhi.online"}).status_code, 401)
            code = client.post("/api/session/handoff", json={"host": "acme-erp.aadhi.online"}, headers=h).json()["code"]
            token = client.post("/api/session/handoff/redeem", json={"code": code}, headers={"Host": "acme-erp.aadhi.online"}).json()["access_token"]
            self.assertEqual(client.get("/api/me", headers={"Authorization": "Bearer " + token}).status_code, 200)
            self.assertEqual(client.post("/api/session/handoff/redeem", json={"code": code}, headers={"Host": "acme-erp.aadhi.online"}).status_code, 401)
            summary = client.get(f"/api/tenants/{tenant}/agent-hosts/acme-erp/summary", headers=h).json()
            self.assertEqual(summary["agent"]["title"], "ERP Operations Agent")


    def test_agent_links_replace_subdomains_by_default(self):
        env = {"AADHI_SITES_DOMAIN": "aadhi.online", "AADHI_PUBLIC_URL": "https://aadhi.online"}
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"AADHI_DB_PATH": d + "/t.db", **env}), TestClient(app) as client:
            os.environ.pop("AADHI_AGENT_SUBDOMAINS", None)
            creds = {"email": "owner@links.test", "password": "a-long-password-3"}
            tenant = client.post("/api/register", json={**creds, "tenant_name": "Links Co"}).json()["tenant_id"]
            h = {"Authorization": "Bearer " + client.post("/api/login", json=creds).json()["access_token"]}
            data = client.get(f"/api/tenants/{tenant}/agent-hosts", headers=h).json()
            self.assertFalse(data["subdomains"])
            hosts = {x["agent"]: x for x in data["hosts"]}
            self.assertEqual(hosts["erp"]["url"], "https://aadhi.online/erp")
            self.assertEqual(hosts["erp"]["host"], "aadhi.online/erp")
            # Old agent subdomains redirect to the agent's page in the workspace.
            old = client.get("/", headers={"host": "links-co-erp.aadhi.online"}, follow_redirects=False)
            self.assertEqual(old.status_code, 301)
            self.assertEqual(old.headers["location"], "https://aadhi.online/erp")
            # Published apps keep their own subdomain.
            self.assertEqual(client.get("/", headers={"host": "no-such-app.aadhi.online"}, follow_redirects=False).status_code, 404)
