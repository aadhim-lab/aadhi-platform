"""Plans, quote requests, payments and invoices.

Aadhi shows no prices. A customer asks for a quote for a plan; the operator is emailed, agrees the
amount with the customer, and marks the order paid with the amount received. That activates the plan
and numbers the invoice.

Orders placed while prices were public can still be settled: a Razorpay payment link through its
signed return URL or webhook, and a direct UPI payment through its reference (UTR).
"""
import hashlib
import hmac
import html
import json
import os
import time
import urllib.parse
import uuid

from . import accounts, identity, mailer, notifications
from .storage import connection

def gst_percent():
    try:
        return float(os.environ.get("AADHI_BILLING_GST_PERCENT", "18"))
    except ValueError:
        return 18.0


def catalogue():
    """The plans on offer. They carry no price: customers request a quote."""
    return {
        "pro": {
            "name": "Aadhi Professional", "for": "Teams", "tagline": "Put agents on your team.",
            "features": ["Premium models (Claude, GPT, DeepSeek) through Aadhi", "5,000 AI requests a day",
                         "Unlimited agents, schedules and apps", "Dev, test and production environments", "Email support"],
        },
        "business": {
            "name": "Aadhi Business", "for": "Growing companies", "tagline": "Run every department.",
            "features": ["Everything in Professional", "25 team members with roles", "Custom domains for published apps",
                         "Priority builds and agent runs", "Priority support"],
        },
        "enterprise": {
            "name": "Aadhi Enterprise", "for": "Large organizations", "tagline": "Make Aadhi your own.",
            "features": ["Dedicated or private models", "Single sign-on and data residency", "SLA and named support engineer",
                         "Invoice billing and purchase orders"],
        },
    }


def upi_details():
    vpa = os.environ.get("AADHI_UPI_VPA", "").strip()
    return {"vpa": vpa, "name": os.environ.get("AADHI_UPI_NAME", "Aadhi").strip()} if vpa else None


def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS billing_orders (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            plan TEXT NOT NULL,
            cycle TEXT NOT NULL,
            amount BIGINT NOT NULL,
            tax BIGINT NOT NULL,
            total BIGINT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'INR',
            method TEXT NOT NULL,
            status TEXT NOT NULL,
            gateway_ref TEXT,
            payment_ref TEXT,
            payment_url TEXT,
            invoice_no TEXT,
            billing_name TEXT,
            billing_gstin TEXT,
            billing_address TEXT,
            note TEXT,
            created_by TEXT NOT NULL,
            created_at BIGINT NOT NULL,
            paid_at BIGINT,
            confirmed_by TEXT)""")
        db.execute("CREATE INDEX IF NOT EXISTS billing_orders_tenant ON billing_orders(tenant_id,created_at)")


def _require(db, uid, tenant, permission="billing"):
    role = identity.require_membership(db, uid, tenant)
    if not identity.can(role, permission):
        raise PermissionError("Owner, admin or billing role required")
    return role


def overview(uid, tenant):
    with connection() as db:
        role = identity.require_membership(db, uid, tenant)
        orders = [dict(r) for r in db.execute(
            """SELECT id,plan,cycle,amount,tax,total,currency,method,status,payment_ref,payment_url,invoice_no,created_at,paid_at
               FROM billing_orders WHERE tenant_id=? ORDER BY created_at DESC LIMIT 50""", (tenant,))]
    for order in orders:
        if order["status"] != "pending" or order["method"] != "gateway":
            order["payment_url"] = None
    return {"subscription": accounts.describe(tenant), "plans": catalogue(),
            "can_manage": identity.can(role, "billing"), "orders": orders,
            "contact": os.environ.get("AADHI_BILLING_CONTACT", "admin@aadhi.io")}


def request_quote(uid, tenant, plan, cycle, billing=None):
    """Record a customer's request for a quote and tell the operator. The amount is agreed with the customer."""
    if plan not in catalogue() or cycle not in ("monthly", "yearly"):
        raise ValueError("Choose a plan and billing period")
    billing = billing or {}
    order_id = "AAD" + time.strftime("%y%m%d") + uuid.uuid4().hex[:8].upper()
    now = int(time.time())
    with connection() as db:
        _require(db, uid, tenant)
        email = db.execute("SELECT email FROM users WHERE id=?", (uid,)).fetchone()["email"]
        org = db.execute("SELECT name FROM tenants WHERE id=?", (tenant,)).fetchone()["name"]
        db.execute("""INSERT INTO billing_orders(id,tenant_id,plan,cycle,amount,tax,total,method,status,billing_name,billing_gstin,
                      billing_address,note,created_by,created_at) VALUES (?,?,?,?,0,0,0,'quote','quote_requested',?,?,?,?,?,?)""",
                   (order_id, tenant, plan, cycle,
                    (billing.get("name") or org)[:200], (billing.get("gstin") or "")[:20] or None,
                    (billing.get("address") or "")[:500] or None, (billing.get("note") or "")[:1000] or None, uid, now))
        accounts.record(db, tenant, uid, "quote_requested", f"{order_id} {plan} {cycle}")
    name = catalogue()[plan]["name"]
    contact = os.environ.get("AADHI_BILLING_CONTACT", "admin@aadhi.io")
    if contact:
        mailer.send(contact, f"Quote requested: {' '.join(org.split())} ({name}, {cycle})", "Quote requested", [
            f"<b>{html.escape(org)}</b> ({html.escape(email)}) asked for a quote for <b>{name}</b>, billed {cycle}.",
            f"Request {order_id}. Billing name: {html.escape(billing.get('name') or org)}. GSTIN: {html.escape(billing.get('gstin') or 'not given')}.",
            f"Note: {html.escape(billing.get('note') or 'none')}",
        ], ("Open billing admin", f"{mailer.public_url()}/admin"), kind="quote_request", tenant=tenant)
    mailer.send(email, "We received your request for a quote", "Quote request received", [
        f"Thanks. Our team will email you a quote for <b>{name}</b> within one business day. Your request number is <b>{order_id}</b>.",
        "Your workspace stays as it is meanwhile. If your trial is about to end, we will extend it while we prepare the quote.",
    ], kind="quote_request_ack", tenant=tenant)
    return {"id": order_id, "plan": plan, "cycle": cycle, "method": "quote", "status": "quote_requested"}


