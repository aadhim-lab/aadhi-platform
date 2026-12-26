"""The user guide has an entry for every page a person can open from the menu."""
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core.main import app

UI = Path(__file__).resolve().parents[1] / "apps/workspace"
SHOWN_AS = {"/control-tower": "/workspace", "/factory": "/applications", "/settings": "/team"}  # app.js


class GuideTests(unittest.TestCase):
    def setUp(self):
        self.guide = (UI / "guide.jsx").read_text()
        self.entries = set(re.findall(r"^  '(/[\w-]+)': \{title:", self.guide, re.M))

    def test_every_page_in_the_menu_has_an_entry(self):
        menu = set(re.findall(r"'(/[a-z-]+)'", (UI / "nav.jsx").read_text())) - {"/guide", "/overview", "/admin"}  # the public welcome page and Aadhi's own operators need none
        self.assertGreater(len(menu), 10)
        self.assertEqual({p for p in menu if SHOWN_AS.get(p, p) not in self.entries}, set())

    def test_the_guide_and_its_links_open(self):
        links = set(re.findall(r"'(/[a-z-]+)'[\],]", self.guide)) | {"/guide"}
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AADHI_DB_PATH": directory + "/test.db"}), TestClient(app) as client:
            for link in sorted(links):
                with self.subTest(link=link):
                    self.assertEqual(client.get(link).status_code, 200)


if __name__ == "__main__":
    unittest.main()
