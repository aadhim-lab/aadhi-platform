import base64
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import artifacts, builder_apps
from services.core.main import app
from tests.test_builds import APP


class FakeGithub:
    """Answers the handful of GitHub REST calls a push makes, and records what was sent."""
    def __init__(self):
        self.calls, self.files, self.repo_exists = [], {}, False

    def __call__(self, token, method, path, body=None):
        self.calls.append((method, path))
        assert token == "ghp_test"
        if path == "/repos/acme/stock" and method == "GET":
            return (200, {"default_branch": "main"}) if self.repo_exists else (404, {"message": "Not Found"})
        if path == "/user":
            return 200, {"login": "acme"}
        if path == "/user/repos":
            self.repo_exists = True
            return 201, {"default_branch": "main", "private": body["private"]}
        if path.endswith("/git/ref/heads/main"):
            return 200, {"object": {"sha": "base"}}
        if path.endswith("/git/blobs"):
            sha = "blob%d" % len(self.files)
            self.files[sha] = base64.b64decode(body["content"]).decode()
            return 201, {"sha": sha}
        if path.endswith("/git/trees"):
            self.tree = body["tree"]
            return 201, {"sha": "tree1"}
        if path.endswith("/git/commits"):
            self.parents = body["parents"]
            return 201, {"sha": "commit1"}
        if path.endswith("/git/refs/heads/main") and method == "PATCH":
            return 200, {}
        return 500, {"message": "unexpected " + path}


class BuilderAppsTests(unittest.TestCase):
    def test_apps_survive_leaving_the_page_reopen_and_push_to_github(self):
        env = {"AADHI_BUILDS_IN_WORKER": "1"}
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AADHI_DB_PATH": directory + "/t.db", **env}), TestClient(app) as client:
            credentials = {"email": "owner@example.test", "password": "long-password-owner"}
            tenant = client.post("/api/register", json={**credentials, "tenant_name": "Acme"}).json()["tenant_id"]
            headers = {"Authorization": "Bearer " + client.post("/api/login", json=credentials).json()["access_token"]}
            base = f"/api/tenants/{tenant}"
            description = 'Build a web application named "Stock Room". [App type: flutter] Track stock on a phone.'
            job = client.post(base + "/jobs", json={"description": description, "source": "builder"}, headers=headers).json()["id"]
            plan = client.post(f"{base}/jobs/{job}/plans", json={"agent_id": "4"}, headers=headers).json()["id"]
            client.post(f"{base}/plans/{plan}/review", json={"decision": "approved"}, headers=headers)

            # With builds in the worker, starting a build only queues it: the page can close.
            started = client.post(f"{base}/plans/{plan}/builds", json={}, headers=headers).json()
            status = client.get(f"{base}/builds/{started['id']}", headers=headers).json()
            self.assertEqual((status["status"], status["phase"]), ("running", "queued"))
            listed = client.get(base + "/builder/apps", headers=headers).json()
            self.assertEqual([(a["name"], a["app_type"], a["build"]["status"]) for a in listed], [("Stock Room", "flutter", "running")])
            self.assertEqual(listed[0]["requirement"], "Track stock on a phone.")

            # The worker picks it up and finishes it; the app then lists its first version.
            with patch.object(artifacts, "blueprint", return_value={"title": "Stock", "summary": "s", "features": ["f"]}), \
                 patch.object(artifacts, "source", return_value={"files": APP}):
                self.assertTrue(artifacts.run_queued_builds())
                for _ in range(100):
                    status = client.get(f"{base}/builds/{started['id']}", headers=headers).json()
                    if status["status"] != "running":
                        break
                    time.sleep(0.05)
            self.assertEqual(status["status"], "succeeded", status)
            listed = client.get(base + "/builder/apps", headers=headers).json()[0]
            self.assertEqual([v["id"] for v in listed["versions"]], [status["artifact_id"]])
            notes = client.get(base + "/notifications", headers=headers).json()["items"]
            self.assertTrue(any(n["link"] == f"/builder?app={plan}" for n in notes))

            # Push the version to the customer's GitHub, creating a private repository.
            connector = client.post(base + "/connectors", json={"template": "rest_github", "name": "GitHub", "auth_type": "bearer", "secret": "ghp_test"},
                                    headers=headers).json()
            self.assertEqual([c["id"] for c in client.get(base + "/github/connections", headers=headers).json()], [connector["id"]])
            fake = FakeGithub()
            with patch.object(builder_apps, "_github", fake), patch.object(builder_apps.time, "sleep"):
                bad = client.post(f"{base}/artifacts/{status['artifact_id']}/github", json={"connector_id": connector["id"], "repo": "not a repo"}, headers=headers)
                self.assertEqual(bad.status_code, 422)
                pushed = client.post(f"{base}/artifacts/{status['artifact_id']}/github", json={"connector_id": connector["id"], "repo": "acme/stock"}, headers=headers)
            self.assertEqual(pushed.status_code, 200, pushed.text)
            self.assertEqual((pushed.json()["files"], pushed.json()["created"], pushed.json()["commit"]), (len(APP), True, "commit1"))
            self.assertEqual(sorted(t["path"] for t in fake.tree), sorted(APP))
            self.assertEqual(sorted(fake.files.values()), sorted(APP.values()))
            self.assertEqual(fake.parents, ["base"])

            # Removing an app hides it from the list.
            self.assertEqual(client.delete(f"{base}/builder/apps/{plan}", headers=headers).status_code, 200)
            self.assertEqual(client.get(base + "/builder/apps", headers=headers).json(), [])


if __name__ == "__main__":
    unittest.main()
