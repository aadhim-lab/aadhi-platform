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
                            self.assertNotIn("₹", page.locator("#pricing").inner_text())  # plans carry a quote, not a price
                            page.get_by_role("link", name="Request for quote: Business").click()
                            quote = page.get_by_role("dialog", name="Let's build your quote.")
                            expect(quote.get_by_role("radio", name="Business")).to_be_checked()
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            quote.get_by_role("button", name="Close").click()
                            expect(quote).to_be_hidden()
                            page.goto(BASE+"/overview", wait_until="domcontentloaded")
                            expect(page.locator("#landing-title")).to_be_visible()
                            landing = page.locator("#overview")
                            landing.get_by_role("button", name="Create a free account").click()
                            expect(page.locator("#register")).to_be_visible()
                            expect(page.locator("#login")).to_be_hidden()
                            page.get_by_role("navigation", name="Sign in or create an account").get_by_role("button", name="Sign in").click()
                            expect(page.locator("#login")).to_be_visible()
                            expect(page.locator("#register")).to_be_hidden()
                            page.goto(BASE+"/signup", wait_until="domcontentloaded")  # the address people type
                            expect(page.locator("#register")).to_be_visible()
                            page.goto(BASE+"/workspace", wait_until="domcontentloaded")
                            expect(page.locator("#workspace-sidebar a[href=\"/workspace\"]")).to_have_attribute("aria-current", "page")
                            page.goto(BASE+"/agents", wait_until="domcontentloaded")
                            logo = page.get_by_role("link", name="AADHI Workspace home").locator("img")
                            expect(logo).to_be_visible()
                            expect(logo).to_have_js_property("complete", True)
                            self.assertGreater(logo.evaluate("(logo) => logo.naturalWidth"), 0)
                            page.get_by_label("Availability").select_option("")  # the library opens on ready-to-run agents
                            expect(page.locator("#status")).to_have_text("159 of 159 agents")
                            expect(page.locator("#agents article")).to_have_count(24)  # the first ones, then all on request
                            page.get_by_role("button", name="Show all 159 agents").click()
                            expect(page.locator("#agents article")).to_have_count(159)
                            expect(page.get_by_text("Give it a task", exact=True).first).to_be_visible()
                            expect(page.locator("#agents .studio-status[data-state=planned]").first).to_have_text("Coming later")
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            page.locator("#theme").click()
                            expect(page.locator("html")).to_have_attribute("data-theme","dark")
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            page.reload(wait_until="domcontentloaded")
                            expect(page.locator("html")).to_have_attribute("data-theme","dark")
                            expect(page.locator("#theme")).to_have_attribute("aria-pressed","true")
                            page.get_by_label("Availability").select_option("")
                            expect(page.locator("#status")).to_have_text("159 of 159 agents")
                            page.get_by_label("Category").select_option("Core Orchestration")
                            expect(page.locator("#agents article").first.locator("small")).to_have_text("Core Orchestration")
                            page.locator("#search").fill("zzzz-no-matching-agent")
                            expect(page.locator("#agents article")).to_have_count(0)
                            expect(page.locator("#status")).to_have_text("0 of 159 agents")
                            page.get_by_role("button", name="Clear filters").click()
                            expect(page.locator("#status")).to_have_text("159 of 159 agents")
                            page.get_by_label("Availability").select_option("sample")
                            expect(page.locator("#agents article")).to_have_count(2)
                            page.get_by_label("Availability").select_option("")
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            self.assertEqual(errors,[])
                            Path("test-reports").mkdir(exist_ok=True)
                            page.screenshot(path=f"test-reports/workspace-{width}-dark.png")
                            page.locator("#theme").click()
                            expect(page.locator("html")).to_have_attribute("data-theme","light")
                            page.screenshot(path=f"test-reports/workspace-{width}-light.png")
                            page.locator("#search").fill("Data Analytics")
                            page.get_by_role("link", name="View Data Analytics Agent", exact=True).click()
                            expect(page.get_by_role("heading", name="Data Analytics Agent", exact=True)).to_be_visible()
                            expect(page.get_by_role("button", name="Give it a task")).to_be_visible()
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
