import os
import tempfile
import unittest
from unittest.mock import patch
from services.core import storage,plans,runtime,identity,jobs,scheduling

class SchedulingTests(unittest.TestCase):
    def test_automation_controls(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{"AADHI_DB_PATH":d+"/db"}):
            storage.initialize()
            plans.initialize()
            runtime.initialize()
            scheduling.initialize()
            a=identity.register("a@example.test","long-password-a","A")
            uid,tid=a["user_id"],a["tenant_id"]
            job=jobs.create_draft(uid,tid,"Analyze")
            with storage.connection() as db:
                db.execute("INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES (?,?,?,?,?)",("p",job,tid,'[{"agent_id":"2","task":"Analyze"}]',"approved"))
            scheduling.schedule(uid,tid,"p",300)
            with storage.connection() as db:
                db.execute("UPDATE schedules SET next_at=0")
            scheduling.tick()
            self.assertEqual(len(runtime.list_runs(uid,tid)),1)
            first=scheduling.event(uid,tid,"p","event-1")
            self.assertEqual(first,scheduling.event(uid,tid,"p","event-1"))
            runtime.control(uid,tid,"cancel",first["id"])
            runtime.control(uid,tid,"stop")
            self.assertTrue(all(r["status"]=="cancelled" for r in runtime.list_runs(uid,tid)))
            self.assertIsNone(runtime.claim())
            with self.assertRaises(PermissionError):
                scheduling.event(uid,tid,"p","event-2")
            runtime.control(uid,tid,"resume")
            self.assertNotEqual(first,scheduling.event(uid,tid,"p","event-2"))
