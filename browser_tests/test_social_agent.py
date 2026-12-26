"""Social Media Agent without connected accounts and without an AI model: write, see the picture, edit, set a time."""
import os
import unittest
import uuid
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("AADHI_TEST_URL", "http://127.0.0.1:18081")


class SocialAgentTests(unittest.TestCase):
    def test_a_request_becomes_posts_with_pictures(self):
        Path("test-reports").mkdir(exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=True).new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            email, password = uuid.uuid4().hex + "@example.test", "browser-test-password"
            self.assertTrue(page.request.post(BASE + "/api/register", data={"email": email, "password": password, "tenant_name": "Social test"}).ok)
            page.goto(BASE + "/workspace")
            page.locator("#login [name=email]").fill(email)
            page.locator("#login [name=password]").fill(password)
            page.locator("#login").get_by_role("button", name="Sign in", exact=True).click()
            expect(page.locator("body")).to_have_attribute("data-signed-in", "true")
            page.goto(BASE + "/social")
            expect(page.get_by_text("Connecting accounts is not switched on yet")).to_be_visible()
            page.get_by_label("What do you want to post?").fill("Our bakery in Pune opens on Sundays now. Fresh bread from 9 am.")
            page.get_by_role("button", name="YouTube", exact=True).click()
            page.get_by_role("button", name="Write my posts").click()

            facebook, youtube = page.get_by_role("listitem", name="Facebook post"), page.get_by_role("listitem", name="YouTube post")
            expect(facebook.locator(".sm-picture img")).to_be_visible(timeout=60_000)
            expect(youtube.get_by_role("button", name="Play", exact=True)).to_be_enabled(timeout=60_000)
            facebook.get_by_role("textbox", name="Text", exact=True).fill("Fresh bread on Sundays, from 9 am.")
            facebook.get_by_role("button", name="Save text").click()
            expect(facebook.get_by_role("button", name="Save text")).to_have_count(0)
            facebook.get_by_label("When").select_option("at")
            expect(facebook.get_by_label("Date and time")).to_be_visible()
            facebook.get_by_text("Change the picture").click()
            facebook.get_by_label("Large text").fill("Bread on Sundays")
            facebook.get_by_role("button", name="Draw it again").click()
            expect(facebook.get_by_alt_text("Bread on Sundays")).to_be_visible(timeout=30_000)
            with page.expect_download() as download:
                facebook.get_by_role("button", name="Save picture").click()
            self.assertEqual(download.value.suggested_filename, "post.jpg")
            expect(page.get_by_role("button", name="Approve")).to_have_count(0)  # there is no account to post to
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.screenshot(path="test-reports/social-agent-390.png", full_page=True)
            youtube.get_by_role("button", name="Leave out").click()
            expect(youtube).to_have_count(0)
            page.get_by_role("button", name="← All posts").click()
            expect(page.locator(".sm-row")).to_have_count(1)
            self.assertEqual(errors, [])
            browser.close()


if __name__ == "__main__":
    unittest.main()
