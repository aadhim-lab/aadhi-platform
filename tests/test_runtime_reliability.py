"""Reliability regressions: bounded retries, stale leases and cancellation fencing."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from services.core import identity, jobs, plans, runtime, storage
from services.core.agent_factory import AgentFactory, Capability


class RuntimeReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {
            "AADHI_DATABASE_URL": "",
            "AADHI_DB_PATH": os.path.join(self.tmp.name, "test.db"),
        })
        env.start()
        self.addCleanup(env.stop)
        storage.initialize()
        plans.initialize()
        runtime.initialize()
        tenant = identity.register("owner@example.test", "long-password-owner", "Tenant A")
        self.uid, self.tid = tenant["user_id"], tenant["tenant_id"]
        job = jobs.create_draft(self.uid, self.tid, "Analyze")
        with storage.connection() as db:
            db.execute(
                "INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES (?,?,?,?,?)",
                ("plan-a", job, self.tid,
                 '[{"agent_id":"2","task":"Analyze"}]', "approved"),
            )

    def enqueue(self, handler):
        registry = AgentFactory([Capability("2", handler)])
        run_id = runtime.enqueue(self.uid, self.tid, "plan-a", registry)["id"]
        return registry, run_id

    def row(self, rid):
        with storage.connection() as db:
            return dict(db.execute("SELECT * FROM execution_queue WHERE id=?", (rid,)).fetchone())

    def due(self, rid):
        with storage.connection() as db:
            db.execute("UPDATE execution_queue SET available_at=0 WHERE id=?", (rid,))

    def test_two_failures_then_success_single_checkpoint(self):
        calls = []
        def handler(task):
            calls.append(task)
            if len(calls) < 3:
                raise RuntimeError("temporary model error")
            return {"attempt": len(calls)}
        registry, rid = self.enqueue(handler)
        for expected in (1, 2):
            self.assertTrue(runtime.run_once(registry))
            row = self.row(rid)
            self.assertEqual(row["status"], "queued")
            self.assertEqual(row["attempts"], expected)
            self.assertEqual(row["step"], 0)
            self.assertEqual(json.loads(row["results"]), [])
            self.due(rid)
        self.assertTrue(runtime.run_once(registry))
        row = self.row(rid)
        self.assertEqual(row["status"], "succeeded")
        self.assertEqual(row["attempts"], 0)
        self.assertEqual(row["step"], 1)
        self.assertEqual(json.loads(row["results"]), [{"attempt": 3}])
        self.assertIsNone(row["error"])
        self.assertFalse(runtime.run_once(registry))

    def test_empty_result_is_never_a_success(self):
        answers = [{"output": "  ", "format": "markdown", "agent": "X"}, {"analysis": ""}, {"output": "Done: 3 rows"}]
        registry, rid = self.enqueue(lambda task: answers.pop(0))
        for _ in range(2):
            self.assertTrue(runtime.run_once(registry))
            row = self.row(rid)
            self.assertEqual(row["status"], "queued")
            self.assertIn("empty result", row["error"])
            self.due(rid)
        self.assertTrue(runtime.run_once(registry))
        self.assertEqual(self.row(rid)["status"], "succeeded")

    def test_structured_results_without_text_still_count(self):
        runtime._require_output({"scope": "column_projection", "count": 0, "records": []})
        runtime._require_output({"output": "", "delivered": [{"to": "a@b.com"}]})

    def test_expert_retries_an_answer_that_only_thinks(self):
        calls = []
        def model(messages, model=None, **kwargs):
            calls.append(kwargs.get("think"))
            return "<think>long reasoning" if len(calls) == 1 else "<think>x</think>## Report\nAll good."
        with patch("services.core.runtime.generate", side_effect=model), patch("services.core.runtime._live_result", return_value=None):
            result = runtime.expert({"name": "Business Agent"}, "Write a short status note")
        self.assertEqual(result["output"], "## Report\nAll good.")
        self.assertEqual(calls, [None, False])
        with patch("services.core.runtime.generate", return_value="<think>only thinking</think>  "), \
                patch("services.core.runtime._live_result", return_value=None), self.assertRaises(ValueError):
            runtime.expert({"name": "Business Agent"}, "Write a short status note")

    def test_permanent_error_stops_after_three_attempts(self):
        calls = []
        def handler(task):
            calls.append(task)
            raise RuntimeError("unavailable")
        registry, rid = self.enqueue(handler)
        for attempt in range(1, 4):
            self.assertTrue(runtime.run_once(registry))
            if attempt < 3:
                self.assertEqual(self.row(rid)["status"], "queued")
                self.due(rid)
        self.assertEqual(len(calls), 3)
        self.assertEqual(self.row(rid)["status"], "failed")
        self.assertEqual(self.row(rid)["attempts"], 3)
        self.assertIsNone(runtime.claim())

    def test_cancel_mid_execution_never_commits_late_result(self):
        holder = {}
        def handler(task):
            response = runtime.control(self.uid, self.tid, "cancel", holder["id"])
            self.assertEqual(response, {"action": "cancel", "cancelled": True})
            return {"must_not": "persist"}
        registry, rid = self.enqueue(handler)
        holder["id"] = rid
        self.assertTrue(runtime.run_once(registry))
        row = self.row(rid)
        self.assertEqual(row["status"], "cancelled")
        self.assertEqual(row["step"], 0)
        self.assertEqual(json.loads(row["results"]), [])
        self.assertIsNone(row["lease_token"])
        self.assertFalse(runtime.run_once(registry))

    def test_emergency_stop_during_failure_does_not_requeue(self):
        def handler(task):
            runtime.control(self.uid, self.tid, "stop")
            raise RuntimeError("operation interrupted")
        registry, rid = self.enqueue(handler)
        self.assertTrue(runtime.run_once(registry))
        self.assertEqual(self.row(rid)["status"], "cancelled")
        self.assertIsNone(runtime.claim())
        runtime.control(self.uid, self.tid, "resume")
        self.assertIsNone(runtime.claim())

    def test_expired_lease_can_recover_and_old_token_is_fenced(self):
        registry, rid = self.enqueue(lambda task: {"done": True})
        stale = runtime.claim()
        self.assertEqual(stale["id"], rid)
        with storage.connection() as db:
            db.execute("UPDATE execution_queue SET lease_until=0 WHERE id=?", (rid,))
        fresh = runtime.claim()
        self.assertEqual(fresh["id"], rid)
        self.assertNotEqual(stale["lease_token"], fresh["lease_token"])
        with storage.connection() as db:
            modified = db.execute(
                "UPDATE execution_queue SET status='succeeded' WHERE id=? AND status='running' AND lease_token=?",
                (rid, stale["lease_token"]),
            ).rowcount
        self.assertEqual(modified, 0)
        self.assertEqual(self.row(rid)["status"], "running")
        self.assertEqual(self.row(rid)["attempts"], 2)
        with storage.connection() as db:
            db.execute("UPDATE execution_queue SET lease_until=0 WHERE id=?", (rid,))
        self.assertTrue(runtime.run_once(registry))
        self.assertEqual(self.row(rid)["status"], "succeeded")

    def test_cancel_reports_truthfully_and_preserves_tenant_scope(self):
        registry, rid = self.enqueue(lambda task: {"ok": True})
        other = identity.register("other@example.test", "long-password-other", "Tenant B")
        self.assertEqual(
            runtime.control(other["user_id"], other["tenant_id"], "cancel", rid),
            {"action": "cancel", "cancelled": False},
        )
        self.assertEqual(self.row(rid)["status"], "queued")
        self.assertEqual(
            runtime.control(self.uid, self.tid, "cancel", "missing"),
            {"action": "cancel", "cancelled": False},
        )
        self.assertEqual(
            runtime.control(self.uid, self.tid, "cancel", rid),
            {"action": "cancel", "cancelled": True},
        )
        self.assertEqual(
            runtime.control(self.uid, self.tid, "cancel", rid),
            {"action": "cancel", "cancelled": False},
        )

    def test_numeric_agent_executes_without_model(self):
        with storage.connection() as db:
            db.execute("UPDATE plans SET body=? WHERE id=?", (json.dumps([{"agent_id":"56","task":"[120,150,180,200,250]"}]),"plan-a"))
        with patch.object(runtime,"generate",side_effect=AssertionError("Unexpected AI call")) as model:
            rid=runtime.enqueue(self.uid,self.tid,"plan-a")["id"]
            self.assertTrue(runtime.run_once())
            model.assert_not_called()
        row=self.row(rid)
        self.assertEqual(row["status"],"succeeded")
        self.assertEqual(json.loads(row["results"]),[{"scope":"descriptive_statistics","count":5,"min":120,"max":250,"sum":900,"mean":180,"median":180}])

    def test_numeric_agent_rejects_invalid_inputs(self):
        for task in ("[]","[true]","[NaN]","[Infinity]","[1e101]","{}",'["2"]',"not json",json.dumps([1]*1001)):
            with self.subTest(task=task[:40]):
                with self.assertRaises(ValueError):
                    runtime.numeric_analysis(task)

    def test_data_engineering_projection(self):
        task=json.dumps({"records":[{"part":"A","qty":3,"extra":"discard"},{"part":"B","qty":0}],"columns":["part","qty"]})
        with storage.connection() as db:
            db.execute("UPDATE plans SET body=? WHERE id=?", (json.dumps([{"agent_id":"55","task":task}]),"plan-a"))
        with patch.object(runtime,"generate",side_effect=AssertionError("Unexpected AI call")) as model:
            rid=runtime.enqueue(self.uid,self.tid,"plan-a")["id"]
            self.assertTrue(runtime.run_once())
            model.assert_not_called()
        row=self.row(rid)
        self.assertEqual(row["status"],"succeeded")
        self.assertEqual(json.loads(row["results"]),[{"scope":"column_projection","count":2,"columns":["part","qty"],"records":[{"part":"A","qty":3},{"part":"B","qty":0}]}])

    def test_data_engineering_rejects_invalid_records(self):
        for data in [{"records":[{}],"columns":["qty"]},{"records":[],"columns":["qty","qty"]},{"records":[{"qty":[]}],"columns":["qty"]},{"records":[{"qty":float("nan")}],"columns":["qty"]}]:
            with self.subTest(data=data):
                with self.assertRaises(ValueError):
                    runtime.transform_records(json.dumps(data))

    def test_linked_agents_execute_from_checkpoint(self):
        from services.core.orchestrator import plan
        steps=[{"agent_id":"55","task":json.dumps({"records":[{"qty":3},{"qty":7}],"columns":["qty"]})},{"agent_id":"56","task":json.dumps({"from_step":0,"column":"qty"})}]
        proposal=plan("Project and summarize",[{"id":55,"name":"Engineering"},{"id":56,"name":"Analytics"}],lambda _:json.dumps({"steps":steps}))
        with storage.connection() as db:
            db.execute("UPDATE plans SET body=? WHERE id=?", (json.dumps(proposal["steps"]),"plan-a"))
        with patch.object(runtime,"generate",side_effect=AssertionError("Unexpected AI call")):
            rid=runtime.enqueue(self.uid,self.tid,"plan-a")["id"]
            self.assertTrue(runtime.run_once())
            self.assertEqual(self.row(rid)["step"],1)
            self.assertEqual(self.row(rid)["status"],"queued")
            self.assertTrue(runtime.run_once())
        row=self.row(rid)
        self.assertEqual(row["status"],"succeeded")
        self.assertEqual(json.loads(row["results"])[1]["sum"],10)

    def test_linked_plan_rejects_forward_reference(self):
        from services.core.orchestrator import plan
        steps=[{"agent_id":"56","task":json.dumps({"from_step":1,"column":"qty"})}]
        with self.assertRaises(ValueError):
            plan("Invalid dependency",[{"id":56,"name":"Analytics"}],lambda _:json.dumps({"steps":steps}))

    def test_forecast_execution(self):
        from services.core.orchestrator import plan
        task=json.dumps({"history":[10,20,30,40],"periods":2})
        proposal=plan("Forecast",[{"id":57,"name":"Predictive Analytics"}],lambda _:json.dumps({"steps":[{"agent_id":57,"task":task}]}))
        with storage.connection() as db:
            db.execute("UPDATE plans SET body=? WHERE id=?", (json.dumps(proposal["steps"]),"plan-a"))
        with patch.object(runtime,"generate",side_effect=AssertionError("Unexpected AI call")):
            rid=runtime.enqueue(self.uid,self.tid,"plan-a")["id"]
            self.assertTrue(runtime.run_once())
        row=self.row(rid)
        self.assertEqual(row["status"],"succeeded")
        self.assertEqual(json.loads(row["results"])[0]["forecast"],[50,60])

    def test_forecast_invalid_inputs(self):
        for history,periods in [([1,2],1),([1,2,3],True),([1,2,3],31),([1,2,float("inf")],1),([1,2,"3"],1)]:
            with self.assertRaises(ValueError):
                runtime.forecast(json.dumps({"history":history,"periods":periods}))
