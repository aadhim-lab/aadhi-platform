"""Outbound HTTP for tenant connectors.

Customer-supplied endpoints are untrusted. Every request:
- requires HTTPS on the default port,
- resolves the host once, refuses private, loopback, link-local and metadata
  addresses, and connects to the validated numeric address (no re-resolution),
- never follows redirects,
- caps response size and time.

Operators may route connector egress through an explicit proxy with
AADHI_CONNECTOR_PROXY. AADHI_CONNECTOR_ALLOW_PRIVATE=1 allows plain HTTP and
private addresses for local development and tests only.
"""
import base64
import http.client
import json
import os
import socket
import ssl
from urllib.parse import urlsplit, unquote

from . import browser_egress

MAX_RESPONSE_BYTES = 2_000_000
DEFAULT_TIMEOUT = 20


class EgressError(ValueError):
    """Destination refused by the connector egress policy."""


def private_allowed():
    return os.environ.get("AADHI_CONNECTOR_ALLOW_PRIVATE") == "1"


def validate_url(url):
    if not isinstance(url, str) or not 8 <= len(url) <= 2048 or any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise EgressError("Enter a valid URL")
    parsed = urlsplit(url)
    if parsed.scheme != "https" and not (private_allowed() and parsed.scheme == "http"):
        raise EgressError("Connector endpoints must use HTTPS")
    if not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.fragment:
        raise EgressError("Connector URLs cannot contain credentials or fragments")
    if not private_allowed():
        try:
            port = parsed.port
        except ValueError:
            raise EgressError("Invalid port")
        if port not in (None, 443):
            raise EgressError("Connector endpoints must use port 443")
    return parsed


def _proxy():
    raw = os.environ.get("AADHI_CONNECTOR_PROXY", "").strip()
    if not raw:
        return None
    parsed = urlsplit(raw)
    if parsed.scheme != "http" or not parsed.hostname:
        raise EgressError("Invalid connector proxy configuration")
    headers = {}
    if parsed.username:
        token = base64.b64encode(f"{unquote(parsed.username)}:{unquote(parsed.password or '')}".encode()).decode()
        headers["Proxy-Authorization"] = "Basic " + token
    return parsed.hostname, parsed.port or 3128, headers


def _context():
    bundle = os.environ.get("AADHI_CONNECTOR_CA_BUNDLE")
    return ssl.create_default_context(cafile=bundle) if bundle else ssl.create_default_context()


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS to a pre-validated numeric address, verifying the certificate for the hostname."""

    def __init__(self, host, address, *, timeout):
        super().__init__(host, 443, timeout=timeout, context=_context())
        self._address = address

    def connect(self):
        sock = socket.create_connection((self._address, 443), self.timeout)
        try:
            if sock.getpeername()[0] != self._address:
                raise OSError("Unexpected peer")
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def _connection(parsed, timeout, resolver):
    if private_allowed():
        cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
        return cls(parsed.hostname, parsed.port, timeout=timeout)
    try:
        destination = browser_egress.public_destination(f"https://{parsed.hostname}/", resolver)
    except (ValueError, OSError) as exc:
        raise EgressError("Destination is not a reachable public address") from exc
    proxy = _proxy()
    if proxy:
        host, port, headers = proxy
        conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=_context())
        conn.set_tunnel(parsed.hostname, 443, headers=headers)
        return conn
    return _PinnedHTTPSConnection(parsed.hostname, destination["addresses"][0], timeout=timeout)


def request(method, url, *, headers=None, body=None, timeout=DEFAULT_TIMEOUT, resolver=socket.getaddrinfo, rpc_id=None):
    """Return (status, lower-cased headers, body bytes). Redirects are returned, not followed."""
    parsed = validate_url(url)
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    conn = _connection(parsed, timeout, resolver)
    try:
        conn.request(method, path, body=body, headers={"User-Agent": "AADHI-Connectors/1.0", **(headers or {})})
        response = conn.getresponse()
        response_headers = {k.lower(): v for k, v in response.getheaders()}
        response_headers["_set_cookies"] = response.msg.get_all("Set-Cookie") or []
        if rpc_id is not None and "text/event-stream" in response_headers.get("content-type", ""):
            return response.status, response_headers, _read_event_stream(response, rpc_id)
        data = response.read(MAX_RESPONSE_BYTES + 1)
        if len(data) > MAX_RESPONSE_BYTES:
            raise EgressError("Connector response is too large")
        return response.status, response_headers, data
    except (OSError, http.client.HTTPException) as exc:
        raise ConnectionError("Connector endpoint unreachable") from exc
    finally:
        conn.close()


def _read_event_stream(response, rpc_id):
    """Read an MCP Streamable HTTP event stream until the JSON-RPC response for rpc_id arrives.

    Servers may keep the stream open after responding, so stop at the matching
    message instead of waiting for end of stream. Returns the message JSON bytes.
    """
    total, data_lines = 0, []
    while True:
        line = response.readline(MAX_RESPONSE_BYTES + 1)
        total += len(line)
        if total > MAX_RESPONSE_BYTES:
            raise EgressError("Connector response is too large")
        if not line:
            break
        text = line.decode("utf-8", "replace").rstrip("\r\n")
        if text.startswith("data:"):
            data_lines.append(text[5:].lstrip(" "))
            continue
        if text or not data_lines:
            continue
        payload, data_lines = "\n".join(data_lines), []
        try:
            message = json.loads(payload)
        except ValueError:
            continue
        if isinstance(message, dict) and message.get("id") == rpc_id and ("result" in message or "error" in message):
            return payload.encode()
    if data_lines:
        return "\n".join(data_lines).encode()
    raise EgressError("No response in event stream")