def upi_payload(order_id, total):
    upi = upi_details()
    params = {"pa": upi["vpa"], "pn": upi["name"], "am": f"{total / 100:.2f}", "cu": "INR", "tn": f"Aadhi {order_id}", "tr": order_id}
    uri = "upi://pay?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    qr = None
    try:
        import segno
        qr = segno.make(uri, error="m").svg_data_uri(scale=6, border=2)
    except Exception:  # noqa: BLE001 - the app link still works without the QR image
        qr = None
    return {"uri": uri, "qr": qr, "vpa": upi["vpa"], "name": upi["name"], "amount": total}


def submit_upi_reference(uid, tenant, order_id, reference):
    reference = (reference or "").strip()
    if not 6 <= len(reference) <= 40 or not reference.replace("-", "").isalnum():
        raise ValueError("Enter the 12-digit UPI reference (UTR) from your payment app")
    with connection() as db:
        _require(db, uid, tenant)
        changed = db.execute("""UPDATE billing_orders SET payment_ref=?,status='verifying' WHERE id=? AND tenant_id=?
                                AND method='upi' AND status IN ('pending','verifying')""", (reference, order_id, tenant)).rowcount
        if not changed:
            raise LookupError("Order not found")
        accounts.record(db, tenant, uid, "upi_reference_submitted", f"{order_id} {reference}")
    contact = os.environ.get("AADHI_BILLING_CONTACT", "admin@aadhi.io")
    if contact:
        mailer.send(contact, f"Confirm UPI payment {order_id}", "UPI payment to confirm", [
            f"Order <b>{order_id}</b> reports a UPI payment with reference <b>{reference}</b>.",
            "Check your bank statement, then mark the order paid in the billing admin.",
        ], ("Open billing admin", f"{mailer.public_url()}/admin"), kind="upi_confirm", tenant=tenant)
    return {"status": "verifying"}


def verify_return(params):
    """Check the signature Razorpay adds to the return URL, then apply the payment."""
    secret = os.environ.get("RAZORPAY_KEY_SECRET", "")
    fields = ("razorpay_payment_link_id", "razorpay_payment_link_reference_id", "razorpay_payment_link_status", "razorpay_payment_id")
    if not secret or not all(params.get(f) for f in fields):
        raise PermissionError("Invalid payment return")
    payload = "|".join(params[f] for f in fields)
    expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, params.get("razorpay_signature", "")):
        raise PermissionError("Payment signature mismatch")
    if params["razorpay_payment_link_status"] != "paid":
        return {"status": params["razorpay_payment_link_status"], "order": params["razorpay_payment_link_reference_id"]}
    return mark_paid(params["razorpay_payment_link_reference_id"], params["razorpay_payment_id"], gateway_ref=params["razorpay_payment_link_id"])


def handle_webhook(raw_body, signature):
    secret = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "")
    if not secret:
        raise PermissionError("Webhook not configured")
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature or ""):
        raise PermissionError("Webhook signature mismatch")
    event = json.loads(raw_body)
    if event.get("event") != "payment_link.paid":
        return {"ignored": event.get("event")}
    link = event["payload"]["payment_link"]["entity"]
    payment = event["payload"].get("payment", {}).get("entity", {})
    return mark_paid(link["reference_id"], payment.get("id") or link["id"], gateway_ref=link["id"])


def _invoice_number(db):
    prefix = "AADHI/" + time.strftime("%Y") + "/"
    count = db.execute("SELECT COUNT(*) AS n FROM billing_orders WHERE invoice_no LIKE ?", (prefix + "%",)).fetchone()["n"]
    return f"{prefix}{count + 1:05d}"


