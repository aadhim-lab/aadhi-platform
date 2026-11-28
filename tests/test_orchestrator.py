import unittest
from services.core.orchestrator import plan

class PlanningTests(unittest.TestCase):
    def test_valid(self):
        result=plan("Build CRM",[{"id":"1","name":"CRM"}],lambda _: '{"steps":[{"agent_id":"1","task":"Analyze requirements"}]}')
        self.assertEqual(result["status"],"requires_review")
    def test_unknown_agent(self):
        with self.assertRaises(ValueError):
            plan("Build CRM",[{"id":"1","name":"CRM"}],lambda _: '{"steps":[{"agent_id":"2","task":"Analyze"}]}')
