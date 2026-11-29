import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.export_artifact import export

class ExportTests(unittest.TestCase):
    def test_export_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"bundle"
            files={"index.html":"<h1>Demo</h1>","assets/main.js":"console.log(1);"}
            with patch("scripts.export_artifact.artifacts.get",return_value={"files":json.dumps(files),"digest":"test"}) as get:
                result=export("u","t","a",root)
                get.assert_called_once_with("u","t","a")
                self.assertEqual(result["files"],2)
                for name,body in files.items():
                    self.assertEqual((root/name).read_text(),body)
                with self.assertRaises(FileExistsError):
                    export("u","t","a",root)

    def test_invalid_bundle_not_written(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"bundle"
            with patch("scripts.export_artifact.artifacts.get",return_value={"files":json.dumps({"index.html":"","../escape.js":""}),"digest":"test"}):
                with self.assertRaises(ValueError):
                    export("u","t","a",root)
            self.assertFalse(root.exists())

    def test_denied_export_not_written(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"bundle"
            with patch("scripts.export_artifact.artifacts.get",side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    export("u","t","a",root)
            self.assertFalse(root.exists())
