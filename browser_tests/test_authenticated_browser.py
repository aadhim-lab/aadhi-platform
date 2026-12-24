"""Signed-in journey through the workspace: dashboard, workspace settings, giving an agent work in your own
systems, Approvals, Activity (steps and technical log), Tasks & schedules, notifications, AI models, team and sign-out.

The server under test (AADHI_TEST_URL) shares this process's database, so the test runs the queue and the
agent-action worker in-process. A fake ERP (from tests/test_agent_actions.py) stands in for the customer's system;
the server must run with AADHI_CONNECTOR_ALLOW_PRIVATE=1 so it may reach it on 127.0.0.1.
"""
import os
import re
import threading
import uuid
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

from services.core import agent_actions, identity, runtime
from services.core.storage import connection
from tests.test_agent_actions import FakeErp

BASE = os.environ.get("AADHI_TEST_URL", "http://127.0.0.1:18081")
NO_OVERFLOW = "document.documentElement.scrollWidth <= innerWidth"


class AuthenticatedBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FakeErp.customers, FakeErp.reject = [], False
        cls.erp = ThreadingHTTPServer(("127.0.0.1", 0), FakeErp)
        threading.Thread(target=cls.erp.serve_forever, daemon=True).start()
        cls.erp_url = f"http://127.0.0.1:{cls.erp.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.erp.shutdown()

    def test_browser_session_journey(self):
        Path("test-reports").mkdir(exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                for width in (360, 768, 1440):
                    with self.subTest(width=width):
                        context = browser.new_context(viewport={"width": width, "height": 900})
                        try:
                            self.journey(context.new_page(), width)
                        finally:
                            context.close()
            finally:
                browser.close()

    def journey(self, page, width):
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(BASE + "/workspace?signup=1")
        email, password = uuid.uuid4().hex + "@example.test", "browser-test-password"
        register = page.locator("#register")
        register.locator("[name=tenant_name]").fill("Browser acceptance")
        register.locator("[name=email]").fill(email)
        register.locator("[name=password]").fill(password)
        register.locator("[name=accept_terms]").check()
        with page.expect_response(lambda response: response.url.endswith("/api/register")) as registration:
            register.get_by_role("button").click()
        account = registration.value.json()

        # Registration signs in and opens the dashboard.
        expect(page).to_have_url(re.compile(r"/app$"))
        expect(page.get_by_role("heading", name="What do you want to get done?")).to_be_visible()
        expect(page.get_by_role("heading", name="Get started")).to_be_visible()
        nav = page.get_by_role("navigation", name="Workspace", exact=True)
        expect(nav.get_by_role("link", name="AI Browser")).to_have_count(0)
        self.assertTrue(page.evaluate(NO_OVERFLOW))
        page.screenshot(path=f"test-reports/dashboard-{width}.png", full_page=True)

        # Team: the owner is listed; on the phone width also invite and change a role.
        self.open_page(page, nav, "Team")
        team = page.locator(".team-panel")
        expect(team).to_contain_text(email)
        expect(team.locator("li strong")).to_have_text("owner")
        if width == 360:
            self.verify_owner_can_change_role(page, team, account["tenant_id"])

        # Workspace settings opens straight from a link, before the account details have loaded.
        page.goto(BASE + "/security")
        expect(page.get_by_role("heading", name="Workspace settings")).to_be_visible()
        expect(page.get_by_role("heading", name="Roles and permissions")).to_be_visible()

        # AI models.
        self.open_page(page, nav, "AI models")
        expect(page.get_by_role("heading", name="AI models", exact=True)).to_be_visible()
        expect(page.get_by_text("AI package: Aadhi Free")).to_be_visible()

        # Give an agent work: connect the customer's ERP (no API), enable a form, prepare records.
        self.open_page(page, nav, "Give an agent work")
        actions = page.locator("#actions-page")
        expect(actions.get_by_role("button", name="Try with sample data")).to_be_visible()
        connect = actions.locator("form.ax-connect").first
        connect.get_by_label("What do you call it?").fill("Customer ERP")
        connect.get_by_label("Web address").fill(self.erp_url)
        connect.get_by_label("User name or email").fill("admin@acme.test")
        connect.get_by_label("Password").fill("pw")
        connect.get_by_role("button", name="Connect", exact=True).click()
        expect(actions.get_by_label("Where, and what kind of work")).to_be_visible(timeout=30000)
        enable = actions.get_by_role("button", name=re.compile("^Allow"))
        if enable.count():
            enable.first.click()
        instruction = "Create 3 sample customers in Chennai to try the ERP"
        actions.get_by_label(re.compile("What should the")).fill(instruction)
        actions.get_by_role("button", name="Prepare records").click()
        expect(actions.get_by_role("button", name="Approve and save 3 records")).to_be_visible(timeout=60000)
        self.assertTrue(page.evaluate(NO_OVERFLOW))
        page.screenshot(path=f"test-reports/agent-records-{width}.png", full_page=True)

        # Approve from Approvals, then the worker posts the records into the ERP.
        self.open_page(page, nav, "Approvals")
        approvals = page.locator("#ct-approvals-root")
        item = approvals.locator(".ax-approval").filter(has_text=instruction)
        expect(item).to_be_visible()
        expect(approvals.get_by_role("heading", name="Allowed from now on")).to_be_visible()
        item.get_by_role("button", name="Approve", exact=True).click()
        expect(approvals.locator(".ax-approval").filter(has_text=instruction)).to_have_count(0)
        before = len(FakeErp.customers)
        agent_actions.run_due()
        self.assertEqual(len(FakeErp.customers), before + 3)

        # Activity: visual timeline and technical log.
        self.open_page(page, nav, "Activity")
        monitor = page.locator("#monitor-page")
        row = monitor.locator(".ax-run-row").filter(has_text=instruction).first
        expect(row).to_be_visible(timeout=15000)
        row.click()
        expect(monitor.get_by_text("Customer added").first).to_be_visible()
        monitor.get_by_role("button", name="Technical log").click()
        expect(monitor.locator("pre").first).to_contain_text("succeeded")
        self.assertTrue(page.evaluate(NO_OVERFLOW))
        page.screenshot(path=f"test-reports/execution-monitoring-{width}.png", full_page=True)

        # Orchestration: give a goal, see the plan, and stop it.
        self.open_page(page, nav, "Orchestration")
        page.get_by_label("Your goal").fill("Write a short welcome note for our new customers")
        page.get_by_role("button", name="Start", exact=True).click()
        goal = page.locator("#or-goal")
        expect(goal.get_by_role("button", name="Stop this goal")).to_be_visible(timeout=15000)
        self.assertTrue(page.evaluate(NO_OVERFLOW))
        page.screenshot(path=f"test-reports/orchestration-{width}.png", full_page=True)
        page.once("dialog", lambda dialog: dialog.accept())
        goal.get_by_role("button", name="Stop this goal").click()
        expect(goal.get_by_text("Stopped", exact=True).first).to_be_visible()

        # Notifications.
        bell = page.locator(".ax-bell > button")
        bell.click()
        expect(page.locator(".ax-bell")).to_contain_text("posted")
        page.keyboard.press("Escape")

        # Tasks & schedules: run an agent now, then schedule, pause, resume and remove.
        self.open_page(page, nav, "Tasks & schedules")
        tasks = page.locator("#tasks-page")
        detail = tasks.locator(".tk-detail")
        self.choose_task_agent(tasks, "Data Analytics Agent")
        tasks.get_by_role("button", name="Prepare plan").click()
        tasks.get_by_role("button", name="Approve and run now").click()
        expect(detail).to_be_visible(timeout=15000)
        self.assertTrue(runtime.run_once())
        expect(detail.locator(".tk-run .at-status[data-tone=good]").first).to_be_visible(timeout=30000)
        detail.get_by_role("button", name="Close").click()
        self.choose_task_agent(tasks, "Data Analytics Agent")
        tasks.get_by_role("button", name="Prepare plan").click()
        tasks.get_by_role("button", name="Approve and schedule…").click()
        tasks.get_by_role("button", name="Approve and schedule", exact=True).click()
        expect(detail.get_by_role("button", name="Pause")).to_be_visible(timeout=15000)
        detail.get_by_role("button", name="Pause").click()
        expect(detail.get_by_role("button", name="Resume")).to_be_visible()
        detail.get_by_role("button", name="Resume").click()
        expect(detail.get_by_role("button", name="Pause")).to_be_visible()
        detail.get_by_role("button", name="Remove").first.click()
        expect(detail.get_by_role("button", name="Pause")).to_have_count(0)
        schedules = tasks.locator("section").filter(has=page.get_by_role("heading", name="Schedules", exact=True))
        expect(schedules.get_by_text("No schedules")).to_be_visible(timeout=20000)
        self.assertTrue(page.evaluate(NO_OVERFLOW))

        # The dashboard reflects the work.
        self.open_page(page, nav, "Home")
        expect(page.locator("#dashboard-page")).to_contain_text("Customer ERP")

        # Dark mode keeps the layout.
        page.locator("#theme").click()
        expect(page.locator("html")).to_have_attribute("data-theme", re.compile("dark|light"))
        self.assertTrue(page.evaluate(NO_OVERFLOW))

        if page.locator("#account-toggle").is_visible():
            page.locator("#account-toggle").click()
        page.locator("#logout").click()
        expect(page.locator("#tenant-workspace")).to_be_hidden()
        if width == 360:
            self.verify_member_permissions(page, account, email, password)
        self.assertEqual(errors, [])

    def choose_task_agent(self, tasks, name):
        picker = tasks.locator("details.tk-agents")
        if not picker.evaluate("el => el.open"):
            picker.locator("summary").click()
        picker.get_by_placeholder("Search agents").fill(name)
        picker.get_by_role("button", name=re.compile(name)).first.click()

    def open_page(self, page, nav, name):
        # Phones show the full navigation in the slide-in menu.
        if page.locator("#menu-toggle").is_visible():
            page.locator("#menu-toggle").click()
        expect(nav.get_by_role("link", name="Home", exact=True)).to_be_visible()
        link, more = nav.get_by_role("link", name=name, exact=True), nav.get_by_role("button", name="More")
        if not link.is_visible() and more.is_visible():
            more.click()
        link.click()

    def verify_member_permissions(self, page, account, email, password):
        tenant, user = account["tenant_id"], account["user_id"]
        with connection() as db:
            db.execute("UPDATE memberships SET role='member' WHERE tenant_id=? AND user_id=?", (tenant, user))
        response = page.request.post(BASE + "/api/login", data={"email": email, "password": password})
        token = response.json()["access_token"]
        base = f"{BASE}/api/tenants/{tenant}"
        headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(page.request.post(f"{base}/control/stop", headers=headers).status, 403)
        self.assertEqual(page.request.get(f"{base}/members", headers=headers).status, 403)
        self.assertEqual(page.request.post(f"{base}/ai-plan/requests", headers=headers, data={"plan": "pro"}).status, 403)

    def verify_owner_can_change_role(self, page, team, tenant):
        email = uuid.uuid4().hex + "@example.test"
        identity.register(email, "browser-test-password", "Role change fixture")
        team.get_by_label("Teammate email").fill(email)
        team.get_by_role("button", name="Send invitation").click()
        code_field = team.get_by_label("Invitation link (also works as a code)")
        expect(code_field).to_be_visible()
        # A separate browser profile: the owner's sign-in is shared by every tab of its own profile.
        other = page.context.browser.new_context(viewport=page.viewport_size)
        recipient = other.new_page()
        try:
            recipient.goto(BASE + '/workspace')
            login = recipient.locator("#login")
            login.locator("[name=email]").fill(email)
            login.locator("[name=password]").fill("browser-test-password")
            login.get_by_role("button", name="Sign in").click()
            expect(recipient.locator("body")).to_have_attribute("data-signed-in", "true")
            if recipient.locator("#account-toggle").is_visible():
                recipient.locator("#account-toggle").click()
            recipient.get_by_text("Join an organization", exact=True).click()
            recipient.locator("#join-team").get_by_label("Invitation link or code").fill(code_field.input_value())
            recipient.get_by_role("button", name="Join organization").click()
            expect(recipient.locator("#tenant")).to_have_value(tenant)
        finally:
            other.close()
        team.get_by_role("button", name="Refresh team").click()
        row = team.locator("li").filter(has_text=email)
        expect(row.locator("strong")).to_have_text("member")
        page.once("dialog", lambda dialog: dialog.accept())
        row.get_by_label(f"Role for {email}").select_option("admin")
        expect(row.locator("strong")).to_have_text("admin")


if __name__ == "__main__":
    unittest.main()
