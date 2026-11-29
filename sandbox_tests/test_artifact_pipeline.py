import tempfile
import unittest
from unittest.mock import patch
from services.core import storage, identity, jobs, plans, runtime, artifacts
from scripts.validate_artifact import validate

class ArtifactPipelineTests(unittest.TestCase):
    def test_stored_artifact_pipeline(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {
            "AADHI_DATABASE_URL":"", "AADHI_DB_PATH":directory+"/test.db"
        }):
            for module in (storage, plans, runtime, artifacts):
                module.initialize()
            owner=identity.register("sandbox@example.test","long-password-sandbox","Sandbox")
            uid,tid=owner["user_id"],owner["tenant_id"]
            job=jobs.create_draft(uid,tid,"Demo")
            with storage.connection() as db:
                db.execute("INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES (?,?,?,?,?)",
                           ("p",job,tid,"[]","approved"))
            for body,expected in [('{"ok":true}',"static_passed"),("{invalid","validation_failed")]:
                with patch.object(artifacts,"blueprint",return_value={"title":"Demo"}), patch.object(artifacts,"source",return_value={"files":{"index.html":"<h1>Demo</h1>","config.json":body}}):
                    artifact=artifacts.create(uid,tid,"p")
                report=validate(uid,tid,artifact["id"])
                self.assertEqual(report["status"],expected)
                self.assertEqual(report["digest"],artifact["digest"])
                rid=artifacts.record_validation(uid,tid,artifact["id"],report)
                history=artifacts.list_validations(uid,tid,artifact["id"])
                self.assertEqual(history[0]["id"],rid)
                self.assertEqual(history[0]["status"],expected)
                self.assertEqual(artifacts.get(uid,tid,artifact["id"])["status"],"untrusted_source")
