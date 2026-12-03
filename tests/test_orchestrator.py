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

    def test_structured_data_engineering_plan(self):
        task=json.dumps({"records":[{"qty":3}],"columns":["qty"]})
        def model(messages):
            self.assertIn("Agent 55",messages[0]["content"])
            return json.dumps({"steps":[{"agent_id":55,"task":task}]})
        result=plan("Select quantity",[{"id":55,"name":"Engineering"}],model)
        self.assertEqual(result["steps"][0]["task"],task)
        self.assertEqual(result["status"],"requires_review")

    def test_invalid_functional_inputs_rejected_before_review(self):
        for agent in (55,56):
            with self.subTest(agent=agent):
                with self.assertRaises(ValueError):
                    plan("Process data",[{"id":agent,"name":"Data"}],lambda _:json.dumps({"steps":[{"agent_id":agent,"task":"Analyze data"}]}))

    def test_projection_forecast_binding_validated_before_review(self):
        roles=[{"id":55,"name":"Projection"},{"id":57,"name":"Forecast"}]
        source={"agent_id":55,"task":json.dumps({"records":[{"q":2},{"q":4},{"q":6}],"columns":["q"]})}
        for column,periods,valid in (("q",2,True),("missing",2,False),("q",31,False)):
            with self.subTest(column=column,periods=periods):
                task=json.dumps({"from_step":0,"column":column,"periods":periods})
                model=lambda _:json.dumps({"steps":[source,{"agent_id":57,"task":task}]})
                if valid:
                    self.assertEqual(plan("Forecast quantity",roles,model)["steps"][1]["task"],task)
                else:
                    with self.assertRaises(ValueError):
                        plan("Forecast quantity",roles,model)
