"""Video Maker from concept to file: write, play, change by hand and download. No AI model is needed: the server
then makes the simple version from the person's own sentences."""
import os
import tempfile
import unittest
import uuid
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("AADHI_TEST_URL", "http://127.0.0.1:18081")


class VideoMakerTests(unittest.TestCase):
    def test_concept_becomes_a_video_file(self):
        Path("test-reports").mkdir(exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=True).new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            email, password = uuid.uuid4().hex + "@example.test", "browser-test-password"
            self.assertTrue(page.request.post(BASE + "/api/register", data={"email": email, "password": password, "tenant_name": "Video test"}).ok)
            page.goto(BASE + "/workspace")
            page.locator("#login [name=email]").fill(email)
            page.locator("#login [name=password]").fill(password)
            page.locator("#login").get_by_role("button", name="Sign in", exact=True).click()
            expect(page.locator("body")).to_have_attribute("data-signed-in", "true")
            page.goto(BASE + "/videos")
            page.get_by_label("What is your video about?").fill("A bakery in Pune bakes bread at 4 am. A scooter brings it to 300 homes.")
            page.get_by_role("button", name="Square").click()
            page.get_by_role("button", name="15 seconds").click()
            page.get_by_role("button", name="Make my video").click()

            # No model answers here: Aadhi says so, and makes the simple version only when asked.
            page.get_by_role("button", name="Use my own sentences").click(timeout=60_000)
            play = page.get_by_role("button", name="Play", exact=True)
            expect(play).to_be_enabled(timeout=60_000)
            play.click()
            expect(page.locator(".vm-time")).to_contain_text("0:03 /", timeout=30_000)
            page.get_by_role("button", name="Pause", exact=True).click()

            page.get_by_text("Change the text of each scene").click()
            line = page.locator(".vm-scene").first.get_by_label("Text", exact=True)
            line.fill("Warm bread for Pune")
            line.press("Tab")
            expect(page.locator(".vm-screen canvas")).to_have_attribute("aria-label", "Video: Warm bread for Pune. A scooter brings it to 300 homes. " + "A bakery in Pune bakes bread", timeout=15_000)
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.screenshot(path="test-reports/video-maker-390.png", full_page=True)

            with page.expect_download(timeout=240_000) as download:
                page.get_by_role("button", name="Download video").click()
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / download.value.suggested_filename
                download.value.save_as(target)
                self.assertIn(target.suffix, (".mp4", ".webm"))
                self.assertGreater(target.stat().st_size, 200_000)
            self.assertEqual(errors, [])
            browser.close()


if __name__ == "__main__":
    unittest.main()
