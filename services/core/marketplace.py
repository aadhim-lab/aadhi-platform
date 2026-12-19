"""Curated Aadhi Marketplace: Aadhi-managed packages, tenant installs and access requests.

Only packages whose workspace experience is implemented are installable ("available").
Everything else is listed honestly as "preview" and can only collect an access request.
"""
import re
import time
import uuid
from collections import defaultdict, deque

from .identity import require_membership
from .storage import connection

CATEGORIES = ["ERP", "Finance", "CRM", "Customer Service", "HR", "Website", "E-commerce", "Productivity", "Developer Tools",
              "Education", "Healthcare", "IoT/Industrial", "Drone/Geospatial"]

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
    kind = body.get("kind") if body.get("kind") in ("demo", "early_access", "contact") else "demo"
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
    return {"id": request_id, "received": True}


def list_requests(user_id, tenant_id):
    """Platform operators read requests through their own tenant's owner role (single-operator MVP)."""
    with connection() as db:
        if require_membership(db, user_id, tenant_id) != "owner":
            raise PermissionError("Owner only")
        rows = db.execute("SELECT id,kind,name,email,company,interest,message,created_at FROM access_requests "
                          "ORDER BY created_at DESC LIMIT 200").fetchall()
    return [dict(r) for r in rows]
