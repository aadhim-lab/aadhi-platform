import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from services.core.main import app
from services.core.storage import connection

class ReadinessTests(unittest.TestCase):
    def test_ready_when_storage_works(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {
                "AADHI_DATABASE_URL":"",
                "AADHI_DB_PATH":directory+"/aadhi.db"
            }):
                with TestClient(app) as client:
                    self.assertEqual(client.get("/api/health").status_code,200)
                    response=client.get("/api/ready")
                    self.assertEqual(response.status_code,200)
                    self.assertEqual(response.json(),{"status":"ready"})

    def test_not_ready_when_storage_is_broken(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {
                "AADHI_DATABASE_URL":"",
                "AADHI_DB_PATH":directory+"/aadhi.db"
            }):
                with TestClient(app) as client:
                    with patch("services.core.main.storage.connection",side_effect=RuntimeError("SECRET_DATABASE_DIAGNOSTIC")):
                        response=client.get("/api/ready")
                        self.assertEqual(response.status_code,503)
                        self.assertNotIn("SECRET_DATABASE_DIAGNOSTIC",response.text)
                        self.assertEqual(client.get("/api/health").status_code,200)

    def test_missing_queue_fails_readiness(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "AADHI_DATABASE_URL":"",
            "AADHI_DB_PATH":directory+"/aadhi.db",
        }):
            with TestClient(app) as client:
                with connection() as db:
                    db.execute("DROP TABLE execution_queue")
                self.assertEqual(client.get("/api/ready").status_code,503)
                self.assertEqual(client.get("/api/health").status_code,200)
