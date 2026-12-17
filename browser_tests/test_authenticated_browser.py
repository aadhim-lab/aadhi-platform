import json
import os
import re
import uuid
import unittest
from pathlib import Path
from zipfile import ZipFile
from unittest.mock import patch
from services.core import artifacts, identity, runtime
from playwright.sync_api import sync_playwright, expect
from services.core.storage import connection

BASE=os.environ.get("AADHI_TEST_URL","http://127.0.0.1:18081")

class AuthenticatedBrowserTests(unittest.TestCase):
    def test_browser_session_journey(self):
        with sync_playwright() as p:
            browser=p.chromium.launch()
            try:
                for width in (360,768,1024,1440):
                    with self.subTest(width=width):
                        context=browser.new_context(viewport={"width":width,"height":900})
                        context.add_init_script("try{if(!localStorage.getItem('aadhi-workspace-theme'))localStorage.setItem('aadhi-workspace-theme','light')}catch(e){}")  # tests start from a saved light preference; dark is the default for new visitors
                        try:
                            page=context.new_page()
                            errors=[]
                            page.on("pageerror",lambda error:errors.append(str(error)))
                            page.goto(BASE+'/workspace')
                            expect(page.get_by_role("heading", name="Welcome to AADHI")).to_be_visible()
                            navigation = page.get_by_role("navigation", name="Workspace", exact=True)
                            overview = navigation.get_by_role("link", name="Overview", exact=True)
                            expect(overview.locator("svg")).to_have_attribute("aria-hidden", "true")
                            expect(overview.locator("svg")).to_have_attribute("focusable", "false")
                            self.assertTrue(page.evaluate("""async () => {
                                const faces = await document.fonts.load('650 16px Inter');
                                return faces.some(face => face.family === 'Inter' && face.status === 'loaded')
                                    && getComputedStyle(document.body).fontFamily.startsWith('Inter');
                            }"""))
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            Path("test-reports").mkdir(exist_ok=True)
                            page.screenshot(path=f"test-reports/onboarding-{width}.png", full_page=True)
                            email=uuid.uuid4().hex+"@example.test"
                            password="browser-test-password"
                            register=page.locator("#register")
                            register.locator("[name=tenant_name]").fill("Browser acceptance")
                            register.locator("[name=email]").fill(email)
                            register.locator("[name=password]").fill(password)
                            with page.expect_response(lambda response: response.url.endswith("/api/register")) as registration:
                                register.get_by_role("button").click()
                            account = registration.value.json()
                            expect(page.locator("#account-status")).to_have_text("Account created. Sign in to continue.")
                            runs_url = re.compile(r"/api/tenants/[^/]+/runs$")
                            page.route(runs_url, lambda route: route.fulfill(status=503))
                            login=page.locator("#login")
                            expect(login.locator("[name=email]")).to_have_value(email)
                            expect(login.locator("[name=password]")).to_be_focused()
                            login.locator("[name=password]").fill(password)
                            login.get_by_role("button").click()
                            page.get_by_role("link", name="AI Hub", exact=True).click()
                            expect(page.get_by_role("heading", name="Universal AI Hub")).to_be_visible()
                            expect(page.locator("#hub-model-status")).to_have_text("AI assistant is disabled by the administrator.")
                            page.get_by_role("link", name="Workspace", exact=True).click()
                            expect(page.get_by_role("heading", name="Welcome to AADHI")).to_be_visible()
                            expect(page.locator("#workspace-summary-metrics article")).to_have_count(4)
                            expect(page.locator("#workspace-execution-total")).to_have_text("0")
                            expect(page.locator("#workspace-recent-runs")).to_contain_text("No activity yet.")
                            expect(page.locator("#workspace-usage-count")).to_contain_text("0 of")
                            expect(page.locator(".control-panel")).to_be_hidden()
                            page.get_by_role("link", name="Team", exact=True).click()
                            team = page.locator(".team-panel")
                            expect(team).to_contain_text(email)
                            expect(team.locator("li strong")).to_have_text("owner")
                            expect(team.get_by_role("heading", name="Invite teammates")).to_be_visible()
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            Path("test-reports").mkdir(exist_ok=True)
                            page.screenshot(path=f"test-reports/settings-access-{width}.png")
                            if width == 360:
                                self.verify_owner_can_change_role(page, team, account["tenant_id"])
                            page.get_by_role("link", name="Control Tower", exact=True).click()
                            tower=page.locator(".control-panel")
                            expect(tower).to_contain_text("Automation enabled")
                            page.get_by_role("link", name="Execution Monitoring", exact=True).click()
                            expect(page).to_have_url(re.compile(r"/runs$"))
                            expect(tower).to_be_hidden()
                            expect(page.get_by_role("status").filter(has_text="Runs unavailable")).to_be_visible()
                            page.unroute(runs_url)
                            page.get_by_role("button", name="Refresh runs").click()
                            expect(page.get_by_text("No execution runs yet.")).to_be_visible()
                            page.once("dialog", lambda dialog: dialog.accept())
                            page.get_by_role("button", name="Emergency stop").click()
                            expect(tower).to_contain_text("Automation stopped")
                            page.get_by_role("button", name="Resume automation").click()
                            expect(tower).to_contain_text("Automation enabled")
                            page.get_by_role("link", name="Control Tower", exact=True).click()
                            expect(tower.locator(".control-metrics article")).to_have_count(5)
                            expect(tower.locator(".control-metrics article").filter(has_text="Browser sessions (all)").locator("strong")).to_have_text("0")
                            page.get_by_role("button", name="AI assistant").click()
                            expect(page.get_by_role("dialog")).to_be_visible()
                            page.get_by_role("button", name="Close assistant").click()
                            self.verify_recurring_schedule(page, tower, account)
                            if width == 1440:
                                self.verify_procurement_receipts(page)
                                self.verify_invoice_match(page)
                            page.get_by_role("link", name="AI Browser", exact=True).click()
                            expect(tower).to_be_hidden()
                            panel=page.locator(".browser-panel")
                            expect(panel).to_contain_text("No browser sessions yet.")
                            panel.get_by_role("button",name="Reserve session").click()
                            expect(panel.locator(".browser-session")).to_have_count(1)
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
                            page.get_by_role("link", name="Control Tower", exact=True).click()
                            page.locator("#logout").click()
                            expect(page.locator("#tenant-workspace")).to_be_hidden()
                            expect(panel).to_have_count(0)
                            expect(tower).to_have_count(0)
                            if width == 360:
                                self.verify_member_permissions(page, account, email, password)
                            self.assertEqual(errors,[])
                        finally:
                            context.close()
            finally:
                browser.close()

    def verify_procurement_receipts(self, page):
        run, result = self.run_business_sample(
            page, "Use purchase-order receipts sample", "Procurement Management Agent", "31", "PO-100",
        )
        self.assertEqual(result["counts"], {"open": 1, "over_received": 1})
        self.assertEqual([(line["outstanding"], line["excess"]) for line in result["records"]], [(3, 0), (0, 1)])
        run.screenshot(path="test-reports/procurement-receipts-1440.png")

    def verify_invoice_match(self, page):
        run, result = self.run_business_sample(
            page, "Use invoice three-way match sample", "Finance & Accounting Agent", "29", "FIN-100",
        )
        self.assertEqual(result["counts"], {"matched": 1, "exception": 1})
        self.assertEqual(result["records"][1]["issues"], ["invoice_exceeds_receipts", "unit_price_mismatch"])
        self.assertEqual(result["records"][1]["price_variance_minor"], 250)
        run.screenshot(path="test-reports/finance-invoice-match-1440.png")

    def run_business_sample(self, page, sample, agent, agent_id, order):
        page.get_by_role("link", name="Tasks & schedules", exact=True).click()
        drafts = page.locator("#draft")
        if drafts.locator("textarea").input_value().strip():
            page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name=sample, exact=True).click()
        expect(drafts.locator("#draft-agent")).to_have_text(f"Selected agent: {agent}")
        expect(drafts.locator("textarea")).to_have_value(re.compile(re.escape(order)))
        drafts.get_by_role("button", name="Save task draft").click()
        task = page.locator(".task-card").filter(has_text=order)
        expect(task.get_by_label("Planning mode")).to_have_value(agent_id)
        task.get_by_role("button", name="Generate plan").click()
        plan = task.locator(".plan-detail")
        expect(plan.locator(".plan-flow strong")).to_have_text(agent)
        plan.get_by_role("button", name="Approve", exact=True).click()
        with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/execute")) as queued:
            plan.get_by_role("button", name="Queue execution").click()
        run_id = queued.value.json()["id"]
        self.assertTrue(runtime.run_once())
        page.get_by_role("link", name="Execution Monitoring", exact=True).click()
        monitor = page.locator(".run-panel")
        monitor.get_by_label("Run status").select_option("")
        monitor.get_by_label("Find a run").fill(run_id)
        run = monitor.locator(".run-card").filter(has=page.get_by_role("heading", name=run_id, exact=True))
        expect(run.locator(".run-state")).to_have_text("succeeded")
        run.get_by_text("View step results", exact=True).click()
        return run, json.loads(run.locator("pre").inner_text())

    def verify_recurring_schedule(self, page, tower, account):
        page.get_by_role("link", name="Tasks & schedules", exact=True).click()
        drafts = page.locator("#draft")
        page.get_by_role("button", name="Use inventory reconciliation sample").click()
        expect(drafts.locator("#draft-agent")).to_have_text("Selected agent: Inventory Management Agent")
        expect(drafts.locator("textarea")).to_have_value(re.compile(r"SKU-001"))
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        page.screenshot(path=f"test-reports/inventory-agent-sample-{page.viewport_size['width']}.png")
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="Use statistics sample").click()
        expect(drafts.locator("textarea")).to_have_value("[1,2,3]")
        expect(drafts.locator("#draft-agent")).to_have_text("Selected agent: Data Analytics Agent")
        drafts.get_by_role("button", name="Save task draft").click()
        page.get_by_label("Planning mode").select_option("56")
        with page.expect_response(lambda response: (
            response.url.endswith("/plans") and response.request.method == "POST"
        )) as response:
            page.get_by_role("button", name="Generate plan").click()
        self.assertEqual(response.value.status, 201)
        plan_id = response.value.json()["id"]
        plan_section = page.locator(".plan-detail")
        expect(plan_section.locator(".plan-flow li")).to_have_count(1)
        expect(plan_section.locator(".plan-flow strong")).to_have_text("Data Analytics Agent")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        Path("test-reports").mkdir(exist_ok=True)
        plan_section.screenshot(path=f"test-reports/automation-plan-{page.viewport_size['width']}.png")
        plan_section.locator(":scope > summary").click()
        expect(plan_section.get_by_role("button", name="Download plan JSON")).to_be_hidden()
        plan_section.locator(":scope > summary").click()
        with page.expect_download() as exported:
            plan_section.get_by_role("button", name="Download plan JSON").click()
        self.assertEqual(json.loads(exported.value.path().read_text())["id"], plan_id)
        plan_section.get_by_text("Edit as new revision", exact=True).click()
        editor = plan_section.locator(".revision-editor")
        editor.get_by_role("button", name="Add step").click()
        second = editor.get_by_role("group", name="Step 2")
        second.get_by_label(re.compile(r"^Agent")).select_option("56")
        second.get_by_label("Task input").fill("[4, 5, 6]")
        second.get_by_role("button", name="Move up").click()
        expect(editor.get_by_role("group", name="Step 1").get_by_label("Task input")).to_have_value("[4, 5, 6]")
        first = editor.get_by_role("group", name="Step 1")
        first.get_by_label(re.compile(r"^Agent")).select_option("55")
        first.get_by_label("Task input").fill('{"records":[{"sales":4},{"sales":6},{"sales":8}],"columns":["sales"]}')
        second.get_by_text("Connect earlier output").click()
        second.get_by_label("Source step").select_option("0")
        second.get_by_label("Projected column").fill("sales")
        second.get_by_role("button", name="Use column output").click()
        expect(second.get_by_label("Task input")).to_have_value('{"from_step":0,"column":"sales"}')
        editor.get_by_role("button", name="Add step").click()
        third = editor.get_by_role("group", name="Step 3")
        third.get_by_label(re.compile(r"^Agent")).select_option("57")
        third.get_by_text("Connect earlier output").click()
        third.get_by_label("Source step").select_option("0")
        third.get_by_label("Projected column").fill("sales")
        third.get_by_label("Forecast periods").fill("2")
        third.get_by_role("button", name="Use column output").click()
        expect(third.get_by_label("Task input")).to_have_value('{"from_step":0,"column":"sales","periods":2}')
        editor.screenshot(path=f"test-reports/plan-revision-{page.viewport_size['width']}.png")
        with page.expect_response(lambda response: response.url.endswith("/revisions")) as revised:
            editor.get_by_role("button", name="Save for review").click()
        self.assertEqual(revised.value.status, 201)
        self.assertEqual(revised.value.json()["steps"][1]["task"], '{"from_step":0,"column":"sales"}')
        revision_id = revised.value.json()["id"]
        revision = page.locator(f'.plan-detail[data-plan-id="{revision_id}"]')
        expect(revision.locator(".plan-connected-input")).to_have_text([
            "Input from step 1 · Column: sales",
            "Input from step 1 · Column: sales · Forecast periods: 2",
        ])
        revision.get_by_text("Edit as new revision", exact=True).click()
        saved_forecast = revision.get_by_role("group", name="Step 3")
        saved_forecast.get_by_text("Connect earlier output").click()
        expect(saved_forecast.get_by_label("Source step")).to_have_value("0")
        expect(saved_forecast.get_by_label("Projected column")).to_have_value("sales")
        expect(saved_forecast.get_by_label("Forecast periods")).to_have_value("2")
        revision.get_by_text("Edit as new revision", exact=True).click()
        expect(revision.locator(".plan-flow")).to_have_attribute("data-layout", "canvas")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        revision.screenshot(path=f"test-reports/connected-plan-{page.viewport_size['width']}.png")
        if page.viewport_size["width"] == 1440:
            page.locator("#theme").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.screenshot(path="test-reports/automation-studio-dark-1440.png", full_page=True)
            page.locator("#theme").click()
        original = page.locator(f'.plan-detail[data-plan-id="{plan_id}"]')
        original.get_by_role("button", name="Approve", exact=True).click()
        page.get_by_label("Repeat every (minutes)").fill("15")
        page.get_by_role("button", name="Create schedule").click()
        schedules = page.locator(".schedule-panel")
        expect(schedules).to_contain_text("Every 15 min")
        expect(schedules).to_contain_text(plan_id)
        count = tower.locator(".control-metrics article").filter(has_text="Schedules").locator("strong")
        expect(count).to_have_text("1")
        expect(tower.locator(".tower-schedules li")).to_have_count(1)

        schedules.get_by_role("button", name="Pause schedule").click()
        expect(schedules.get_by_text("Paused", exact=True)).to_be_visible()
        expect(tower.locator(".tower-schedules li")).to_have_count(0)
        expect(count).to_have_text("1")
        schedules.screenshot(path=f"test-reports/schedule-paused-{page.viewport_size['width']}.png")
        schedules.get_by_role("button", name="Resume schedule").click()
        expect(schedules.get_by_text("Active", exact=True)).to_be_visible()
        expect(tower.locator(".tower-schedules li")).to_have_count(1)

        page.once("dialog", lambda dialog: dialog.accept())
        schedules.get_by_role("button", name="Remove schedule").click()
        expect(schedules).to_contain_text("No recurring schedules yet.")
        expect(count).to_have_text("0")
        page.get_by_role("link", name="Control Tower", exact=True).click()
        expect(tower.get_by_text("No upcoming schedules.")).to_be_visible()
        page.get_by_role("link", name="Tasks & schedules", exact=True).click()
        page.get_by_role("button", name="Queue execution").click()
        expect(page.locator("#account-status")).to_have_text("Execution queued")
        page.get_by_role("link", name="Control Tower", exact=True).click()
        watch = tower.locator(".tower-activity-row")
        expect(watch).to_contain_text("queued")
        run_id = watch.locator("strong").inner_text()
        watch.click()
        expect(page.get_by_label("Find a run")).to_have_value(run_id)
        expect(page.get_by_label("Run status")).to_have_value("queued")
        self.assertTrue(runtime.run_once())
        page.get_by_role("link", name="Execution Monitoring", exact=True).click()
        monitor = page.locator(".run-panel")
        monitor.get_by_label("Run status").select_option("")
        expect(monitor.locator(".run-card .run-state")).to_have_text("succeeded")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        Path("test-reports").mkdir(exist_ok=True)
        page.screenshot(path=f"test-reports/execution-monitoring-{page.viewport_size['width']}.png")
        monitor.get_by_text("View step results", exact=True).click()
        expect(monitor.locator("pre")).to_contain_text('"mean": 2')
        page.get_by_role("link", name="Control Tower", exact=True).click()
        expect(tower.locator(".tower-chart-center strong")).to_have_text("1")
        expect(tower.locator(".tower-chart")).to_have_css(
            "background-image", re.compile(r"conic-gradient")
        )
        expect(tower.get_by_role("button", name="View succeeded runs")).to_contain_text("1")
        tower.get_by_role("button", name="Refresh overview").click()
        expect(tower.locator(".tower-live")).to_contain_text("Last updated")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        page.locator("#theme").click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        page.screenshot(path=f"test-reports/customer-control-tower-dark-{page.viewport_size['width']}.png", full_page=True)
        page.locator("#theme").click()
        tower.get_by_role("button", name=f"Inspect run {run_id}").click()
        expect(monitor.get_by_label("Find a run")).to_have_value(run_id)
        expect(monitor.locator(".run-card .run-state")).to_have_text("succeeded")
        page.get_by_role("link", name="Control Tower", exact=True).click()
        tower.get_by_role("button", name="View failed runs").click()
        expect(monitor.get_by_label("Run status")).to_have_value("failed")
        expect(monitor).to_contain_text("No failed runs.")
        monitor.get_by_label("Run status").select_option("succeeded")
        expect(monitor).to_contain_text("succeeded")

        self.verify_application_bundle(page, account, plan_id)

        revision.get_by_role("button", name="Approve", exact=True).click()
        with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/execute")) as queued:
            revision.get_by_role("button", name="Queue execution").click()
        run_id = queued.value.json()["id"]
        for step in range(3):
            self.assertTrue(runtime.run_once())
        page.get_by_role("link", name="Execution Monitoring", exact=True).click()
        forecast_run = monitor.locator(".run-card").filter(has=page.get_by_role("heading", name=run_id, exact=True))
        expect(forecast_run.locator(".run-state")).to_have_text("succeeded")
        run_search = monitor.get_by_label("Find a run")
        run_search.fill("this-run-does-not-exist")
        expect(monitor.get_by_text("No loaded runs match this search.")).to_be_visible()
        run_search.fill(revision_id)
        expect(monitor.locator(".run-card")).to_have_count(1)
        expect(forecast_run).to_be_visible()
        expect(forecast_run).to_contain_text("Completed steps: 3")
        forecast_run.get_by_text("View step results", exact=True).click()
        result = forecast_run.locator("pre").nth(2)
        expect(result).to_contain_text('"forecast"')
        self.assertEqual(json.loads(result.inner_text())["forecast"], [10.0, 12.0])
        with page.expect_download() as evidence:
            forecast_run.get_by_role("button", name="Download run evidence").click()
        payload = json.loads(evidence.value.path().read_text())
        self.assertEqual(payload["run_id"], run_id)
        self.assertEqual(payload["plan_id"], revision_id)
        self.assertEqual(payload["results"][2]["forecast"], [10.0, 12.0])
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        forecast_run.screenshot(path=f"test-reports/forecast-run-{page.viewport_size['width']}.png")
        page.get_by_role("link", name="Workspace", exact=True).click()
        expect(page.locator("#workspace-execution-total")).to_have_text("2")
        expect(page.locator("#workspace-execution-chart")).to_have_css("background-image", re.compile(r"conic-gradient"))
        recent_entry = page.locator("#workspace-recent-runs").get_by_role("button", name=f"Inspect run {run_id}")
        expect(recent_entry).to_be_visible()
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        if page.viewport_size["width"] == 1440:
            page.locator("#theme").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.screenshot(path="test-reports/workspace-dashboard-dark-1440.png")
            page.locator("#theme").click()
        recent_entry.click()
        expect(forecast_run).to_be_visible()
        expect(monitor.locator(".run-card")).to_have_count(1)

    def verify_application_bundle(self, page, account, plan_id):
        tenant, user = account["tenant_id"], account["user_id"]
        markup = ('<h1>Generated preview</h1><details><summary>Options</summary>'
                  '<label for="sample">Sample field</label><input id="sample">'
                  '</details><script>document.title="Script ran"</script>')
        with patch.object(artifacts, "blueprint", return_value={"title": "Preview"}), patch.object(
            artifacts, "source", return_value={"files": {
                "index.html": markup,
                "src/components/header.js": 'export const title = "Preview";\n',
            }}
        ):
            bundle = artifacts.create(user, tenant, plan_id)
        artifacts.record_validation(user, tenant, bundle["id"], {
            "digest": bundle["digest"], "status": "static_passed",
            "scope": "static_structure_only", "exit_code": 0,
        })
        page.get_by_role("link", name="Tasks & schedules", exact=True).click()
        artifact_post = re.compile(r"/plans/[^/]+/artifacts$")
        page.route(artifact_post, lambda route: route.fulfill(status=201, json=bundle))
        try:
            page.get_by_role("button", name="Generate application source").click()
            expect(page).to_have_url(re.compile(r"/applications$"))
        finally:
            page.unroute(artifact_post)
        panel = page.get_by_role("heading", name="Generated applications", exact=True).locator("..")
        expect(page.get_by_role("button", name="CRM Application", exact=False)).to_be_visible()
        expect(page.locator("#factory-bundle-count")).to_have_text("1")
        expect(page.locator("#factory-passed-count")).to_have_text("1")
        spotlight = page.get_by_role("region", name="Source generation status")
        expect(spotlight.get_by_role("status")).to_have_text("Passed")
        expect(spotlight).to_contain_text(bundle["id"][:8])
        expect(spotlight.get_by_role("list")).to_contain_text("Static validation passed")
        activity = page.get_by_role("table", name="Source bundle activity")
        expect(activity.get_by_text("Passed", exact=True)).to_be_visible()
        validation_filter = page.get_by_label("Filter bundle activity")
        validation_filter.select_option("validation_failed")
        expect(activity).to_have_count(0)
        expect(page.locator("#factory-activity-status")).to_have_text("No bundles match this validation state.")
        expect(page.locator("#factory-passed-count")).to_have_text("1")
        validation_filter.select_option("static_passed")
        expect(activity.get_by_text("Passed", exact=True)).to_be_visible()
        activity.get_by_role("button", name=f'Inspect source bundle {bundle["id"]}').click()
        expect(panel).to_contain_text(bundle["id"])
        expect(panel).to_contain_text(bundle["digest"])
        expect(panel).to_contain_text("Static structure passed")
        expect(page.get_by_role("list", name="Application generation steps").locator("li")).to_have_count(4)
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        Path("test-reports").mkdir(exist_ok=True)
        page.screenshot(path=f"test-reports/application-factory-{page.viewport_size['width']}.png", full_page=True)
        if page.viewport_size["width"] == 1440:
            original_theme = page.locator("html").get_attribute("data-theme")
            if original_theme != "dark":
                page.locator("#theme").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.screenshot(path="test-reports/application-factory-dark-1440.png", full_page=True)
            if original_theme != "dark":
                page.locator("#theme").click()
        archive_url = f"{BASE}/api/tenants/{tenant}/artifacts/{bundle['id']}/archive"
        with page.expect_response(archive_url) as archive_response, page.expect_download() as archive_download:
            panel.get_by_role("button", name="Download source ZIP").click()
        self.assertEqual(archive_response.value.headers["content-type"], "application/zip")
        self.assertEqual(archive_response.value.headers["cache-control"], "no-store")
        self.assertEqual(archive_download.value.suggested_filename, f"aadhi-source-{bundle['id']}.zip")
        with ZipFile(archive_download.value.path()) as archive:
            self.assertEqual(set(archive.namelist()), {"index.html", "src/components/header.js"})
            self.assertEqual(archive.read("index.html").decode(), markup)
            self.assertEqual(archive.read("src/components/header.js"), b'export const title = "Preview";\n')
        self.assertEqual(page.request.get(archive_url).status, 401)
        panel.locator("summary").filter(has_text=re.compile(r"^index\.html$")).click()
        expect(panel.locator("pre:visible")).to_have_text(markup)
        with page.expect_download() as downloaded:
            panel.get_by_role("button", name="Download file").click()
        self.assertEqual(downloaded.value.suggested_filename, "index.html")
        self.assertEqual(downloaded.value.path().read_text(), markup)
        panel.get_by_text("src/", exact=True).click()
        panel.get_by_text("components/", exact=True).click()
        nested = panel.locator("details.bundle-file").filter(has_text="header.js")
        nested.locator("summary").filter(has_text=re.compile(r"^header\.js$")).click()
        expect(nested.locator("pre")).to_have_text('export const title = "Preview";')
        with page.expect_download() as nested_download:
            nested.get_by_role("button", name="Download file").click()
        self.assertEqual(nested_download.value.suggested_filename, "header.js")
        self.assertEqual(nested_download.value.path().read_text(), 'export const title = "Preview";\n')
        expect(panel.get_by_role("heading", name="Generated preview")).to_have_count(0)
        panel.get_by_text("Open static application preview", exact=True).click()
        iframe = panel.locator('iframe[title="Static application preview"]')
        expect(iframe).to_have_attribute("sandbox", "")
        preview = iframe.content_frame
        expect(preview.get_by_role("heading", name="Generated preview")).to_be_visible()
        expect(preview.locator("script")).to_have_count(0)
        preview.get_by_text("Options", exact=True).click()
        preview.get_by_label("Sample field").fill("Preview input")
        expect(preview.get_by_label("Sample field")).to_have_value("Preview input")
        panel.get_by_label("Preview width").select_option("mobile")
        expect(panel.locator(".preview-stage")).to_have_attribute("data-viewport", "mobile")
        self.assertLessEqual(iframe.bounding_box()["width"], 360)
        expect(preview.get_by_label("Sample field")).to_have_value("Preview input")
        panel.get_by_role("button", name="Reset preview").click()
        preview.get_by_text("Options", exact=True).click()
        expect(preview.get_by_label("Sample field")).to_have_value("")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        if page.viewport_size["width"] == 1440:
            panel.locator(".bundle-preview").screenshot(path="test-reports/application-static-preview-1440.png")
        with patch.object(artifacts, "blueprint", return_value={"title": "Previous preview"}), patch.object(
            artifacts, "source", return_value={"files": {
                "index.html": "<h1>Old preview</h1>",
                "old.js": "// Old file",
            }}
        ):
            baseline = artifacts.create(user, tenant, plan_id)
        panel.get_by_role("button", name="Refresh applications").click()
        activity.get_by_role("button", name=f'Inspect source bundle {bundle["id"]}').click()
        expect(panel.get_by_label("Compare with bundle")).to_have_value(baseline["id"])
        panel.get_by_role("button", name="Compare files").click()
        changes = panel.get_by_role("list", name="Source file changes")
        expect(changes.locator("li")).to_have_count(3)
        expect(changes.locator("li").filter(has_text="index.html")).to_contain_text("Modified")
        expect(changes.locator("li").filter(has_text="old.js")).to_contain_text("Removed")
        expect(changes.locator("li").filter(has_text="src/components/header.js")).to_contain_text("Added")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        panel.locator(".bundle-comparison").screenshot(
            path=f"test-reports/application-source-comparison-{page.viewport_size['width']}.png"
        )
        change = "Update the preview title"
        with patch.object(artifacts, "revise_source", return_value={"index.html": "<h1>Revised preview</h1>"}):
            revision = artifacts.create(user, tenant, plan_id, base_id=bundle["id"], change_request=change)
        endpoint = re.compile(r"/plans/[^/]+/artifacts/[^/]+/revisions$")
        page.route(endpoint, lambda route: route.fulfill(status=201, json=revision))
        try:
            editor = panel.locator(f'[data-artifact-id="{bundle["id"]}"]')
            editor.get_by_label("Describe a source change").fill(change)
            with page.expect_request(endpoint) as submitted, page.expect_response(endpoint) as generated:
                editor.get_by_role("button", name="Generate revised source").click()
            self.assertEqual(submitted.value.post_data_json, {"change_request": change})
            self.assertEqual(generated.value.status, 201)
        finally:
            page.unroute(endpoint)
        revision_card = panel.locator(f'[data-artifact-id="{revision["id"]}"]')
        expect(revision_card).to_contain_text(f"Revised from {bundle['id']}")
        expect(revision_card).to_contain_text(change)
        expect(revision_card).to_contain_text("Static structure passed")
        revision_card.get_by_text("Open static application preview", exact=True).click()
        expect(revision_card.locator("iframe").content_frame.get_by_role("heading", name="Revised preview")).to_be_visible()
        revision_card.screenshot(path=f"test-reports/application-source-revision-{page.viewport_size['width']}.png")
        if page.viewport_size["width"] == 1440:
            self.verify_source_restore(page, panel, activity, user, tenant, plan_id, bundle, revision)
        page.get_by_role("button", name="CRM Application", exact=False).click()
        expect(page).to_have_url(re.compile(r"/tasks$"))
        expect(page.locator("#description")).to_have_value(re.compile(r"^Plan a CRM application"))

    def verify_source_restore(self, page, panel, activity, user, tenant, plan_id, bundle, revision):
        active_url = f"{BASE}/api/tenants/{tenant}/plans/{plan_id}/artifacts/{revision['id']}/active-preview"
        self.assertEqual(page.request.put(active_url).status, 401)
        current = panel.locator(f'[data-artifact-id="{revision["id"]}"]')
        current.get_by_role("button", name="Set as active static preview").click()
        expect(current.get_by_text("Active static preview", exact=True)).to_be_visible()
        current.get_by_role("button", name="Open active preview").click()
        expect(current.locator("iframe").content_frame.get_by_role("heading", name="Revised preview")).to_be_visible()
        original = artifacts.get(user, tenant, bundle["id"])
        revised = artifacts.get(user, tenant, revision["id"])
        url = f"{BASE}/api/tenants/{tenant}/plans/{plan_id}/artifacts/{bundle['id']}/restore"
        self.assertEqual(page.request.post(url).status, 401)
        activity.get_by_role("button", name=f'Inspect source bundle {bundle["id"]}').click()
        source = panel.locator(f'[data-artifact-id="{bundle["id"]}"]')
        page.once("dialog", lambda dialog: dialog.accept())
        with page.expect_response(lambda response: response.url == url and response.request.method == "POST") as restored:
            source.get_by_role("button", name="Restore as new version").click()
        self.assertEqual(restored.value.status, 201)
        result = restored.value.json()
        self.assertNotIn(result["id"], (bundle["id"], revision["id"]))
        self.assertEqual(result["digest"], original["digest"])
        saved = artifacts.get(user, tenant, result["id"])
        self.assertEqual(saved["files"], original["files"])
        self.assertEqual(saved["base_id"], bundle["id"])
        self.assertEqual(artifacts.get(user, tenant, revision["id"]), revised)
        card = panel.locator(f'[data-artifact-id="{result["id"]}"]')
        expect(card).to_contain_text("Restored this source bundle as a new version")
        expect(card).to_contain_text("Static structure passed")
        card.get_by_role("button", name="Set as active static preview").click()
        expect(card.get_by_text("Active static preview", exact=True)).to_be_visible()
        expect(current.get_by_text("Active static preview", exact=True)).to_have_count(0)
        panel.get_by_role("button", name="Refresh applications").click()
        expect(card.get_by_text("Active static preview", exact=True)).to_be_visible()
        active = [row["id"] for row in artifacts.list_artifacts(user, tenant) if row["active_preview"]]
        self.assertEqual(active, [result["id"]])
        expect(current.get_by_role("button", name="Open active preview")).to_have_count(0)
        card.get_by_role("button", name="Open active preview").click()
        expect(card.locator("iframe")).to_have_attribute("sandbox", "")
        expect(card.locator("iframe").content_frame.get_by_role("heading", name="Generated preview")).to_be_visible()
        card.screenshot(path="test-reports/application-source-restore-1440.png")
        previous = artifacts.list_validations(user, tenant, result["id"])
        url = f"{BASE}/api/tenants/{tenant}/artifacts/{result['id']}/validations"
        self.assertEqual(page.request.post(url).status, 401)
        with page.expect_response(lambda response: response.url == url and response.request.method == "POST") as checked:
            card.get_by_role("button", name="Run static checks").click()
        self.assertEqual(checked.value.status, 201)
        report = checked.value.json()
        self.assertEqual(report["status"], "static_passed")
        self.assertEqual(report["digest"], saved["digest"])
        self.assertEqual(report["scope"], "static_structure_only")
        reports = artifacts.list_validations(user, tenant, result["id"])
        self.assertEqual(len(reports), len(previous) + 1)
        self.assertIn(report["id"], [row["id"] for row in reports])
        expect(card.get_by_text("Static structure passed", exact=False)).to_have_count(len(reports))
        card.screenshot(path="test-reports/application-static-retest-1440.png")
        with patch.object(artifacts, "blueprint", return_value={"title": "Invalid fixture"}), patch.object(
            artifacts, "source", return_value={"files": {"index.html": "<h1>Fixture</h1>", "data.json": "{"}}
        ):
            invalid = artifacts.create(user, tenant, plan_id)
        panel.get_by_role("button", name="Refresh applications").click()
        invalid_card = panel.locator(f'[data-artifact-id="{invalid["id"]}"]')
        invalid_card.get_by_role("button", name="Inspect bundle").click()
        invalid_url = f"{BASE}/api/tenants/{tenant}/artifacts/{invalid['id']}/validations"
        with page.expect_response(lambda response: response.url == invalid_url and response.request.method == "POST") as checked:
            invalid_card.get_by_role("button", name="Run static checks").click()
        self.assertEqual(checked.value.status, 201)
        failed = checked.value.json()
        self.assertEqual(failed["status"], "validation_failed")
        self.assertEqual(failed["exit_code"], 1)
        issues = [{"file": "data.json", "message": "Invalid JSON", "line": 1, "column": 2}]
        self.assertEqual(failed["issues"], issues)
        self.assertEqual(artifacts.list_validations(user, tenant, invalid["id"])[0]["issues"], issues)
        expect(invalid_card.get_by_role("list", name="Static check findings")).to_have_text(
            "data.json (line 1, column 2) · Invalid JSON"
        )
        invalid_card.screenshot(path="test-reports/application-static-findings-1440.png")

    def verify_member_permissions(self, page, account, email, password):
        tenant, user = account["tenant_id"], account["user_id"]
        with connection() as db:
            db.execute("UPDATE memberships SET role='member' WHERE tenant_id=? AND user_id=?", (tenant, user))
        login = page.locator("#login")
        login.locator("[name=email]").fill(email)
        login.locator("[name=password]").fill(password)
        with page.expect_response(lambda response: response.url.endswith("/api/login")) as response:
            login.get_by_role("button", name="Sign in").click()
        token = response.value.json()["access_token"]
        expect(page.locator("#tenant option:checked")).to_contain_text("(member)")
        expect(page.locator(".team-panel")).to_have_count(0)
        expect(page.get_by_role("button", name="Emergency stop")).to_have_count(0)
        expect(page.get_by_role("button", name="Resume automation")).to_have_count(0)
        page.get_by_role("link", name="Tasks & schedules", exact=True).click()
        page.get_by_role("button", name="View plans").click()
        expect(page.get_by_text("Plan: approved", exact=True)).to_have_count(2)
        expect(page.get_by_role("button", name="Queue execution")).to_have_count(0)
        expect(page.get_by_role("button", name="Generate application source")).to_have_count(0)

        base = f"{BASE}/api/tenants/{tenant}"
        headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(page.request.post(f"{base}/control/stop", headers=headers).status, 403)
        self.assertEqual(page.request.get(f"{base}/members", headers=headers).status, 403)
        page.get_by_role("link", name="AI Browser", exact=True).click()
        panel = page.locator(".browser-panel")
        panel.get_by_role("button", name="Reserve session").click()
        expect(panel.get_by_role("button", name="Close session")).to_have_count(1)
        page.get_by_role("link", name="Control Tower", exact=True).click()
        page.get_by_role("button", name="Sign out").click()
        expect(panel).to_have_count(0)
        self.assertEqual(page.request.get(f"{base}/browser/sessions", headers=headers).status, 401)

    def verify_owner_can_change_role(self, page, team, tenant):
        email = uuid.uuid4().hex + "@example.test"
        identity.register(email, "browser-test-password", "Role change fixture")
        team.get_by_label("Teammate email").fill(email)
        team.get_by_role("button", name="Create invitation").click()
        code_field = team.get_by_label("Invitation code")
        expect(code_field).to_be_visible()
        revoke = team.get_by_role("button", name=f"Revoke invitation for {email}")
        expect(revoke).to_be_visible()
        page.once("dialog", lambda dialog: dialog.accept())
        revoke.click()
        expect(revoke).to_have_count(0)
        expect(code_field).to_be_hidden()
        team.get_by_role("button", name="Create invitation").click()
        expect(code_field).to_be_visible()
        recipient = page.context.new_page()
        try:
            recipient.goto(BASE+'/workspace')
            login = recipient.locator("#login")
            login.locator("[name=email]").fill(email)
            login.locator("[name=password]").fill("browser-test-password")
            login.get_by_role("button", name="Sign in").click()
            recipient.get_by_text("Join an organization", exact=True).click()
            recipient.locator("#join-team").get_by_label("Invitation code").fill(code_field.input_value())
            recipient.get_by_role("button", name="Join organization").click()
            expect(recipient.locator("#tenant")).to_have_value(tenant)
        finally:
            recipient.close()
        team.get_by_role("button", name="Refresh team").click()
        row = team.locator("li").filter(has_text=email)
        expect(row.locator("strong")).to_have_text("member")
        page.once("dialog", lambda dialog: dialog.accept())
        row.get_by_role("button", name=f"Change {email} to admin").click()
        expect(row.locator("strong")).to_have_text("admin")
        page.once("dialog", lambda dialog: dialog.accept())
        row.get_by_role("button", name=f"Change {email} to member").click()
        expect(row.locator("strong")).to_have_text("member")
        team.get_by_text("Team access history", exact=True).click()
        expect(team.get_by_text("Invitation revoked: " + email, exact=False)).to_be_visible()
        expect(team.get_by_text("Role changed: " + email + " (member → admin)", exact=False)).to_be_visible()
