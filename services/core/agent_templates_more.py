"""More ready-made agents for the work businesses most often fall behind on.

Each agent follows the same autonomous loop as the others in Agent Builder: it
reads its sources on schedule, checks and plans on its own, then stops only for
approval before it acts, and reports back. The data here is the Aadhi sandbox;
connecting a system in Integrations replaces it.
"""
from datetime import date, timedelta


def _inr(value):
    from .agent_builder import _inr as fmt
    return fmt(value)


TEMPLATES = {
    "gst_compliance": {
        "name": "GST & Compliance Agent",
        "summary": "Tracks every statutory due date (GST, TDS, PF, ESI, advance tax), reconciles purchases against GSTR-2B and prepares each filing pack for approval.",
        "keywords": {"gst": 3, "gstr": 3, "tds": 3, "compliance": 3, "statutory": 3, "filing": 2, "filings": 2, "return": 1, "returns": 1,
                     "pf": 2, "esi": 2, "itc": 3, "2b": 2, "tax": 1, "taxes": 1, "deadline": 1, "deadlines": 1, "advance": 1},
        "sources": ["Purchase register (ERP)", "GSTR-2B download", "Payroll statutory deductions", "Statutory calendar"],
        "steps": [
            ("read", "Read registers", "Load the purchase register, the latest GSTR-2B and payroll deductions."),
            ("check", "Reconcile", "Match every purchase invoice with GSTR-2B and find input tax credit at risk."),
            ("plan", "Prepare filings", "Build the filing pack for each return due soon and draft supplier follow-ups."),
            ("approve", "Your approval", "You approve each filing pack and supplier message."),
            ("act", "Hand over (sandbox)", "Approved packs are marked ready for your accountant to file on the portal; follow-ups go to the sandbox outbox."),
            ("report", "Track", "Filed dates and supplier replies are tracked on the next run."),
        ],
        "action": "Approve", "action_done": "Ready to file (sandbox)",
    },
    "cashflow": {
        "name": "Cash Flow Agent",
        "summary": "Forecasts cash for the next 13 weeks from receivables, bills and payroll, warns before a shortfall and proposes what to chase or defer.",
        "keywords": {"cash": 3, "cashflow": 3, "flow": 1, "forecast": 2, "liquidity": 3, "runway": 3, "shortfall": 3, "balance": 1,
                     "working": 1, "capital": 1, "treasury": 3},
        "sources": ["Bank balance", "Accounts receivable", "Bills and vendor invoices", "Payroll calendar"],
        "steps": [
            ("read", "Read cash and commitments", "Load the bank balance, expected collections, bills and payroll."),
            ("check", "Forecast", "Project the balance week by week for 13 weeks and find the low points."),
            ("plan", "Propose actions", "Pick the invoices to chase and the payments that can safely move."),
            ("approve", "Your approval", "You approve the actions."),
            ("act", "Act (sandbox)", "Approved reminders go to the sandbox outbox; deferrals are noted for the bill agent."),
            ("report", "Re-forecast", "The forecast is refreshed on every run."),
        ],
        "action": "Approve action", "action_done": "Scheduled (sandbox)",
    },
    "sales_followup": {
        "name": "Sales Follow-up Agent",
        "summary": "Finds deals that have gone quiet, writes the right follow-up for each stage and queues them for approval so no lead is forgotten.",
        "keywords": {"sales": 3, "lead": 2, "leads": 3, "deal": 2, "deals": 3, "pipeline": 3, "crm": 3, "follow": 2, "followup": 3,
                     "prospect": 3, "prospects": 3, "quote": 1, "quotes": 1, "opportunity": 2, "opportunities": 2},
        "sources": ["CRM deals and contacts", "Email activity"],
        "steps": [
            ("read", "Read pipeline", "Load open deals, stages and the last contact date."),
            ("check", "Find quiet deals", "Spot deals with no contact for too long and deals close to their decision date."),
            ("plan", "Draft follow-ups", "Write a follow-up that fits each stage and next step."),
            ("approve", "Your approval", "You approve which messages go out."),
            ("act", "Send (sandbox outbox)", "Approved follow-ups are placed in the sandbox outbox. Nothing is emailed."),
            ("report", "Track replies", "Replies and stage changes are checked on the next run."),
        ],
        "action": "Send follow-up", "action_done": "Queued in sandbox outbox",
    },
    "support_triage": {
        "name": "Customer Support Agent",
        "summary": "Reads new support tickets, sorts them by topic and urgency, flags any about to miss the response time and drafts a reply for each.",
        "keywords": {"support": 3, "ticket": 3, "tickets": 3, "complaint": 3, "complaints": 3, "helpdesk": 3, "customer": 1,
                     "reply": 2, "replies": 2, "sla": 3, "queries": 2, "query": 2, "refund": 2, "refunds": 2, "service": 1},
        "sources": ["Help desk tickets", "Order and delivery status", "Refund policy"],
        "steps": [
            ("read", "Read tickets", "Load new and open tickets with order details."),
            ("check", "Triage", "Sort by topic and urgency and check each one against the response time."),
            ("plan", "Draft replies", "Write a reply for each ticket; refunds above your limit are held."),
            ("approve", "Your approval", "You approve the replies."),
            ("act", "Reply (sandbox)", "Approved replies are placed in the sandbox outbox. Nothing is sent to customers."),
            ("report", "Track", "Response times and reopened tickets are tracked."),
        ],
        "action": "Send reply", "action_done": "Queued in sandbox outbox",
    },
    "payroll_audit": {
        "name": "Payroll Check Agent",
        "summary": "Checks this month's payroll before it is released: unexplained pay jumps, shared bank accounts, people who have left and missing PF.",
        "keywords": {"payroll": 3, "salary": 3, "salaries": 3, "wages": 3, "employee": 1, "employees": 1, "payslip": 3, "payslips": 3,
                     "hr": 1, "pay": 1},
        "sources": ["Payroll register", "Employee master (joiners and leavers)", "Salary revisions"],
        "steps": [
            ("read", "Read payroll", "Load this month's payroll, last month's and the employee master."),
            ("check", "Audit", "Flag pay changes without a revision, shared bank accounts, paid leavers and missing PF."),
            ("plan", "Prepare the batch", "Clean salaries go into the release batch; flagged ones are held with the reason."),
            ("approve", "Your approval", "You approve the batch."),
            ("act", "Release (sandbox)", "Approved salaries are added to the sandbox release batch. No money moves."),
            ("report", "Record", "Every check and decision is kept in the audit log."),
        ],
        "action": "Release salary", "action_done": "Added to release batch (sandbox)",
    },
}

