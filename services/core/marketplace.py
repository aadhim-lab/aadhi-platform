"""Curated Aadhi Marketplace: Aadhi-managed packages, tenant installs and access requests.

Only packages whose workspace experience is implemented are installable ("available").
Everything else is listed honestly as "preview" and can only collect an access request.
"""
import html
import os
import re
import time
import uuid
from collections import defaultdict, deque

from . import accounts, mailer
from .identity import require_membership
from .storage import connection

CATEGORIES = ["ERP", "Finance", "CRM", "Customer Service", "HR", "Website", "App templates", "Integrations", "E-commerce",
              "Productivity", "Developer Tools", "Trading", "Education", "Healthcare", "IoT/Industrial", "Drone/Geospatial"]

PACKAGES = [
    {"id": "erp-operations", "name": "ERP Operations Agent", "category": "ERP", "status": "available",
     "kind": "Agent", "version": "1.0.0", "route": "/erp", "agent_ids": ["27"],
     "summary": "Reconciles purchase orders, receipts, invoices and stock, then tells you what to pay, hold, expedite and reorder.",
     "features": ["Three-way invoice match with price tolerance and duplicate detection",
                  "Overdue purchase orders and vendor on-time scorecard",
                  "Reorder suggestions net of incoming supply",
                  "Owner-approved plans, read-only analysis and a full audit trail",
                  "Requisition approval and CSV / report export"],
     "requirements": "Owner or admin approves each run. Works with CSV exports from any ERP.",
     "support": "Supported by Aadhi"},
    {"id": "app-builder", "name": "App Builder & Deploy Agent", "category": "Website", "status": "available",
     "kind": "Agent", "version": "1.0.0", "route": "/builder", "agent_ids": ["4"],
     "summary": "Describe a web app in plain language. The agent plans, builds, checks and publishes it to a live URL.",
     "features": ["Plan approval before anything is built",
                  "Live preview at desktop, tablet and mobile widths",
                  "Change requests create new versions you can compare",
                  "Static checks before publishing",
                  "One-click publish and take-offline"],
     "requirements": "Owner or admin publishes. Published apps run in a locked-down sandbox.",
     "support": "Supported by Aadhi"},
    {"id": "ai-browser", "name": "AI Browser", "category": "Productivity", "status": "available",
     "kind": "Tool", "version": "1.0.0", "route": "/browser", "agent_ids": [],
     "summary": "Open approved public pages in an isolated browser session and get page reports.",
     "features": ["Isolated session per task", "Private and internal addresses are blocked",
                  "Page reports kept with the session"],
     "requirements": "Public web pages only.", "support": "Supported by Aadhi"},
    {"id": "social-media", "name": "Social Media Agent", "category": "Productivity", "status": "available",
     "kind": "Agent", "version": "1.0.0", "route": "/social", "agent_ids": [],
     "summary": "Say what you want to post. The agent writes it for Facebook, Instagram and YouTube, makes the picture or the video, and posts it after your approval.",
     "features": ["A text for each network, in your language", "A picture for the post and a video for YouTube, or your own files",
                  "Post now or at a time you choose, up to 7 times from one request", "Can use lists from your connected systems, when you tick them"],
     "requirements": "Owner or admin connects the accounts and approves each post. Instagram needs a professional account linked to a Facebook Page.", "support": "Supported by Aadhi"},
    {"id": "tasks-schedules", "name": "Tasks & Schedules", "category": "Productivity", "status": "available",
     "kind": "Workflow", "version": "1.0.0", "route": "/tasks", "agent_ids": [],
     "summary": "Draft tasks, get an approved plan and run it now or on a schedule.",
     "features": ["Plan review and approval", "Recurring schedules", "Execution history and monitoring"],
     "requirements": "Owner or admin approves plans.", "support": "Supported by Aadhi"},
    {"id": "finance-autopilot", "name": "Finance Autopilot Pack", "category": "Finance", "status": "available",
     "kind": "Agent pack", "version": "1.0.0", "route": "/agent-builder?example=bill_pay", "agent_ids": [],
     "summary": "Six finance agents that run on their own schedule: bills, collections, cash flow, GST and compliance, spend audit and reordering.",
     "features": ["Bills paid on time with duplicate, spike and bank-change checks",
                  "Overdue customers chased with reminders that match the age of the debt",
                  "13-week cash forecast that warns before a shortfall",
                  "GST, TDS, PF and ESI calendar with GSTR-2B reconciliation",
                  "Autopilot for routine items within your limit; everything else waits for approval"],
     "requirements": "Owner or admin approves. Runs in the Aadhi sandbox until you connect your systems.",
     "support": "Supported by Aadhi"},
    {"id": "gst-compliance", "name": "GST & Compliance Agent", "category": "Finance", "status": "available",
     "kind": "Agent", "version": "1.0.0", "route": "/agent-builder?example=gst_compliance", "agent_ids": [],
     "summary": "Never miss a GST, TDS, PF, ESI or advance tax date, and know which supplier invoices put input credit at risk.",
     "features": ["Statutory calendar for the next 30 days", "Purchase register matched with GSTR-2B",
                  "Supplier follow-ups drafted for missing or wrong uploads", "Filing packs prepared for your accountant"],
     "requirements": "Owner or admin approves. Filing on the government portal stays with your accountant.",
     "support": "Supported by Aadhi"},
    {"id": "crm-pipeline", "name": "Sales Follow-up Agent", "category": "CRM", "status": "available",
     "kind": "Agent", "version": "1.0.0", "route": "/agent-builder?example=sales_followup", "agent_ids": ["26"],
     "summary": "Finds deals that have gone quiet and drafts the right follow-up for each stage, so no lead is forgotten.",
     "features": ["Quiet-deal detection by days since contact", "Stage-aware follow-up drafts",
                  "Discount requests held for your decision", "Autopilot for routine follow-ups"],
     "requirements": "Owner or admin approves messages.", "support": "Supported by Aadhi"},
    {"id": "support-agent", "name": "Customer Support Agent", "category": "Customer Service", "status": "available",
     "kind": "Agent", "version": "1.0.0", "route": "/agent-builder?example=support_triage", "agent_ids": [],
     "summary": "Sorts new tickets by topic and urgency, flags any about to miss the response time and drafts a reply for each.",
     "features": ["Topic and urgency triage", "Response-time tracking", "Reply drafts for every ticket",
                  "Refunds over your limit held for approval"],
     "requirements": "Owner or admin approves replies.", "support": "Supported by Aadhi"},
    {"id": "payroll-check", "name": "Payroll Check Agent", "category": "HR", "status": "available",
     "kind": "Agent", "version": "1.0.0", "route": "/agent-builder?example=payroll_audit", "agent_ids": [],
     "summary": "Checks payroll before release for unexplained pay jumps, shared bank accounts, paid leavers and missing PF.",
     "features": ["Pay change against salary revisions", "Shared bank account detection",
                  "Leavers routed to full and final settlement", "PF compliance check"],
     "requirements": "Owner or admin approves the release batch.", "support": "Supported by Aadhi"},
    {"id": "collections-agent", "name": "Collections Agent", "category": "Finance", "status": "available",
     "kind": "Agent", "version": "1.0.0", "route": "/agent-builder?example=collections", "agent_ids": [],
     "summary": "Chases overdue customers with reminders that match the age and size of each debt, and tells you who needs a call.",
     "features": ["Ageing buckets from your receivables", "Polite, firm and final reminder drafts",
                  "Large or disputed balances held for you", "Daily schedule with a summary of what was sent"],
     "requirements": "Owner or admin approves messages.", "support": "Supported by Aadhi"},
    {"id": "stock-reorder", "name": "Stock Reorder Agent", "category": "ERP", "status": "available",
     "kind": "Agent", "version": "1.0.0", "route": "/agent-builder?example=procurement", "agent_ids": [],
     "summary": "Watches stock against reorder levels and lead times, then prepares purchase requisitions before you run out.",
     "features": ["Reorder points net of open purchase orders", "Preferred supplier and last price on every line",
                  "Requisitions over your limit held for approval", "Runs every morning"],
     "requirements": "Owner or admin approves requisitions.", "support": "Supported by Aadhi"},
    {"id": "spend-audit", "name": "Spend Audit Agent", "category": "Finance", "status": "available",
     "kind": "Agent", "version": "1.0.0", "route": "/agent-builder?example=expense_audit", "agent_ids": [],
     "summary": "Finds unused software seats, duplicate subscriptions and out-of-policy expenses every week.",
     "features": ["Duplicate and unused subscriptions", "Out-of-policy expense claims", "Savings summary for finance"],
     "requirements": "Owner or admin approves cancellations.", "support": "Supported by Aadhi"},
    {"id": "cashflow-forecast", "name": "Cash Flow Forecast", "category": "Finance", "status": "available",
     "kind": "Agent", "version": "1.0.0", "route": "/agent-builder?example=cashflow", "agent_ids": [],
     "summary": "A rolling 13-week cash forecast from receivables, payables and payroll that warns you before a shortfall.",
     "features": ["13-week forecast chart", "Shortfall warnings with the week and amount", "Suggested actions to close the gap"],
     "requirements": "Read-only analysis.", "support": "Supported by Aadhi"},
    {"id": "agents-in-systems", "name": "Agents in Your Systems", "category": "Integrations", "status": "available",
     "kind": "Tool", "version": "1.0.0", "route": "/actions", "agent_ids": [],
     "summary": "Connect the ERP, CRM or portal you already use, even without an API. Agents prepare records, you approve, they are entered for you.",
     "features": ["Works with web apps through a signed-in session", "Records prepared and shown before entry",
                  "Approval before every write", "Notification when done"],
     "requirements": "An account in the system you connect.", "support": "Supported by Aadhi"},
    {"id": "integration-hub", "name": "Integration Hub & MCP", "category": "Integrations", "status": "available",
     "kind": "Tool", "version": "1.0.0", "route": "/integrations", "agent_ids": [],
     "summary": "Connect business systems (Zoho, Tally, SAP, Salesforce, HubSpot, Microsoft 365 and more) and use Aadhi from any MCP-capable AI client.",
     "features": ["Connector directory with per-tool permissions", "Encrypted credentials", "Aadhi MCP server with scoped tokens",
                  "Audit of every tool call"],
     "requirements": "Owner or admin connects systems.", "support": "Supported by Aadhi"},
    {"id": "crm-app-template", "name": "CRM App Template", "category": "App templates", "status": "available",
     "kind": "App template", "version": "1.0.0", "route": "/factory", "agent_ids": ["4"],
     "summary": "A ready sales CRM: companies, contacts, leads, a deal pipeline board and a dashboard, built and published by App Builder.",
     "features": ["Pipeline kanban by stage", "Activities with due dates", "Win rate and pipeline value dashboard", "Edit with change requests"],
     "requirements": "App Builder.", "support": "Supported by Aadhi"},
    {"id": "helpdesk-app-template", "name": "Helpdesk App Template", "category": "App templates", "status": "available",
     "kind": "App template", "version": "1.0.0", "route": "/factory", "agent_ids": ["4"],
     "summary": "Tickets with priority, SLA due dates and a board, plus a knowledge base and an SLA dashboard.",
     "features": ["Ticket board by status", "SLA breach tracking", "Knowledge articles"], "requirements": "App Builder.",
     "support": "Supported by Aadhi"},
    {"id": "erp-app-template", "name": "Small Business ERP Template", "category": "App templates", "status": "available",
     "kind": "App template", "version": "1.0.0", "route": "/factory", "agent_ids": ["4"],
     "summary": "Suppliers, items, purchase and sales orders, invoices and a stock value dashboard for a small manufacturer or trader.",
     "features": ["Purchase and sales orders", "Invoices with payment status", "Stock value and receivables dashboard"],
     "requirements": "App Builder.", "support": "Supported by Aadhi"},
    {"id": "doc-scanner", "name": "Document Scanner to Excel", "category": "Productivity", "status": "preview",
     "kind": "Solution", "version": "0.9", "route": None, "agent_ids": [],
     "summary": "Scan bills, invoices and forms with a phone camera; fields are extracted and saved to Excel or PDF.",
     "features": ["Camera capture on Android and iPhone", "Field extraction for invoices and receipts", "Export to Excel, CSV and searchable PDF"],
     "requirements": "Preview: request access.", "support": "Early access"},
    {"id": "trading-desk", "name": "Trading Desk Agent", "category": "Trading", "status": "preview",
     "kind": "Agent", "version": "0.9", "route": None, "agent_ids": [],
     "summary": "Paper-trading crypto and stock strategies with position limits and daily loss limits. Not investment advice.",
     "features": ["Paper trading first", "Risk limits per position and per day", "Every order approved or within your autopilot limit"],
     "requirements": "Preview: request access. Live trading needs your own broker account.", "support": "Early access"},
    {"id": "woocommerce-sync", "name": "WooCommerce & Shopify Sync", "category": "E-commerce", "status": "preview",
     "kind": "Integration", "version": "0.9", "route": None, "agent_ids": [],
     "summary": "Keep products, stock and orders in step between your store and your ERP or Tally.",
     "features": ["Product and price sync", "Stock updates", "Orders into your ERP"], "requirements": "Preview: request access.",
     "support": "Early access"},
    {"id": "storefront", "name": "Storefront Builder", "category": "E-commerce", "status": "preview",
     "kind": "Solution", "version": "0.9", "route": None, "agent_ids": [],
     "summary": "Product catalogue, cart and order pages generated and published by the App Builder.",
     "features": ["Catalogue and product pages", "Order capture", "Payment provider hand-off"],
     "requirements": "Preview: payments need a merchant account.", "support": "Early access"},
    {"id": "dev-tools", "name": "Code Review & QA Pack", "category": "Developer Tools", "status": "preview",
     "kind": "Agent pack", "version": "0.9", "route": None, "agent_ids": [],
     "summary": "Pull request review, test generation and release checks.",
     "features": ["PR review summaries", "Test case generation", "Release checklists"],
     "requirements": "Preview: request access.", "support": "Early access"},
    {"id": "education-suite", "name": "Education Suite", "category": "Education", "status": "preview",
     "kind": "Solution", "version": "0.9", "route": None, "agent_ids": [],
     "summary": "Course planning, assessment drafting and learner progress summaries.",
     "features": ["Lesson and course plans", "Assessment drafts", "Progress summaries"],
     "requirements": "Preview: request access.", "support": "Early access"},
    {"id": "healthcare-suite", "name": "Healthcare Operations Suite", "category": "Healthcare", "status": "preview",
     "kind": "Solution", "version": "0.9", "route": None, "agent_ids": [],
     "summary": "Appointment, inventory and billing operations for clinics. No clinical decisions.",
     "features": ["Appointment load summaries", "Pharmacy stock alerts", "Billing exceptions"],
     "requirements": "Preview: request access.", "support": "Early access"},
    {"id": "iot-industrial", "name": "IoT & Industrial Pack", "category": "IoT/Industrial", "status": "preview",
     "kind": "Solution", "version": "0.9", "route": None, "agent_ids": [],
     "summary": "Machine telemetry summaries, maintenance alerts and downtime reports.",
     "features": ["Telemetry summaries", "Maintenance alerts", "Downtime reports"],
     "requirements": "Preview: request access.", "support": "Early access"},
    {"id": "drone-ops", "name": "Drone Operations", "category": "Drone/Geospatial", "status": "preview",
     "kind": "Solution", "version": "0.9", "route": None, "agent_ids": [],
     "summary": "Mission planning checklists, survey reports and geospatial summaries.",
     "features": ["Mission checklists", "Survey report drafts", "Area summaries"],
     "requirements": "Preview: request access.", "support": "Early access"},
]
_BY_ID = {p["id"]: p for p in PACKAGES}
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,24}$")
_recent = defaultdict(deque)


