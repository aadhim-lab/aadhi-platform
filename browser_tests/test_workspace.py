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
                        context = browser.new_context(viewport={"width":width,"height":900}, color_scheme="light")
                        context.add_init_script("try{if(!localStorage.getItem('aadhi-workspace-theme'))localStorage.setItem('aadhi-workspace-theme','light')}catch(e){}")  # tests start from a saved light preference; dark is the default for new visitors
                        try:
                            page = context.new_page()
                            errors=[]
                            page.on("pageerror", lambda error: errors.append(str(error)))
                            page.goto(BASE+"/", wait_until="domcontentloaded")
                            expect(page.locator("#hero-title")).to_contain_text("Everything connected.")
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            page.goto(BASE+"/overview", wait_until="domcontentloaded")
                            expect(page.locator("#landing-title")).to_be_visible()
                            page.get_by_role("link", name="Open workspace").click()
                            self.assertTrue(page.url.endswith("/app"))
                            expect(page.locator("#login")).to_be_visible()
                            page.goto(BASE+"/control-tower", wait_until="domcontentloaded")
                            expect(page.locator("#workspace-sidebar a[href=\"/control-tower\"]")).to_have_attribute("aria-current", "page")
                            page.goto(BASE+"/agents", wait_until="domcontentloaded")
                            logo = page.get_by_role("link", name="AADHI Workspace home").locator("img")
                            expect(logo).to_be_visible()
                            expect(logo).to_have_js_property("complete", True)
                            self.assertGreater(logo.evaluate("(logo) => logo.naturalWidth"), 0)
                            page.get_by_label("Availability").select_option("")  # the library opens on ready-to-run agents
                            expect(page.locator("#status")).to_have_text("159 of 159 registered roles")
                            expect(page.locator("#agents article")).to_have_count(159)
                            expect(page.get_by_text("Try in workspace", exact=True).first).to_be_visible()
                            expect(page.locator("#agents .studio-status[data-state=planned]").first).to_have_text("Planned capability")
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            page.locator("#theme").click()
                            expect(page.locator("html")).to_have_attribute("data-theme","dark")
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            page.reload(wait_until="domcontentloaded")
                            expect(page.locator("html")).to_have_attribute("data-theme","dark")
                            expect(page.locator("#theme")).to_have_attribute("aria-pressed","true")
                            page.get_by_label("Availability").select_option("")
                            expect(page.locator("#agents article")).to_have_count(159)
                            page.get_by_label("Category").select_option("Core Orchestration")
                            expect(page.locator("#agents article").first.locator("small")).to_have_text("Core Orchestration")
                            page.locator("#search").fill("zzzz-no-matching-agent")
                            expect(page.locator("#agents article")).to_have_count(0)
                            expect(page.locator("#status")).to_have_text("0 of 159 registered roles")
                            page.get_by_role("button", name="Clear filters").click()
                            expect(page.locator("#agents article")).to_have_count(159)
                            page.get_by_role("button", name="List view").click()
                            expect(page.locator("#agents")).to_have_attribute("data-view", "list")
                            page.get_by_label("Availability").select_option("sample")
                            expect(page.locator("#agents article")).to_have_count(2)
                            page.get_by_label("Availability").select_option("")
                            page.get_by_label("Sort agents").select_option("name")
                            names = page.locator("#agents article h3").all_text_contents()
                            self.assertEqual(names[0], min(names, key=str.casefold))
                            page.get_by_label("Sort agents").select_option("catalogue")
                            page.get_by_role("button", name="Grid view").click()
                            expect(page.locator("#agents")).to_have_attribute("data-view", "grid")
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            self.assertEqual(errors,[])
                            Path("test-reports").mkdir(exist_ok=True)
                            page.screenshot(path=f"test-reports/workspace-{width}-dark.png")
                            page.locator("#theme").click()
                            expect(page.locator("html")).to_have_attribute("data-theme","light")
                            page.screenshot(path=f"test-reports/workspace-{width}-light.png")
                            page.get_by_role("link", name="View Data Analytics Agent", exact=True).click()
                            expect(page.get_by_role("heading", name="Data Analytics Agent", exact=True)).to_be_visible()
                            expect(page.get_by_role("button", name="Prepare agent task")).to_be_visible()
                            page.reload(wait_until="domcontentloaded")
                            expect(page.get_by_role("heading", name="Data Analytics Agent", exact=True)).to_be_visible()
                            page.locator("#theme").click()
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            page.screenshot(path=f"test-reports/agent-detail-{width}-dark.png")
                        finally:
                            context.close()
                fresh = browser.new_context(viewport={"width":1024,"height":800})
                try:
                    page = fresh.new_page()
                    page.goto(BASE+"/agents", wait_until="domcontentloaded")
                    expect(page.locator("html")).to_have_attribute("data-theme","dark")
                finally:
                    fresh.close()
            finally:
                browser.close()