EXAMPLES = [
    {"title": "Never miss a GST or TDS date", "template": "gst_compliance",
     "text": "Track all our GST, TDS, PF and ESI due dates for the next 30 days, reconcile purchases with GSTR-2B, and prepare the filing packs for my approval every Monday at 10 am."},
    {"title": "See a cash crunch coming", "template": "cashflow",
     "text": "Every Monday, forecast our cash for the next 13 weeks, warn me if the balance will drop below ₹5 lakh, and propose which customers to chase or which payments to defer."},
    {"title": "Follow up every lead", "template": "sales_followup",
     "text": "Every day at 9 am, find sales deals in the CRM pipeline with no contact for a week, draft a follow-up for each one, and let me approve them before they go out."},
    {"title": "Answer customers faster", "template": "support_triage",
     "text": "Every day at 9 am and again on demand, triage new support tickets by urgency, flag anything about to miss the response time, draft replies, and hold refunds over ₹10,000 for me."},
    {"title": "Check payroll before release", "template": "payroll_audit",
     "text": "On the 28th of every month, check payroll for pay jumps without a revision, shared bank accounts, people who have left and missing PF before salaries are released."},
]

SETTINGS_KEYS = {"gst_compliance": {"window_days"}, "cashflow": {"min_balance"}, "sales_followup": {"stale_days"},
                 "support_triage": {"refund_limit"}, "payroll_audit": {"jump_percent"}}


