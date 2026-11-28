import unittest
from services.core.application_factory import blueprint,source,validate_files

class ApplicationFactoryTests(unittest.TestCase):
    def test_blueprint(self):
        self.assertEqual(blueprint("CRM",lambda _: '{"title":"CRM","summary":"Demo","features":["Contacts"]}')["title"],"CRM")
    def test_source(self):
        self.assertEqual(source({},lambda _: '{"index.html":"<h1>Demo</h1>"}')["status"],"untrusted_source")
    def test_traversal(self):
        with self.assertRaises(ValueError):
            validate_files({"index.html":"demo","../escape.js":"bad"})
    def test_executable(self):
        with self.assertRaises(ValueError):
            validate_files({"index.html":"demo","run.py":"bad"})
