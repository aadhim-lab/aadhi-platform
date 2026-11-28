import unittest
from services.core.agent_factory import AgentFactory, Capability

class FactoryTests(unittest.TestCase):
    def test_review_required(self):
        with self.assertRaises(PermissionError):
            AgentFactory().prepare({"status":"requires_review","steps":[{"agent_id":"2","task":"Analyze"}]})
    def test_unavailable(self):
        self.assertEqual(AgentFactory().prepare({"status":"approved","steps":[{"agent_id":"2","task":"Analyze"}]})["status"],"blocked")
    def test_explicit_handler(self):
        factory=AgentFactory([Capability("2",lambda task:{"result":task})])
        plan={"status":"approved","steps":[{"agent_id":"2","task":"Analyze"}]}
        self.assertEqual(factory.execute_step(plan,0),{"result":"Analyze"})