def design_settings(template, limit, window):
    if template == "gst_compliance":
        return {"window_days": window or 30}, []
    if template == "cashflow":
        return {"min_balance": limit or 500_000}, [f"Warns when the forecast balance falls below {_inr(limit or 500_000)}."]
    if template == "sales_followup":
        return {"stale_days": window or 7}, []
    if template == "support_triage":
        return {"refund_limit": limit or 10_000}, [f"Refunds over {_inr(limit or 10_000)} are held for a separate decision.",
                                                   "With a helpdesk connected, it reads your real tickets and reports SLA breaches; "
                                                   "it changes nothing in the helpdesk."]
    if template == "payroll_audit":
        return {"jump_percent": 20}, ["Salaries with an unexplained change, a shared bank account or a leaver are held, never released."]
    return {}, []


# ---------------------------------------------------------------- GST and compliance

def _month_after(d, day):
    year, month = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return date(year, month, day)


def statutory_calendar(as_of, window):
    """Due dates for a monthly GST filer with employees, within the window."""
    end = as_of + timedelta(days=window)
    due = []
    for back in (1, 0):  # last month's and this month's period
        start = (as_of.replace(day=1) - timedelta(days=1)).replace(day=1) if back else as_of.replace(day=1)
        period = start.strftime("%b %Y")
        tds_day = date(start.year + (1 if start.month == 12 else 0), 1 if start.month == 12 else start.month + 1, 7)
        if start.month == 3:
            tds_day = date(start.year, 4, 30)
        due += [
            ("TDS deposit", period, tds_day, "Challan ITNS 281 for tax deducted in " + period),
            ("GSTR-1", period, _month_after(start, 11), "Outward supplies for " + period),
            ("PF and ESI", period, _month_after(start, 15), "Provident fund and ESI contributions for " + period),
            ("GSTR-3B", period, _month_after(start, 20), "Summary return and tax payment for " + period),
        ]
    for y in (as_of.year, as_of.year + 1):
        for m, label in ((6, "Q1"), (9, "Q2"), (12, "Q3"), (3, "Q4")):
            due.append(("Advance tax", f"{label} instalment", date(y, m, 15), "Advance income tax instalment"))
        for m, q in ((7, "Q1"), (10, "Q2"), (1, "Q3"), (5, "Q4")):
            due.append(("TDS return", f"{q} 24Q/26Q", date(y, m, 31), "Quarterly TDS statements"))
        due.append(("GSTR-9", f"FY {y - 1}-{str(y)[2:]}", date(y, 12, 31), "Annual GST return"))
    seen, out = set(), []
    for item in sorted(due, key=lambda x: x[2]):
        key = (item[0], item[1])
        if as_of <= item[2] <= end and key not in seen:
            seen.add(key)
            out.append(item)
    return out


def sample_purchase_register():
    # (invoice, supplier, GSTIN, taxable value, tax in books, tax in GSTR-2B or None when not uploaded)
    return [
        ("SI-4471", "Shakti Steel Traders", "27AABCS1429B1ZB", 482_000.0, 86_760.0, 86_760.0),
        ("SI-4480", "Prakash Packaging", "29AAGFP7765K1Z2", 96_500.0, 17_370.0, None),
        ("SI-4486", "Nova Logistics", "07AAACN3321D1ZQ", 58_000.0, 10_440.0, 6_960.0),
        ("SI-4490", "Vertex Electricals", "24AAFCV9022H1ZK", 135_200.0, 24_336.0, 24_336.0),
        ("SI-4495", "Sunrise Chemicals", "33AAKCS5521M1Z7", 211_000.0, 37_980.0, None),
    ]


