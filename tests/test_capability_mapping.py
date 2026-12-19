import unittest
from unittest.mock import patch
from services.core import runtime

class CapabilityMappingTests(unittest.TestCase):
    def test_every_catalogue_role_runs_as_an_expert(self):
        expected = {"18":"UI/UX Design Agent","20":"Code Review Agent","22":"Software Refactoring Agent",
                    "23":"API Development Agent","24":"Database Development Agent","19":"Coding Agent","25":"DevOps Agent"}
        for agent_id, name in expected.items():
            with self.subTest(agent_id=agent_id), patch.object(runtime,"generate",return_value="## Answer\nok") as model:
                registry = runtime.factory()
                body = {"status":"approved","steps":[{"agent_id":agent_id,"task":"Review"}]}
                self.assertEqual(registry.prepare(body)["status"],"ready")
                result = registry.execute_step(body,0)
                self.assertEqual(result["format"],"markdown")
                self.assertIn(runtime._catalogue()[agent_id]["name"],model.call_args.args[0][0]["content"])
        # The planner itself never runs as a step.
        body = {"status":"approved","steps":[{"agent_id":"1","task":"Review"}]}
        self.assertEqual(runtime.factory().prepare(body)["status"],"blocked")

    def test_plain_language_to_structured_agent_offers_connected_system(self):
        with patch.object(runtime,"generate",return_value="Steps to add products"):
            result = runtime.factory().execute_step({"status":"approved","steps":[{"agent_id":"27","task":"Add 5 products to our ERP"}]},0)
        self.assertEqual(result["next_action"]["kind"],"agent_action")
        self.assertEqual(result["next_action"]["agent"],"erp")

    def test_business_previews_use_supplied_records(self):
        registry = runtime.factory()
        for agent_id, task, counts in [
            ("26", '[{"id":"A","stage":"Qualified"},{"id":"B","stage":"qualified"}]', {"qualified": 2}),
            ("27", '[{"id":"A","status":"open"},{"id":"B","status":"closed"}]', {"closed": 1, "open": 1}),
        ]:
            with self.subTest(agent_id=agent_id):
                plan = {"status":"approved","steps":[{"agent_id":agent_id,"task":task}]}
                result = registry.execute_step(plan, 0)
                self.assertEqual(result["source"], "supplied_records")
                self.assertEqual(result["counts"], counts)
                plan["steps"][0]["task"] = '{"unexpected": true}'
                with self.assertRaises(ValueError):
                    registry.execute_step(plan, 0)
