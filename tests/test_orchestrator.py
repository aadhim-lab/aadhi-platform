import json
import unittest
from services.core.orchestrator import plan

class PlanningTests(unittest.TestCase):
    def test_valid(self):
        result=plan("Build CRM",[{"id":"1","name":"CRM"}],lambda _: '{"steps":[{"agent_id":"1","task":"Analyze requirements"}]}')
        self.assertEqual(result["status"],"requires_review")
    def test_unknown_agent(self):
        with self.assertRaises(ValueError):
            plan("Build CRM",[{"id":"1","name":"CRM"}],lambda _: '{"steps":[{"agent_id":"2","task":"Analyze"}]}')

    def test_runtime_availability_is_grounded(self):
        roles=[{"id":56,"name":"Analytics","enabled":False},{"id":2,"name":"Requirements"},{"id":1,"name":"Master","enabled":True}]
        def model(messages):
            data=json.loads(messages[1]["content"])
            self.assertEqual({r["id"]:r["executable"] for r in data["catalogue"]},{"56":True,"2":True,"1":False})
            self.assertIn("JSON array",messages[0]["content"])
            return json.dumps({"steps":[{"agent_id":56,"task":"[1,2,3]"}]})
        result=plan("Analyze 1,2,3",roles,model)
        self.assertEqual(result["status"],"requires_review")
        self.assertEqual(result["steps"][0]["status"],"proposed")

    def test_unavailable_proposal_cannot_execute(self):
        from services.core.runtime import factory
        result=plan("Build CRM",[{"id":1,"name":"Master"}],lambda _: '{"steps":[{"agent_id":1,"task":"Build"}]}')
        registry=factory()
        with self.assertRaises(PermissionError):
            registry.prepare(result)
        self.assertEqual(registry.prepare({**result,"status":"approved"}),{"status":"blocked","missing_capabilities":["1"]})
