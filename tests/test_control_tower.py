import tempfile
import unittest
from unittest.mock import patch
from services.core import storage, identity, runtime, plans, scheduling, artifacts, browser_sessions, control_tower, trading

class ControlTowerTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env=patch.dict("os.environ",{"AADHI_DATABASE_URL":"","AADHI_DB_PATH":directory.name+"/test.db"})
        env.start()
        self.addCleanup(env.stop)
        for module in (storage,plans,runtime,scheduling,artifacts,browser_sessions,trading):
            module.initialize()
        self.a=identity.register("a@example.test","long-password-a","A")
        self.b=identity.register("b@example.test","long-password-b","B")

    def test_tenant_counts(self):
        uid,tid=self.a["user_id"],self.a["tenant_id"]
        item=browser_sessions.create(uid,tid)
        self.assertEqual(control_tower.summary(uid,tid)["counts"]["browser_sessions"],1)
        other=control_tower.summary(self.b["user_id"],self.b["tenant_id"])
        self.assertTrue(all(value==0 for value in other["counts"].values()))
        self.assertEqual(other["runs"],{})
        with self.assertRaises(PermissionError):
            control_tower.summary(self.b["user_id"],tid)
        browser_sessions.close(uid,tid,item["id"])
        result=control_tower.summary(uid,tid)
        self.assertEqual(result["counts"]["browser_sessions"],1)
        self.assertTrue(result["browser_sessions_include_closed"])

    def test_stop_state_is_tenant_scoped(self):
        uid,tid=self.a["user_id"],self.a["tenant_id"]
        self.assertFalse(control_tower.summary(uid,tid)["automation_stopped"])
        runtime.control(uid,tid,"stop")
        self.assertTrue(control_tower.summary(uid,tid)["automation_stopped"])
        self.assertFalse(control_tower.summary(self.b["user_id"],self.b["tenant_id"])["automation_stopped"])
        runtime.control(uid,tid,"resume")
        self.assertFalse(control_tower.summary(uid,tid)["automation_stopped"])