def _gst_run(settings, as_of):
    window = settings.get("window_days", 30)
    items = []
    register = sample_purchase_register()
    at_risk = 0.0
    for inv, supplier, gstin, value, books, portal in register:
        if portal == books:
            continue
        gap = books - (portal or 0)
        at_risk += gap
        problem = "not uploaded by the supplier" if portal is None else f"uploaded with {_inr(portal)} tax instead of {_inr(books)}"
        items.append({"id": "ITC-" + inv, "title": supplier, "subtitle": f"Invoice {inv} {problem}", "category": "GSTR-2B mismatch",
                      "source": "GSTR-2B reconciliation", "amount": gap, "currency": "INR", "due_date": None,
                      "due_label": "Input tax credit at risk", "recommendation": "act", "reasons": [], "checks": [f"GSTIN {gstin}"],
                      "priority": "high" if gap > 20_000 else "normal", "to": f"accounts@{supplier.split()[0].lower()}.example",
                      "draft": (f"Dear {supplier} team, our invoice {inv} (taxable value {_inr(value)}) is {problem} in GSTR-2B. "
                                "Please upload or amend it in your next GSTR-1 so we can claim the credit. Thank you.")})
    for name, period, due, detail in statutory_calendar(as_of, window):
        days = (due - as_of).days
        blockers = []
        if name == "GSTR-3B" and at_risk:
            detail += f". {_inr(at_risk)} of input credit is not in GSTR-2B yet and is left out"
        if name == "GSTR-9":
            blockers.append("Needs your accountant's year-end sign-off")
        items.append({"id": f"{name}-{period}".replace(" ", "-"), "title": f"{name} · {period}", "subtitle": detail,
                      "category": "Filing", "source": "Statutory calendar", "amount": None,
                      "currency": None, "due_date": due.isoformat(),
                      "due_label": "Due today" if days == 0 else f"Due in {days} days",
                      "recommendation": "hold" if blockers else "act", "reasons": blockers,
                      "checks": ["Data complete"] + (["2B reconciled"] if name == "GSTR-3B" else []),
                      "priority": "high" if days <= 5 else "normal"})
    items.sort(key=lambda i: (i["category"] != "Filing", i["due_date"] or "9999"))
    filings = [i for i in items if i["category"] == "Filing"]
    return (f"{len(filings)} filings are due in the next {window} days; the nearest is {filings[0]['title']} "
            f"({filings[0]['due_label'].lower()}). " if filings else f"No filings are due in the next {window} days. ") + \
           (f"{_inr(at_risk)} of input tax credit is at risk on {len(items) - len(filings)} supplier invoices." if at_risk else "GSTR-2B matches the books."), \
        items, {"ready_total": at_risk}


# ---------------------------------------------------------------- cash flow

