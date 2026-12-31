"""Outgoing email: verification links, team invitations, trial and billing notices.

Delivery uses SMTP when AADHI_SMTP_HOST is set (Hostinger mail, Google Workspace, Amazon SES,
Zoho and others all offer SMTP). Every message is also kept in the `email_outbox` table with its
delivery state, so operators can see what was sent and resend what failed.
"""
import html
import logging
import os
import smtplib
import ssl
import time
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, make_msgid

from .storage import connection

log = logging.getLogger(__name__)


def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS email_outbox (
            id TEXT PRIMARY KEY,
            recipient TEXT NOT NULL,
            subject TEXT NOT NULL,
            kind TEXT NOT NULL,
            tenant_id TEXT,
            status TEXT NOT NULL,
            error TEXT,
            created_at BIGINT NOT NULL,
            sent_at BIGINT)""")
        db.execute("CREATE INDEX IF NOT EXISTS email_outbox_time ON email_outbox(created_at)")


def configured():
    return bool(os.environ.get("AADHI_SMTP_HOST", "").strip())


def public_url():
    return os.environ.get("AADHI_PUBLIC_URL", "https://aadhi.online").rstrip("/")


def _table(rows):
    """An email-safe HTML table and its plain-text twin, for agent emails that list records."""
    rows = [r for r in (rows or []) if isinstance(r, dict)][:100]
    if not rows:
        return "", ""
    columns = list(dict.fromkeys(str(k) for r in rows for k in r))[:12]
    cell = 'style="border:1px solid #eaecf0;padding:6px 8px;text-align:left;font-size:13px;vertical-align:top"'
    head = "".join(f'<th {cell}>{html.escape(c)}</th>' for c in columns)
    body = "".join("<tr>" + "".join(f'<td {cell}>{html.escape(str(r.get(c, "") if r.get(c) is not None else ""))}</td>' for c in columns) + "</tr>" for r in rows)
    markup = ('<table role="presentation" cellpadding="0" cellspacing="0" style="border-collapse:collapse;width:100%;margin:0 0 16px">'
              f'<thead style="background:#f4f5fb"><tr>{head}</tr></thead><tbody>{body}</tbody></table>')
    text = "\n".join(" | ".join(str(r.get(c, "") if r.get(c) is not None else "") for c in columns) for r in [dict(zip(columns, columns))] + rows)
    return markup, text


def _layout(title, paragraphs, action=None, footer=None, table=None):
    """A small, client-safe HTML email with a plain-text twin."""
    table_html, table_text = _table(table)
    body = "".join(f'<p style="margin:0 0 14px;line-height:1.55">{p}</p>' for p in paragraphs) + table_html
    button = ""
    if action:
        label, url = action
        button = (f'<p style="margin:22px 0"><a href="{html.escape(url, quote=True)}" '
                  'style="background:#5b5bf7;color:#fff;text-decoration:none;padding:12px 20px;'
                  f'border-radius:10px;font-weight:600;display:inline-block">{html.escape(label)}</a></p>'
                  f'<p style="font-size:12px;color:#667085">Or open this link: {html.escape(url)}</p>')
    foot = footer or "You are receiving this because of your Aadhi account. Questions? Reply to this email."
    markup = (
        '<!doctype html><html><body style="margin:0;background:#f4f5fb;font-family:Inter,Segoe UI,Arial,sans-serif;color:#101828">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:28px 12px">'
        '<table role="presentation" width="100%" style="max-width:560px;background:#fff;border-radius:16px;padding:28px" cellpadding="0" cellspacing="0"><tr><td>'
        f'<img src="{public_url()}/public/aadhi-logo-email.png" width="132" height="40" alt="Aadhi" style="display:block;margin-bottom:18px">'
        f'<h1 style="font-size:20px;margin:0 0 16px">{html.escape(title)}</h1>{body}{button}'
        f'<p style="font-size:12px;color:#667085;margin-top:26px;border-top:1px solid #eaecf0;padding-top:14px">{html.escape(foot)}</p>'
        '</td></tr></table></td></tr></table></body></html>')
    import re
    text_parts = [re.sub(r"<[^>]+>", "", html.unescape(p)) for p in paragraphs]
    if table_text:
        text_parts.append(table_text)
    if action:
        text_parts.append(f"{action[0]}: {action[1]}")
    text = title + "\n\n" + "\n\n".join(text_parts) + "\n\n-- \n" + foot + "\n"
    return markup, text


def send(recipient, subject, title, paragraphs, action=None, kind="notice", tenant=None, footer=None, table=None):
    """Send (or, without SMTP, record) one email. Never raises: mail problems must not break sign-up or billing."""
    markup, text = _layout(title, paragraphs, action, footer, table)
    record = str(uuid.uuid4())
    now = int(time.time() * 1000)
    status, error = "logged", None
    if configured():
        try:
            _deliver(recipient, subject, text, markup)
            status = "sent"
        except Exception as exc:  # noqa: BLE001 - recorded for the operator
            status, error = "failed", str(exc)[:500]
            log.warning("Email to %s failed: %s", recipient, exc)
    else:
        log.info("Email not delivered (SMTP not configured) to %s: %s %s", recipient, subject, action[1] if action else "")
    try:
        with connection() as db:
            db.execute("INSERT INTO email_outbox(id,recipient,subject,kind,tenant_id,status,error,created_at,sent_at) VALUES (?,?,?,?,?,?,?,?,?)",
                       (record, recipient, subject[:200], kind, tenant, status, error, now, now if status == "sent" else None))
    except Exception:  # noqa: BLE001
        log.exception("Could not record outgoing email")
    return status


def _deliver(recipient, subject, text, markup):
    host = os.environ["AADHI_SMTP_HOST"].strip()
    port = int(os.environ.get("AADHI_SMTP_PORT", "465"))
    user = os.environ.get("AADHI_SMTP_USER", "")
    password = os.environ.get("AADHI_SMTP_PASSWORD", "")
    sender = os.environ.get("AADHI_MAIL_FROM", user or "admin@aadhi.io")
    message = EmailMessage()
    message["From"] = formataddr((os.environ.get("AADHI_MAIL_FROM_NAME", "Aadhi"), sender))
    message["To"] = recipient
    message["Subject"] = subject
    # smtplib does not add a Date, and spam filters mark down mail without one.
    message["Date"] = format_datetime(datetime.now(timezone.utc))
    message["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    message["Auto-Submitted"] = "auto-generated"
    reply_to = os.environ.get("AADHI_MAIL_REPLY_TO", "admin@aadhi.io")
    if reply_to:
        message["Reply-To"] = reply_to
    message.set_content(text)
    message.add_alternative(markup, subtype="html")
    context = ssl.create_default_context()
    timeout = float(os.environ.get("AADHI_SMTP_TIMEOUT", "20"))
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=context, timeout=timeout) as smtp:
            if user:
                smtp.login(user, password)
            smtp.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=timeout) as smtp:
            smtp.starttls(context=context)
            if user:
                smtp.login(user, password)
            smtp.send_message(message)


def recent(limit=100):
    with connection() as db:
        return [dict(r) for r in db.execute(
            "SELECT id,recipient,subject,kind,status,error,created_at FROM email_outbox ORDER BY created_at DESC LIMIT ?", (limit,))]


def failing():
    """Why mail does not go out just now (the newest messages were all refused), or None. For the operators' warning."""
    if not configured():
        return None
    with connection() as db:
        rows = db.execute("SELECT status,error FROM email_outbox WHERE status<>'logged' ORDER BY created_at DESC LIMIT 3").fetchall()
    if rows and all(r["status"] == "failed" for r in rows):
        return rows[0]["error"] or "unknown error"
    return None


def reached(recipient, kind):
    """Whether a message of this kind has ever left for this address."""
    with connection() as db:
        return bool(db.execute("SELECT 1 FROM email_outbox WHERE recipient=? AND kind=? AND status='sent' LIMIT 1", (recipient, kind)).fetchone())
