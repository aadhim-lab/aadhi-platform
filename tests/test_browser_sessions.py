import tempfile
import unittest
from unittest.mock import patch
from services.core import storage, identity, runtime, plans, browser_sessions as sessions

class BrowserSessionTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env=patch.dict("os.environ",{"AADHI_DATABASE_URL":"","AADHI_DB_PATH":directory.name+"/test.db"})
        env.start()
        self.addCleanup(env.stop)
        for module in (storage,plans,runtime,sessions):
            module.initialize()
        self.a=identity.register("a@example.test","long-password-a","A")
        self.b=identity.register("b@example.test","long-password-b","B")
        self.uid,self.tid=self.a["user_id"],self.a["tenant_id"]

    def test_ownership(self):
        item=sessions.create(self.uid,self.tid)
        self.assertFalse(item["navigation_enabled"])
        self.assertEqual(sessions.list_sessions(self.uid,self.tid)[0]["id"],item["id"])
        with self.assertRaises(PermissionError):
            sessions.list_sessions(self.b["user_id"],self.tid)
        self.assertFalse(sessions.close(self.b["user_id"],self.b["tenant_id"],item["id"])["closed"])
        self.assertTrue(sessions.close(self.uid,self.tid,item["id"])["closed"])
        self.assertFalse(sessions.close(self.uid,self.tid,item["id"])["closed"])

    def test_quota_expiry_stop(self):
        with patch.object(sessions.time,"time",return_value=1000):
            for _ in range(sessions.MAX_SESSIONS):
                sessions.create(self.uid,self.tid)
            with self.assertRaises(ValueError):
                sessions.create(self.uid,self.tid)
        with patch.object(sessions.time,"time",return_value=1000+sessions.TTL):
            self.assertTrue(all(x["status"]=="expired" for x in sessions.list_sessions(self.uid,self.tid)))
            sessions.create(self.uid,self.tid)
        runtime.control(self.uid,self.tid,"stop")
        with self.assertRaises(PermissionError):
            sessions.create(self.uid,self.tid)
