import unittest
from unittest.mock import patch
from services.core import runtime

class CapabilityMappingTests(unittest.TestCase):
    def test_advisory_routing(self):
        expected = {"18":"UI UX design","20":"Code review recommendations",
                    "22":"Software refactoring recommendations","23":"API design",
                    "24":"Database design"}
        for agent_id, role in expected.items():
            with self.subTest(agent_id=agent_id), patch.object(runtime,"generate",return_value="ok") as model:
                registry = runtime.factory()
                body = {"status":"approved","steps":[{"agent_id":agent_id,"task":"Review"}]}
                self.assertEqual(registry.prepare(body)["status"],"ready")
                registry.execute_step(body,0)
                self.assertTrue(model.call_args.args[0][0]["content"].startswith(role+"."))
        for agent_id in ("19","21","25"):
            body = {"status":"approved","steps":[{"agent_id":agent_id,"task":"Review"}]}
            self.assertEqual(runtime.factory().prepare(body)["status"],"blocked")
