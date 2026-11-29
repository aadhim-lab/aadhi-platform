import os
import unittest
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

BASE = os.environ.get("AADHI_TEST_URL", "http://127.0.0.1:18081")

class WorkspaceBrowserTests(unittest.TestCase):
    def test_responsive_workspace(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                for width in (360, 768, 1024, 1440):
                    with self.subTest(width=width):
                        context = browser.new_context(viewport={"width":width,"height":900})
                        try:
                            page = context.new_page()
                            errors=[]
                            page.on("pageerror", lambda error: errors.append(str(error)))
                            page.goto(BASE, wait_until="domcontentloaded")
                            expect(page.locator("#status")).to_have_text("159 of 159 registered roles")
                            expect(page.locator("#agents article")).to_have_count(159)
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            page.locator("#theme").click()
                            expect(page.locator("html")).to_have_attribute("data-theme","dark")
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            page.locator("#search").fill("zzzz-no-matching-agent")
                            expect(page.locator("#agents article")).to_have_count(0)
                            expect(page.locator("#status")).to_have_text("0 of 159 registered roles")
                            page.locator("#search").fill("")
                            expect(page.locator("#agents article")).to_have_count(159)
                            self.assertEqual(errors,[])
                            Path("test-reports").mkdir(exist_ok=True)
                            page.screenshot(path=f"test-reports/workspace-{width}-dark.png")
                            page.locator("#theme").click()
                            expect(page.locator("html")).to_have_attribute("data-theme","light")
                            page.screenshot(path=f"test-reports/workspace-{width}-light.png")
                        finally:
                            context.close()
            finally:
                browser.close()
