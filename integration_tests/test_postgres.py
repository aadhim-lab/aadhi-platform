import os
import tempfile
import unittest
from unittest.mock import patch
from services.core import storage, identity, jobs, plans, runtime, scheduling, artifacts, assistant
from services.core.agent_factory import AgentFactory, Capability
from scripts.migrate_sqlite import migrate

@unittest.skipUnless(os.environ.get("AADHI_DATABASE_URL"), "PostgreSQL DSN required")
class PostgreSQLTests(unittest.TestCase):
    def test_migration_and_execution(self):
        with tempfile.TemporaryDirectory() as d:
            path = d + "/source.db"
            with patch.dict(os.environ, {"AADHI_DATABASE_URL":"", "AADHI_DB_PATH":path}):
                for module in (storage, plans, runtime, scheduling, artifacts):
                    module.initialize()
                a = identity.register("pg@example.test","long-password-pg","PG")
                uid, tid = a["user_id"], a["tenant_id"]
                invitation = identity.create_invitation(uid, tid, "pg-member@example.test")
                pg_member = identity.register("pg-member@example.test","long-password-member","Member")
                job = jobs.create_draft(uid,tid,"Analyze")
                with storage.connection() as db:
                    db.execute("INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES (?,?,?,?,?)",
                               ("p",job,tid,'[{"agent_id":"2","task":"Analyze"}]',"approved"))
                with patch.object(artifacts,"blueprint",return_value={"title":"Demo"}), patch.object(artifacts,"source",return_value={"files":{"index.html":"<h1>Demo</h1>"}}):
                    artifact=artifacts.create(uid,tid,"p")
                report={"digest":artifact["digest"],"status":"static_passed","scope":"static_structure_only","exit_code":0}
                validation_id=artifacts.record_validation(uid,tid,artifact["id"],report)
                with patch.object(artifacts,"revise_source",return_value={"index.html":"<h1>Revised demo</h1>"}):
                    revised=artifacts.create(uid,tid,"p",base_id=artifact["id"],change_request="Update the heading")
                with patch.dict(os.environ,{"AADHI_ASSISTANT_DAILY_LIMIT":"2"}), patch.object(assistant.time,"time",return_value=86400):
                    assistant.reserve_usage(uid,tid)
            migrate(path)
            self.assertEqual(
                [event["action"] for event in identity.list_team_events(uid,tid)],
                ["invitation_issued"],
            )
            self.assertEqual(identity.accept_invitation(pg_member["user_id"],invitation["code"]),{"tenant_id":tid})
            with self.assertRaises(LookupError):
                identity.accept_invitation(pg_member["user_id"],invitation["code"])
            with patch.dict(os.environ,{"AADHI_ASSISTANT_DAILY_LIMIT":"2"}), patch.object(assistant.time,"time",return_value=86400):
                assistant.reserve_usage(uid,tid)
                with self.assertRaisesRegex(RuntimeError,"quota"):
                    assistant.reserve_usage(uid,tid)
            with storage.connection() as db:
                row=db.execute("SELECT requests FROM assistant_usage WHERE tenant_id=? AND day=?",(tid,1)).fetchone()
                self.assertEqual(row["requests"],2)
            self.assertEqual(artifacts.list_validations(uid,tid,artifact["id"])[0]["id"],validation_id)
            self.assertEqual(artifacts.get(uid,tid,artifact["id"])["digest"],artifact["digest"])
            restored_revision=artifacts.get(uid,tid,revised["id"])
            self.assertEqual(restored_revision["base_id"],artifact["id"])
            self.assertEqual(restored_revision["change_request"],"Update the heading")
            self.assertEqual(restored_revision["digest"],revised["digest"])
            self.assertEqual(
                [row["status"] for row in artifacts.list_validations(uid,tid,revised["id"])],
                ["static_passed"],
            )
            token = identity.login("pg@example.test","long-password-pg")
            self.assertTrue(token)
            self.assertEqual(identity.authenticate(token),uid)
            registry = AgentFactory([Capability("2",lambda task:{"result":task})])
            first = runtime.enqueue(uid,tid,"p",registry)
            self.assertEqual(runtime.enqueue(uid,tid,"p",registry)["id"],first["id"])
            self.assertTrue(runtime.run_once(registry))
            self.assertEqual(runtime.list_runs(uid,tid)[0]["status"],"succeeded")
            identity.create_invitation(uid,tid,"pg-pending@example.test")
            scheduling.schedule(uid,tid,"p",300)
            with storage.connection() as db:
                db.execute("UPDATE schedules SET next_at=0")
            scheduling.tick()
            first = scheduling.event(uid,tid,"p","event-1")
            self.assertEqual(first,scheduling.event(uid,tid,"p","event-1"))
            runtime.control(uid,tid,"stop")
            self.assertIsNone(runtime.claim())
            with self.assertRaises(PermissionError):
                scheduling.event(uid,tid,"p","event-2")
            runtime.control(uid,tid,"resume")
            identity.logout(token)
            self.assertIsNone(identity.authenticate(token))
            with self.assertRaises(ValueError):
                migrate(path)
