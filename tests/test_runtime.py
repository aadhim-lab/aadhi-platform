import json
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

    def test_approved_projection_drives_forecast(self):
        steps=[
            {"agent_id":"55","task":json.dumps({"records":[{"qty":2},{"qty":4},{"qty":6}],"columns":["qty"]})},
            {"agent_id":"57","task":json.dumps({"from_step":0,"column":"qty","periods":2})},
        ]
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{"AADHI_DB_PATH":d+"/db","AADHI_DATABASE_URL":""}):
            storage.initialize()
            plans.initialize()
            runtime.initialize()
            account=identity.register("forecast@example.test","long-password-a","Forecast")
            uid,tid=account["user_id"],account["tenant_id"]
            job=jobs.create_draft(uid,tid,"Forecast quantity")
            validated=plans.revision_steps(steps)
            with storage.connection() as db:
                db.execute("INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES (?,?,?,?,?)",
                           ("forecast",job,tid,json.dumps(validated),"requires_review"))
            plans.review(uid,tid,"forecast","approved")
            runtime.enqueue(uid,tid,"forecast")
            self.assertTrue(runtime.run_once())
            self.assertTrue(runtime.run_once())
            run=runtime.list_runs(uid,tid)[0]
            self.assertEqual(run["status"],"succeeded")
            self.assertEqual(json.loads(run["results"])[1]["forecast"],[8.0,10.0])

    def test_inventory_reconciliation_requires_approval_and_records_item_evidence(self):
        records = [
            {"sku": "SKU-001", "expected": 12, "counted": 9},
            {"sku": "SKU-002", "expected": 4, "counted": 4},
            {"sku": "SKU-003", "expected": 1, "counted": 3},
        ]
        with self.assertRaises(ValueError):
            plans.manual_step("30", json.dumps([records[0], records[0]]))
        with self.assertRaises(ValueError):
            plans.manual_step("30", json.dumps([{"sku": "SKU-001", "expected": True, "counted": 0}]))
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "AADHI_DB_PATH": directory + "/db", "AADHI_DATABASE_URL": "",
        }):
            storage.initialize()
            plans.initialize()
            runtime.initialize()
            account = identity.register("inventory@example.test", "long-password-a", "Inventory")
            uid, tenant = account["user_id"], account["tenant_id"]
            draft = jobs.create_draft(uid, tenant, "Reconcile inventory snapshot")
            step = plans.manual_step("30", json.dumps(records))
            with storage.connection() as db:
                db.execute("INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES (?,?,?,?,?)",
                           ("inventory", draft, tenant, json.dumps([step]), "requires_review"))
            with self.assertRaises(PermissionError):
                runtime.enqueue(uid, tenant, "inventory")
            plans.review(uid, tenant, "inventory", "approved")
            runtime.enqueue(uid, tenant, "inventory")
            self.assertTrue(runtime.run_once())
            run = runtime.list_runs(uid, tenant)[0]
            self.assertEqual(run["status"], "succeeded")
            result = json.loads(run["results"])[0]
            self.assertEqual(result["counts"], {"matched": 1, "overage": 1, "shortage": 1})
            self.assertEqual([row["difference"] for row in result["records"]], [-3, 0, 2])


    def test_procurement_receipts_record_approved_line_results(self):
        records = [
            {"order": "PO-100", "line": "10", "ordered": 12, "received": 9},
            {"order": "PO-100", "line": "20", "ordered": 4, "received": 5},
            {"order": "PO-200", "line": "10", "ordered": 3, "received": 3},
        ]
        with self.assertRaises(ValueError):
            plans.manual_step("31", json.dumps([records[0], records[0]]))
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "AADHI_DB_PATH": directory + "/db", "AADHI_DATABASE_URL": "",
        }):
            storage.initialize()
            plans.initialize()
            runtime.initialize()
            account = identity.register("procurement@example.test", "long-password-a", "Procurement")
            uid, tenant = account["user_id"], account["tenant_id"]
            draft = jobs.create_draft(uid, tenant, "Reconcile purchase-order receipts")
            step = plans.manual_step("31", json.dumps(records))
            with storage.connection() as db:
                db.execute("INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES (?,?,?,?,?)",
                           ("receipts", draft, tenant, json.dumps([step]), "requires_review"))
            with self.assertRaises(PermissionError):
                runtime.enqueue(uid, tenant, "receipts")
            plans.review(uid, tenant, "receipts", "approved")
            runtime.enqueue(uid, tenant, "receipts")
            self.assertTrue(runtime.run_once())
            run = runtime.list_runs(uid, tenant)[0]
            self.assertEqual(run["status"], "succeeded")
            result = json.loads(run["results"])[0]
            self.assertEqual(result["counts"], {"open": 1, "over_received": 1, "complete": 1})
            self.assertEqual([(row["outstanding"], row["excess"]) for row in result["records"]],
                             [(3, 0), (0, 1), (0, 0)])
