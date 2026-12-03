import json
import os
import subprocess
import sys
import tempfile
import time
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
            sid=scheduling.list_schedules(uid,tid)[0]["id"]
            other=identity.register("other@example.test","long-password-b","B")
            with self.assertRaises(LookupError):
                scheduling.set_paused(other["user_id"],other["tenant_id"],sid,True)
            scheduling.set_paused(uid,tid,sid,True)
            scheduling.tick()
            self.assertEqual(runtime.list_runs(uid,tid),[])
            self.assertEqual(scheduling.list_schedules(uid,tid)[0]["paused"],1)
            with patch("services.core.scheduling.time.time",return_value=1000):
                scheduling.set_paused(uid,tid,sid,False)
                scheduling.tick()
                self.assertEqual(scheduling.list_schedules(uid,tid)[0]["next_at"],1300)
            self.assertEqual(runtime.list_runs(uid,tid),[])
            with patch("services.core.scheduling.time.time",return_value=1300):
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

    def test_cloud_worker_executes_schedule_after_logout(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            os.environ, {"AADHI_DB_PATH": folder + "/worker.db", "AADHI_DATABASE_URL": ""}
        ):
            storage.initialize()
            plans.initialize()
            runtime.initialize()
            scheduling.initialize()
            password = "long-worker-test-password"
            account = identity.register("worker@example.test", password, "Worker test")
            user, tenant = account["user_id"], account["tenant_id"]
            token = identity.login("worker@example.test", password)
            job = jobs.create_draft(user, tenant, "Analyze three numbers")
            steps = json.dumps([{"agent_id": "56", "task": "[1,2,3]"}])
            with storage.connection() as db:
                db.execute(
                    "INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES (?,?,?,?,?)",
                    ("worker-plan", job, tenant, steps, "approved"),
                )
            schedule = scheduling.schedule(user, tenant, "worker-plan", 300)
            with storage.connection() as db:
                db.execute("UPDATE schedules SET next_at=0 WHERE id=?", (schedule["id"],))
            identity.logout(token)
            self.assertIsNone(identity.authenticate(token))

            with subprocess.Popen([sys.executable, "-m", "services.core.worker"]) as worker:
                try:
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline:
                        self.assertIsNone(worker.poll(), "Worker exited before executing the schedule")
                        runs = runtime.list_runs(user, tenant)
                        if runs and runs[0]["status"] == "succeeded":
                            self.assertEqual(len(runs), 1)
                            self.assertEqual(runs[0]["step"], 1)
                            self.assertTrue(json.loads(runs[0]["results"]))
                            break
                        time.sleep(0.05)
                    else:
                        self.fail("The standalone worker did not complete the due schedule")
                finally:
                    worker.terminate()
                    try:
                        worker.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        worker.kill()
                        worker.wait()
