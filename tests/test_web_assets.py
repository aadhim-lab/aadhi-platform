"""The workspace's own files: small on the way, kept by the browser, and never old after an update."""
import re
import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from services.core import web_assets


class WebAssetTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "index.html").write_text('<link rel="stylesheet" href="/style.css"><script src="/app.js" defer></script><a href="/missing.js">x</a>')
        (self.root / "style.css").write_text("body{color:red}" * 200)
        (self.root / "app.js").write_text("let a=1;" * 200)
        (self.root / "mark.png").write_bytes(b"picture")
        app = FastAPI()

        @app.get("/")
        def home(request: Request):
            return web_assets.page(request, self.root / "index.html")
        app.mount("/", web_assets.Assets(directory=self.root))
        self.client = TestClient(app)

    def linked(self):
        return re.findall(r'"(/[\w.]+\?v=\w+)"', self.client.get("/").text)

    def test_versioned_files_are_kept_for_good_and_change_address_with_their_content(self):
        style, script = self.linked()
        answer = self.client.get(style)
        self.assertEqual((answer.headers["content-encoding"], answer.headers["cache-control"]), ("gzip", web_assets.FOREVER))
        self.assertEqual(answer.text, "body{color:red}" * 200)
        self.assertLess(int(answer.headers["content-length"]), 300)
        plain = self.client.get(script, headers={"Accept-Encoding": "identity"})
        self.assertNotIn("content-encoding", plain.headers)
        self.assertEqual(plain.text, "let a=1;" * 200)
        (self.root / "style.css").write_text("body{color:blue}")
        self.assertNotEqual(self.linked()[0], style)
        # The old address still answers, with the new file, but may no longer be kept.
        self.assertEqual((self.client.get(style).text, self.client.get(style).headers["cache-control"]), ("body{color:blue}", web_assets.CHECK))

    def test_the_page_itself_is_asked_for_again_each_time(self):
        first = self.client.get("/")
        self.assertEqual(first.headers["cache-control"], web_assets.CHECK)
        self.assertIn('href="/missing.js"', first.text)
        self.assertEqual(self.client.get("/", headers={"If-None-Match": first.headers["etag"]}).status_code, 304)
        self.assertEqual(self.client.get("/mark.png").headers["cache-control"], web_assets.WEEK)
        self.assertEqual(self.client.get("/nothing.js").status_code, 404)


if __name__ == "__main__":
    unittest.main()
