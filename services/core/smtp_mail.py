"""Send email through an organization's own SMTP server (Gmail, Zoho, Microsoft 365, any host).

The server address is customer-supplied and untrusted: the host must resolve to public IPv4
addresses only (same policy as other connector egress), the connection goes to the validated
numeric address, TLS is mandatory (implicit TLS on 465, STARTTLS on 587) and certificates are
verified against the host name.
"""
import os
import re
import smtplib
import socket
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, make_msgid
from urllib.parse import urlsplit

from . import browser_egress, connector_http

EMAIL = re.compile(r"^[^@\s,;<>]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,24}$")
PORTS = {"smtps": 465, "smtp": 587}


class MailError(ValueError):
    pass


def parse_address(url):
    parsed = urlsplit(url or "")
    if parsed.scheme not in PORTS or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ("", "/"):
        raise MailError("Use smtps://host:465 or smtp://host:587")
    port = parsed.port or PORTS[parsed.scheme]
    if port not in (465, 587) and not connector_http.private_allowed():
        raise MailError("SMTP must use port 465 (TLS) or 587 (STARTTLS)")
    return parsed.scheme, parsed.hostname, port


def _address(host, port, resolver=socket.getaddrinfo):
    if connector_http.private_allowed():
        return host
    try:
        # Reuse the HTTPS destination policy for the host, then connect to the checked address.
        destination = browser_egress.public_destination(f"https://{host}/", resolver)
    except ValueError as exc:
        raise MailError(f"Mail server address refused: {exc}")
    return destination["addresses"][0]


class _SMTP(smtplib.SMTP):
    def __init__(self, address, server_name, port, timeout):
        self._address, self._server_name = address, server_name
        super().__init__(timeout=timeout)
        self.connect(address, port)
        self._host = server_name  # STARTTLS verifies the certificate for the real host name


class _SMTPS(smtplib.SMTP_SSL):
    def __init__(self, address, server_name, port, timeout, context):
        self._server_name = server_name
        super().__init__(timeout=timeout, context=context)
        self._host = server_name
        self.connect(address, port)

    def _get_socket(self, host, port, timeout):
        sock = socket.create_connection((host, port), timeout, self.source_address)
        return self.context.wrap_socket(sock, server_hostname=self._server_name)


def _context():
    context = ssl.create_default_context()
    bundle = os.environ.get("AADHI_CONNECTOR_CA_BUNDLE")
    if bundle:
        context.load_verify_locations(bundle)
    return context


def _open(url, username, password, timeout=20):
    scheme, host, port = parse_address(url)
    address = _address(host, port)
    context = _context()
    try:
        if scheme == "smtps":
            client = _SMTPS(address, host, port, timeout, context)
        else:
            client = _SMTP(address, host, port, timeout)
            client.ehlo()
            if not client.has_extn("starttls"):
                client.close()
                raise MailError("The mail server does not offer STARTTLS")
            client.starttls(context=context)
            client.ehlo()
        if username:
            client.login(username, password)
        return client
    except smtplib.SMTPAuthenticationError:
        raise MailError("Sign-in was rejected by the mail server. For Gmail, use an app password.")
    except (smtplib.SMTPException, ssl.SSLError, OSError) as exc:
        raise MailError(f"Could not connect to the mail server: {str(exc)[:160]}")


def test(url, username, password):
    client = _open(url, username, password)
    try:
        client.noop()
    finally:
        try:
            client.quit()
        except Exception:
            pass
    return f"Signed in to {parse_address(url)[1]}. Agents can send approved emails from {username}."


def _recipients(value):
    items = [v.strip() for v in str(value or "").replace(";", ",").split(",") if v.strip()]
    if any(not EMAIL.match(v) for v in items):
        raise MailError("Invalid email address")
    return items


def send(url, username, password, arguments, sender_name="Aadhi agent"):
    to = _recipients(arguments.get("to"))
    if len(to) != 1:
        raise MailError("Send to exactly one recipient per email")
    cc = _recipients(arguments.get("cc")) if arguments.get("cc") else []
    subject = str(arguments.get("subject") or "").strip()[:250]
    body = str(arguments.get("body") or "").strip()
    if not subject or not body:
        raise MailError("An email needs a subject and a message")
    if len(body) > 50_000:
        raise MailError("The message is too long")
    message = EmailMessage()
    message["From"] = formataddr((sender_name, username))
    message["To"] = to[0]
    if cc:
        message["Cc"] = ", ".join(cc)
    if arguments.get("reply_to"):
        message["Reply-To"] = _recipients(arguments["reply_to"])[0]
    message["Subject"] = subject.replace("\n", " ")
    message["Date"] = format_datetime(datetime.now(timezone.utc))  # smtplib does not add one, and spam filters mark down mail without it
    message["Message-ID"] = make_msgid(domain=username.split("@")[-1] if "@" in username else None)
    message.set_content(body)
    client = _open(url, username, password)
    try:
        refused = client.send_message(message, from_addr=username, to_addrs=to + cc)
    except smtplib.SMTPException as exc:
        raise MailError(f"The mail server refused the message: {str(exc)[:160]}")
    finally:
        try:
            client.quit()
        except Exception:
            pass
    if refused:
        raise MailError("The mail server refused: " + ", ".join(refused))
    return {"sent": True, "to": to[0], "message_id": message["Message-ID"], "message": f"Sent to {to[0]}"}