def mark_paid(order_id, payment_ref, gateway_ref=None, confirmed_by=None):
    """Apply a payment once: activate or extend the plan, number the invoice and tell the payer."""
    now = int(time.time())
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        order = db.execute("SELECT * FROM billing_orders WHERE id=?", (order_id,)).fetchone()
        if not order:
            raise LookupError("Order not found")
        if gateway_ref and order["gateway_ref"] and order["gateway_ref"] != gateway_ref:
            raise PermissionError("Payment does not match this order")
        if order["status"] == "paid":
            return {"status": "paid", "order": order_id, "invoice_no": order["invoice_no"]}
        invoice = _invoice_number(db)
        db.execute("UPDATE billing_orders SET status='paid',paid_at=?,payment_ref=COALESCE(?,payment_ref),invoice_no=?,confirmed_by=? WHERE id=?",
                   (now, payment_ref, invoice, confirmed_by, order_id))
        ends = accounts.activate_paid(db, order["tenant_id"], "enterprise" if order["plan"] == "enterprise" else order["plan"],
                                      order["cycle"], confirmed_by)
        notifications.notify(db, order["tenant_id"], "success", "Payment received. Thank you!",
                             f"Invoice {invoice}. Your plan is active until {time.strftime('%d %b %Y', time.gmtime(ends))}.", "/billing")
        payer = db.execute("SELECT email FROM users WHERE id=?", (order["created_by"],)).fetchone()
    if payer:
        mailer.send(payer["email"], f"Payment received: invoice {invoice}", "Payment received", [
            f"We received <b>₹{order['total'] / 100:,.2f}</b> for order {order_id}. Your invoice number is <b>{invoice}</b>.",
            f"Your plan is active until <b>{time.strftime('%d %b %Y', time.gmtime(ends))}</b>. "
            "You can view and print the invoice from the billing page at any time.",
        ], ("View invoice", f"{mailer.public_url()}/billing"), kind="payment_received", tenant=order["tenant_id"])
    return {"status": "paid", "order": order_id, "invoice_no": invoice, "active_until": ends}


def invoice(uid, tenant, order_id):
    with connection() as db:
        identity.require_membership(db, uid, tenant)
        order = db.execute("SELECT * FROM billing_orders WHERE id=? AND tenant_id=?", (order_id, tenant)).fetchone()
        if not order:
            raise LookupError("Order not found")
        org = db.execute("SELECT name FROM tenants WHERE id=?", (tenant,)).fetchone()["name"]
    plans = catalogue()
    return {**dict(order), "organization": org, "plan_name": plans.get(order["plan"], {}).get("name", order["plan"]),
            "gst_percent": gst_percent(),
            "seller": {"name": os.environ.get("AADHI_BILLING_LEGAL_NAME", "Aadhi Universe"),
                       "address": os.environ.get("AADHI_BILLING_ADDRESS", ""),
                       "gstin": os.environ.get("AADHI_BILLING_GSTIN", ""),
                       "email": os.environ.get("AADHI_BILLING_CONTACT", "admin@aadhi.io")}}


def admin_orders(admin_email):
    if not accounts.is_platform_admin(admin_email):
        raise PermissionError("Platform administrator required")
    with connection() as db:
        rows = db.execute("""SELECT o.id,o.tenant_id,t.name AS organization,o.plan,o.cycle,o.total,o.method,o.status,
                                    o.payment_ref,o.invoice_no,o.billing_gstin,o.note,o.created_at,o.paid_at,u.email AS requested_by
                             FROM billing_orders o JOIN tenants t ON t.id=o.tenant_id JOIN users u ON u.id=o.created_by
                             ORDER BY CASE o.status WHEN 'verifying' THEN 0 WHEN 'quote_requested' THEN 1 WHEN 'invoice_requested' THEN 1 WHEN 'pending' THEN 2 ELSE 3 END,
                                      o.created_at DESC LIMIT 300""").fetchall()
    return [dict(r) for r in rows]


def admin_mark_paid(admin_email, order_id, reference, amount=None):
    if not accounts.is_platform_admin(admin_email):
        raise PermissionError("Platform administrator required")
    with connection() as db:
        order = db.execute("SELECT total,status FROM billing_orders WHERE id=?", (order_id,)).fetchone()
        if order and order["status"] != "paid" and not order["total"] and amount is None:
            raise ValueError("Enter the amount received, including GST")
        if amount is not None:
            db.execute("UPDATE billing_orders SET total=?,amount=?,tax=? WHERE id=? AND status!='paid'",
                       (amount, round(amount / (1 + gst_percent() / 100)), amount - round(amount / (1 + gst_percent() / 100)), order_id))
    return mark_paid(order_id, reference or "manual", confirmed_by=admin_email)


def cancel_order(uid, tenant, order_id):
    with connection() as db:
        _require(db, uid, tenant)
        changed = db.execute("UPDATE billing_orders SET status='cancelled' WHERE id=? AND tenant_id=? AND status IN ('pending','quote_requested','invoice_requested')",
                             (order_id, tenant)).rowcount
    if not changed:
        raise LookupError("Order not found or already settled")