def _cashflow_run(settings, as_of):
    from .agent_builder import sample_bills, sample_receivables
    floor = settings.get("min_balance", 500_000)
    opening = 1_240_000.0
    weeks = [{"start": as_of + timedelta(days=7 * w), "in": 0.0, "out": 0.0} for w in range(13)]

    def week_of(day):
        n = (day - as_of).days // 7
        return weeks[max(0, min(12, n))]

    receivables = sample_receivables(as_of)
    for _, _, _, amount, due, dispute in receivables:
        if dispute:
            continue
        expected = max(date.fromisoformat(due), as_of) + timedelta(days=21)  # customers pay about three weeks late
        if (expected - as_of).days < 91:
            week_of(expected)["in"] += amount
    for bill in sample_bills(as_of):
        if not bill.get("duplicate_of"):
            week_of(date.fromisoformat(bill["due_date"]))["out"] += bill["amount"]
    payroll = 1_150_000.0
    day = as_of
    while (day - as_of).days < 91:
        if day.day == 1:
            week_of(day)["out"] += payroll
        day += timedelta(days=1)
    for w in weeks:
        w["in"] += 280_000.0  # steady weekly sales receipts
        w["out"] += 95_000.0  # running costs
    balance, low, low_week = opening, opening, weeks[0]["start"]
    for w in weeks:
        balance += w["in"] - w["out"]
        w["close"] = balance
        if balance < low:
            low, low_week = balance, w["start"]
    short = [w for w in weeks if w["close"] < floor]
    items = []
    for number, customer, contact, amount, due, dispute in sorted(receivables, key=lambda r: -r[3]):
        days = (as_of - date.fromisoformat(due)).days
        if dispute or days <= 0:
            continue
        items.append({"id": "CHASE-" + number, "title": f"Chase {customer}", "subtitle": f"Invoice {number}, {days} days overdue",
                      "category": "Collect sooner", "source": "Accounts receivable", "amount": amount, "currency": "INR",
                      "due_date": due, "due_label": f"Brings {_inr(amount)} forward", "recommendation": "act", "reasons": [],
                      "checks": ["No dispute"], "priority": "high" if short else "normal", "to": contact,
                      "draft": f"Dear {customer} team, invoice {number} for {_inr(amount)} is {days} days overdue. Could you confirm a payment date this week?"})
    if short:
        items.append({"id": "DEFER-SW-1231", "title": "Defer Northwind Cloud Suite renewal", "subtitle": "Ask to move the annual renewal by 30 days",
                      "category": "Pay later", "source": "Bills", "amount": 214_800.0, "currency": "INR", "due_date": None,
                      "due_label": "Keeps cash for 30 days", "recommendation": "act", "reasons": [], "checks": ["No late fee"], "priority": "normal"})
    first_short = short[0]["start"].isoformat() if short else None
    summary = (f"Cash today {_inr(opening)}. The forecast low is {_inr(low)} in the week of {low_week.isoformat()}. "
               + (f"The balance drops below your {_inr(floor)} floor from the week of {first_short}; "
                  f"{len(items)} actions would close the gap." if short else f"It stays above your {_inr(floor)} floor for 13 weeks."))
    return summary, items, {"ready_total": sum(i["amount"] for i in items), "forecast": [
        {"week": w["start"].isoformat(), "in": round(w["in"]), "out": round(w["out"]), "close": round(w["close"])} for w in weeks]}


# ---------------------------------------------------------------- sales follow-up

def sample_deals(as_of):
    d = lambda n: (as_of - timedelta(days=n)).isoformat()
    return [
        ("D-2051", "Meera Iyer", "Asha Retail Pvt Ltd", "meera@asharetail.example", "proposal", 1_850_000.0, d(9), "Waiting on revised quote"),
        ("D-2063", "Rohan Gupta", "Kaveri Foods", "rohan@kaverifoods.example", "qualified", 640_000.0, d(15), "Book a product demo"),
        ("D-2070", "Farah Khan", "Bluebay Hotels", "farah@bluebay.example", "negotiation", 2_400_000.0, d(4), "Asked for 18% discount"),
        ("D-2072", "Arjun Rao", "Deccan Motors", "arjun@deccanmotors.example", "proposal", 920_000.0, d(2), "Reviewing proposal"),
        ("D-2081", "Neha Joshi", "Lotus Pharma", "", "qualified", 380_000.0, d(21), "Find decision maker"),
        ("D-2085", "Vikram Shah", "Orbit Electronics", "vikram@orbit.example", "negotiation", 1_120_000.0, d(11), "Legal review of contract"),
    ]


def _sales_run(settings, as_of):
    stale = settings.get("stale_days", 7)
    lines = {"qualified": "Would a 30-minute demo next week help your team see how it fits? I can share two slots.",
             "proposal": "I wanted to check whether the proposal answers your questions, and whether anything should change before you decide.",
             "negotiation": "Can we set up a short call to close the open points and agree the next step?"}
    items = []
    for deal, person, company, email, stage, value, last, note in sample_deals(as_of):
        days = (as_of - date.fromisoformat(last)).days
        if days < stale:
            continue
        reasons = []
        if not email:
            reasons.append("No email on file for the contact")
        if "discount" in note.lower():
            reasons.append("Discount request needs your decision first")
        items.append({"id": deal, "title": f"{company} · {person}", "subtitle": f"{stage.title()} · {note}", "category": stage.title(),
                      "source": "CRM pipeline", "amount": value, "currency": "INR", "due_date": last,
                      "due_label": f"No contact for {days} days", "recommendation": "hold" if reasons else "act", "reasons": reasons,
                      "checks": ["Open deal"], "priority": "high" if value >= 1_000_000 else "normal", "to": email or None,
                      "draft": f"Hi {person.split()[0]}, {lines[stage]} Best regards."})
    items.sort(key=lambda i: (i["recommendation"] != "act", -i["amount"]))
    ready = [i for i in items if i["recommendation"] == "act"]
    return (f"{len(items)} deals worth {_inr(sum(i['amount'] for i in items))} have had no contact for {stale}+ days. "
            f"{len(ready)} follow-ups are drafted" + (f"; {len(items) - len(ready)} {'needs' if len(items) - len(ready) == 1 else 'need'} you first." if len(items) > len(ready) else ".")), items, {"ready_total": sum(i["amount"] for i in ready)}