def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS marketplace_installs (
            tenant_id TEXT NOT NULL REFERENCES tenants(id), package_id TEXT NOT NULL,
            installed_by TEXT NOT NULL, installed_at REAL NOT NULL,
            PRIMARY KEY (tenant_id, package_id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS access_requests (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL,
            company TEXT NOT NULL, interest TEXT NOT NULL, message TEXT NOT NULL,
            created_at REAL NOT NULL)""")


def catalogue():
    return {"categories": CATEGORIES, "packages": PACKAGES}


def package(package_id):
    if package_id not in _BY_ID:
        raise LookupError("Package not found")
    return _BY_ID[package_id]


def installed(user_id, tenant_id):
    with connection() as db:
        require_membership(db, user_id, tenant_id)
        rows = db.execute("SELECT package_id, installed_at FROM marketplace_installs WHERE tenant_id=? "
                          "ORDER BY installed_at", (tenant_id,)).fetchall()
    return [{"package_id": r["package_id"], "installed_at": r["installed_at"]} for r in rows if r["package_id"] in _BY_ID]


def install(user_id, tenant_id, package_id):
    item = package(package_id)
    if item["status"] != "available":
        raise ValueError("This package is in preview. Request access instead.")
    with connection() as db:
        if require_membership(db, user_id, tenant_id) not in ("owner", "admin"):
            raise PermissionError("Only owners and admins install packages")
        exists = db.execute("SELECT 1 FROM marketplace_installs WHERE tenant_id=? AND package_id=?",
                            (tenant_id, package_id)).fetchone()
        if not exists:
            db.execute("INSERT INTO marketplace_installs VALUES (?,?,?,?)",
                       (tenant_id, package_id, user_id, time.time()))
    return {"package_id": package_id, "route": item["route"], "installed": True}


def uninstall(user_id, tenant_id, package_id):
    package(package_id)
    with connection() as db:
        if require_membership(db, user_id, tenant_id) not in ("owner", "admin"):
            raise PermissionError("Only owners and admins remove packages")
        db.execute("DELETE FROM marketplace_installs WHERE tenant_id=? AND package_id=?", (tenant_id, package_id))
    return {"package_id": package_id, "installed": False}


def _clean(value, field, limit, required=True):
    text = (value or "").strip() if isinstance(value, str) or value is None else None
    if text is None or (required and not text) or len(text) > limit:
        raise ValueError(f"Check the {field} field")
    return text


def request_access(body, client="anonymous", now=None):
    """Store a demo or early-access request. Simple per-client rate limit: 5 per 10 minutes."""
    now = time.time() if now is None else now
    window = _recent[client]
    while window and now - window[0] > 600:
        window.popleft()
    if len(window) >= 5:
        raise OverflowError("Too many requests. Try again in a few minutes.")
    if _clean(body.get("website"), "website", 200, required=False):
        raise ValueError("Request rejected")  # honeypot field filled in by bots
    kind = body.get("kind") if body.get("kind") in ("demo", "early_access", "contact", "quote") else "demo"
    name = _clean(body.get("name"), "name", 120)
    email = _clean(body.get("email"), "email", 254)
    if not EMAIL.match(email):
        raise ValueError("Enter a valid work email")
    company = _clean(body.get("company"), "company", 160)
    interest = _clean(body.get("interest"), "interest", 80, required=False) or "Platform"
    if kind == "early_access" and interest not in _BY_ID:
        raise ValueError("Unknown package")
    message = _clean(body.get("message"), "message", 2000, required=False)
    request_id = uuid.uuid4().hex
    with connection() as db:
        db.execute("INSERT INTO access_requests VALUES (?,?,?,?,?,?,?,?)",
                   (request_id, kind, name, email.lower(), company, interest, message, now))
    window.append(now)
    contact = os.environ.get("AADHI_BILLING_CONTACT", "admin@aadhi.io")
    if kind == "quote" and contact:
        mailer.send(contact, f"Quote requested: {' '.join(company.split())} ({' '.join(interest.split())})", "Quote requested on the website", [
            f"<b>{html.escape(name)}</b> of <b>{html.escape(company)}</b> ({html.escape(email)}) asked for a quote for <b>{html.escape(interest)}</b>.",
            html.escape(message or "No details given."),
        ], kind="website_quote_request")
    return {"id": request_id, "received": True}


def list_requests(user_id, tenant_id):
    """Demo and quote requests hold other companies' contact details, so only Aadhi operators read them."""
    with connection() as db:
        if require_membership(db, user_id, tenant_id) != "owner":
            raise PermissionError("Owner only")
        email = db.execute("SELECT email FROM users WHERE id=?", (user_id,)).fetchone()["email"]
    if not accounts.is_platform_admin(email):
        raise PermissionError("Platform administrator required")
    with connection() as db:
        rows = db.execute("SELECT id,kind,name,email,company,interest,message,created_at FROM access_requests "
                          "ORDER BY created_at DESC LIMIT 200").fetchall()
    return [dict(r) for r in rows]
