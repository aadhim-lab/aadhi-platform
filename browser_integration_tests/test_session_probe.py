import tempfile
import unittest
from unittest.mock import patch
from services.core import storage, identity, plans, runtime, browser_sessions
from scripts.check_browser_session import probe

class BrowserIntegrationTests(unittest.TestCase):
    def test_reserved_session_executes_and_closed_session_denied(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ",{"AADHI_DATABASE_URL":"","AADHI_DB_PATH":directory+"/browser.db"}):
            for module in (storage,plans,runtime,browser_sessions):
                module.initialize()
            account=identity.register("browser@example.test","long-browser-password","Browser test")
            uid,tenant=account["user_id"],account["tenant_id"]
            session=browser_sessions.create(uid,tenant)["id"]
            result=probe(uid,tenant,session)
            self.assertEqual(result["status"],"offline_passed")
            self.assertEqual(result["session_id"],session)
            self.assertFalse(result["navigation_enabled"])
            reports=browser_sessions.list_reports(uid,tenant,session)
            self.assertEqual(reports[0]["id"],result["report_id"])
            self.assertEqual(reports[0]["status"],"offline_passed")
            self.assertTrue(browser_sessions.close(uid,tenant,session)["closed"])
            with self.assertRaises(PermissionError):
                probe(uid,tenant,session)