# ---------------------------------------------------------------- support triage

TOPICS = {"Refund": ["refund", "money back", "return"], "Delivery": ["delivery", "delivered", "courier", "shipment", "late", "tracking"],
          "Billing": ["invoice", "charged", "bill", "payment", "gst"], "Technical": ["error", "not working", "crash", "login", "down", "bug"],
          "Account": ["password", "account", "email change", "access"]}
SLA_HOURS = {"urgent": 2, "high": 8, "normal": 24}


def sample_tickets():
    # (id, customer, subject, body, hours since opened, refund amount)
    return [
        ("T-9101", "Kiran Traders", "Site down after update", "Our ordering portal shows an error and nobody can log in. Urgent, we are losing orders.", 1.5, 0),
        ("T-9102", "Anita Desai", "Refund for damaged item", "The mixer arrived broken. I want a refund of ₹4,299.", 20, 4_299),
        ("T-9103", "Sri Balaji Stores", "Charged twice", "We were charged twice on invoice INV-30388. Please fix the payment.", 6, 0),
        ("T-9104", "Rahul Menon", "Where is my order?", "Tracking has not moved for 5 days. When will it be delivered?", 30, 0),
        ("T-9105", "Coastal Resorts", "Return of 40 chairs", "Please arrange return and refund of ₹1,86,000 for the bulk order.", 10, 186_000),
        ("T-9106", "Priya Nair", "Change account email", "Please change my account email to my new work address.", 3, 0),
    ]


def _support_run(settings, as_of):
    limit = settings.get("refund_limit", 10_000)
    replies = {"Refund": "We're sorry about this. We've started your refund and you'll get a confirmation within 2 working days.",
               "Delivery": "We've checked with the courier and will share the updated delivery date within a few hours.",
               "Billing": "We're checking the duplicate charge now; any extra amount will be reversed to the same payment method.",
               "Technical": "Our team is on it now. We'll update you within the hour with the fix or a workaround.",
               "Account": "We can help with that. For your security, please confirm the change from your registered email.",
               "General": "Thanks for writing to us. We're looking into this and will get back to you shortly."}
    items = []
    for tid, customer, subject, body, age, refund in sample_tickets():
        text = (subject + " " + body).lower()
        topic = next((t for t, words in TOPICS.items() if any(w in text for w in words)), "General")
        level = "urgent" if any(w in text for w in ("urgent", "down", "losing")) else "high" if topic in ("Billing", "Refund") else "normal"
        left = SLA_HOURS[level] - age
        reasons = [f"Refund {_inr(refund)} is over your {_inr(limit)} limit"] if refund > limit else []
        items.append({"id": tid, "title": f"{customer}: {subject}", "subtitle": body[:140], "category": topic, "source": "Help desk",
                      "amount": float(refund) or None, "currency": "INR" if refund else None, "due_date": None,
                      "due_label": ("Response time missed by %.0f h" % -left) if left < 0 else ("%.1f h left to respond" % left),
                      "recommendation": "hold" if reasons else "act", "reasons": reasons, "checks": [level.title() + " priority"],
                      "priority": "high" if level == "urgent" or left < 2 else "normal",
                      "draft": f"Hi {customer.split()[0]}, {replies[topic]} Ticket {tid}.", "overridable": bool(reasons)})
    order = {"high": 0, "normal": 1}
    items.sort(key=lambda i: (order[i["priority"]], i["recommendation"] != "act"))
    late = sum(1 for i in items if "missed" in i["due_label"])
    held = sum(1 for i in items if i["recommendation"] == "hold")
    first = sum(1 for i in items if i["priority"] == "high")
    summary = (f"{len(items)} open tickets: {first} need a reply first"
               + (f", {late} already past the response time" if late else "")
               + ". Replies are drafted for all; "
               + (f"{held} refund {'is' if held == 1 else 'are'} held for you." if held else "no refunds need you."))
    return summary, items, {}


