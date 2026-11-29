import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.validate_artifact import validate

class ValidatorTests(unittest.TestCase):
    def fixture(self, uid, tenant, aid, root):
        root.mkdir()
        (root/"index.html").write_text("<h1>Test</h1>")
        return {"id":aid,"digest":"fixture","files":1}

    def test_success_and_failure(self):
        for code in (0,1):
            with self.subTest(code=code), patch("scripts.validate_artifact.export",side_effect=self.fixture), patch("scripts.validate_artifact.subprocess.run") as run:
                run.side_effect=[subprocess.CompletedProcess([],code),subprocess.CompletedProcess([],0)]
                report=validate("u","t","a")
                self.assertEqual(report["status"],"static_passed" if code==0 else "validation_failed")
                self.assertEqual(report["scope"],"static_structure_only")
                self.assertEqual(run.call_count,2)
                self.assertIn("down",run.call_args.args[0])
                self.assertFalse(Path(run.call_args.kwargs["env"]["AADHI_ARTIFACT_DIR"]).exists())

    def test_timeout_cleanup(self):
        with patch("scripts.validate_artifact.export",side_effect=self.fixture), patch("scripts.validate_artifact.subprocess.run") as run:
            run.side_effect=[subprocess.TimeoutExpired("docker",120),subprocess.CompletedProcess([],0)]
            with self.assertRaises(subprocess.TimeoutExpired):
                validate("u","t","a")
            self.assertIn("down",run.call_args.args[0])

    def test_denied_export(self):
        with patch("scripts.validate_artifact.export",side_effect=PermissionError), patch("scripts.validate_artifact.subprocess.run") as run:
            with self.assertRaises(PermissionError):
                validate("u","t","a")
            run.assert_not_called()
