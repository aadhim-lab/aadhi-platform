import os
import re
import uuid
import unittest
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

BASE=os.environ.get("AADHI_TEST_URL","http://127.0.0.1:18081")

class AuthenticatedBrowserTests(unittest.TestCase):
    def test_browser_session_journey(self):
        with sync_playwright() as p:
            browser=p.chromium.launch()
            try:
                for width in (360,768,1024,1440):
                    with self.subTest(width=width):
                        context=browser.new_context(viewport={"width":width,"height":900})
                        try:
                            page=context.new_page()
                            errors=[]
                            page.on("pageerror",lambda error:errors.append(str(error)))
                            page.goto(BASE)
                            email=uuid.uuid4().hex+"@example.test"
                            password="browser-test-password"
                            register=page.locator("#register")
                            register.locator("[name=tenant_name]").fill("Browser acceptance")
                            register.locator("[name=email]").fill(email)
                            register.locator("[name=password]").fill(password)
                            register.get_by_role("button").click()
                            expect(page.locator("#account-status")).to_have_text("Account created. Sign in to continue.")
                            runs_url = re.compile(r"/api/tenants/[^/]+/runs$")
                            page.route(runs_url, lambda route: route.fulfill(status=503))
                            login=page.locator("#login")
                            login.locator("[name=email]").fill(email)
                            login.locator("[name=password]").fill(password)
                            login.get_by_role("button").click()
                            tower=page.locator(".control-panel")
                            expect(tower).to_contain_text("Automation not stopped")
                            expect(page.get_by_role("status").filter(has_text="Runs unavailable")).to_be_visible()
                            page.unroute(runs_url)
                            page.get_by_role("button", name="Refresh runs").click()
                            expect(page.get_by_text("No execution runs yet.")).to_be_visible()
                            page.once("dialog", lambda dialog: dialog.accept())
                            page.get_by_role("button", name="Emergency stop").click()
                            expect(tower).to_contain_text("Automation stopped")
                            page.get_by_role("button", name="Resume automation").click()
                            expect(tower).to_contain_text("Automation not stopped")
                            expect(tower.locator(".control-metrics article")).to_have_count(5)
                            expect(tower.locator(".control-metrics article").filter(has_text="Browser sessions (all)").locator("strong")).to_have_text("0")
                            panel=page.locator(".browser-panel")
                            expect(panel).to_contain_text("No browser sessions yet.")
                            panel.get_by_role("button",name="Reserve session").click()
                            expect(panel.locator(".browser-session")).to_have_count(1)
                            expect(tower.locator(".control-metrics article").filter(has_text="Browser sessions (all)").locator("strong")).to_have_text("1")
                            panel.get_by_role("button",name="Execution history").click()
                            expect(panel).to_contain_text("No execution reports.")
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            Path("test-reports").mkdir(exist_ok=True)
                            panel.screenshot(path=f"test-reports/auth-browser-{width}-light.png")
                            page.locator("#theme").click()
                            expect(page.locator("html")).to_have_attribute("data-theme","dark")
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            panel.screenshot(path=f"test-reports/auth-browser-{width}-dark.png")
                            panel.get_by_role("button",name="Close session").click()
                            expect(panel.locator(".browser-session")).to_contain_text("closed")
                            expect(panel.get_by_role("button",name="Close session")).to_have_count(0)
                            page.locator("#logout").click()
                            expect(page.locator("#tenant-workspace")).to_be_hidden()
                            expect(panel).to_have_count(0)
                            expect(tower).to_have_count(0)
                            self.assertEqual(errors,[])
                        finally:
                            context.close()
            finally:
                browser.close()
