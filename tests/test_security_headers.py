import unittest
from fastapi.testclient import TestClient
from services.core.main import app

class SecurityHeaderTests(unittest.TestCase):
    def test_workspace_policy(self):
        client=TestClient(app)
        response=client.get("/")
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers["X-Frame-Options"],"DENY")
        self.assertEqual(response.headers["X-Content-Type-Options"],"nosniff")
        self.assertIn("script-src 'self'",response.headers["Content-Security-Policy"])
        self.assertNotIn("unsafe-inline",response.headers["Content-Security-Policy"])

    def test_unauthorized_response_not_cached(self):
        response=TestClient(app).get("/api/me")
        self.assertEqual(response.status_code,401)
        self.assertEqual(response.headers["Cache-Control"],"no-store")
