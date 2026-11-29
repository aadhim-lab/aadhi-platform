import subprocess
import unittest
from unittest.mock import patch
from scripts.check_browser_session import probe

class BrowserProbeTests(unittest.TestCase):
    def setUp(self):
        recorder=patch("scripts.check_browser_session.record_report",side_effect=lambda *args: __import__("scripts.check_browser_session",fromlist=["require_active"]).require_active(*args[:3]) or "report")
        recorder.start()
        self.addCleanup(recorder.stop)
    @patch("scripts.check_browser_session.subprocess.run")
    @patch("scripts.check_browser_session.require_active")
    def test_success_cleanup(self,auth,run):
        run.return_value=subprocess.CompletedProcess([],0,b"",b"")
        self.assertEqual(probe("u","t","s")["status"],"offline_passed")
        self.assertEqual(auth.call_count,2)
        command=run.call_args_list[0].args[0]
        self.assertIn("none",command)
        self.assertEqual(run.call_args_list[1].args[0],["docker","rm","-f",command[3]])

    @patch("scripts.check_browser_session.subprocess.run")
    @patch("scripts.check_browser_session.require_active")
    def test_timeout_cleanup(self,auth,run):
        run.side_effect=[subprocess.TimeoutExpired("docker",60),subprocess.CompletedProcess([],0,b"",b"")]
        with self.assertRaises(subprocess.TimeoutExpired):
            probe("u","t","s")
        self.assertEqual(run.call_count,2)

    @patch("scripts.check_browser_session.subprocess.run")
    @patch("scripts.check_browser_session.require_active",side_effect=PermissionError)
    def test_denied_never_starts(self,auth,run):
        with self.assertRaises(PermissionError):
            probe("u","t","s")
        run.assert_not_called()

    @patch("scripts.check_browser_session.subprocess.run")
    @patch("scripts.check_browser_session.require_active")
    def test_revoked_during_execution(self,auth,run):
        auth.side_effect=[None,PermissionError()]
        run.return_value=subprocess.CompletedProcess([],0,b"",b"")
        with self.assertRaises(PermissionError):
            probe("u","t","s")
        self.assertEqual(run.call_count,2)
