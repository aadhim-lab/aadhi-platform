import os
import tempfile
import unittest
from unittest.mock import patch
from services.core import storage,plans,runtime,identity,jobs
from services.core.agent_factory import AgentFactory,Capability

class RuntimeTests(unittest.TestCase):
    def test_queue_and_checkpoint(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{"AADHI_DB_PATH":d+"/db"}):
            storage.initialize()
            plans.initialize()
            runtime.initialize()
            a=identity.register("a@example.test","long-password-a","A")
            uid,tid=a["user_id"],a["tenant_id"]
            job=jobs.create_draft(uid,tid,"Analyze")
            with storage.connection() as db:
                db.execute("INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES (?,?,?,?,?)",("p",job,tid,'[{"agent_id":"2","task":"Analyze"}]',"approved"))
            registry=AgentFactory([Capability("2",lambda task:{"result":task})])
            first=runtime.enqueue(uid,tid,"p",registry)
            self.assertEqual(first["id"],runtime.enqueue(uid,tid,"p",registry)["id"])
            self.assertTrue(runtime.run_once(registry))
            self.assertEqual(runtime.list_runs(uid,tid)[0]["status"],"succeeded")
            self.assertFalse(runtime.run_once(registry))