# ---------------------------------------------------------------- payroll

def sample_payroll():
    # (id, name, net pay, last month's net, bank account, status, PF deducted, basic, revision on file)
    return [
        ("E-101", "Anil Kumar", 64_200.0, 64_200.0, "HDFC ••2281", "active", True, 32_000, False),
        ("E-102", "Sunita Rao", 88_900.0, 71_500.0, "ICICI ••9012", "active", True, 44_000, True),
        ("E-103", "Manoj Pillai", 52_400.0, 41_000.0, "SBI ••4410", "active", True, 26_000, False),
        ("E-104", "Deepa Menon", 47_800.0, 47_800.0, "SBI ••4410", "active", True, 24_000, False),
        ("E-105", "Ravi Teja", 39_600.0, 39_600.0, "Axis ••7781", "left on 30 Nov", True, 20_000, False),
        ("E-106", "Fatima Sheikh", 14_200.0, 14_200.0, "Kotak ••3320", "active", False, 12_500, False),
        ("E-107", "Gaurav Singh", 72_300.0, 70_900.0, "HDFC ••6614", "active", True, 36_000, False),
        ("E-108", "Lakshmi Iyer", 58_100.0, 58_100.0, "Yes ••1209", "active", True, 29_000, False),
    ]


def _payroll_run(settings, as_of):
    jump = settings.get("jump_percent", 20)
    rows = sample_payroll()
    accounts = {}
    for r in rows:
        accounts.setdefault(r[4], []).append(r[1])
    items = []
    for eid, name, net, last, bank, status, pf, basic, revised in rows:
        reasons = []
        change = (net - last) / last * 100 if last else 0
        if change > jump and not revised:
            reasons.append(f"Pay up {change:.0f}% on last month with no salary revision on file")
        if len(accounts[bank]) > 1:
            reasons.append("Bank account shared with " + ", ".join(n for n in accounts[bank] if n != name))
        if status != "active":
            reasons.append(f"Employee {status}; use full and final settlement instead")
        if not pf and basic <= 15_000:
            reasons.append("PF not deducted although basic pay is within the mandatory limit")
        items.append({"id": eid, "title": name, "subtitle": f"Net {_inr(net)} · {bank}", "category": "Salary", "source": "Payroll register",
                      "amount": net, "currency": "INR", "due_date": None,
                      "due_label": f"{change:+.0f}% vs last month" if change else "Same as last month",
                      "recommendation": "hold" if reasons else "act", "reasons": reasons,
                      "checks": ["Bank verified"] + (["Revision on file"] if revised else []), "priority": "high" if reasons else "normal"})
    items.sort(key=lambda i: (i["recommendation"] != "hold", i["title"]))
    ready = [i for i in items if i["recommendation"] == "act"]
    held = len(items) - len(ready)
    return (f"{len(items)} salaries checked. {len(ready)} are clean and ready to release ({_inr(sum(i['amount'] for i in ready))}); "
            f"{held} are held with a reason."), items, {"ready_total": sum(i["amount"] for i in ready), "held": held}


RUNNERS = {"gst_compliance": _gst_run, "cashflow": _cashflow_run, "sales_followup": _sales_run,
           "support_triage": _support_run, "payroll_audit": _payroll_run}
