"""Hermes, OpenClaw and n8n that Aadhi runs for its customers, ready to turn on.

A customer who has none of these turns one on in Integrations; there is nothing to install and nothing to
enter. Customers with their own keep connecting it (the `rest_` and `mcp_` templates).

- Hermes and OpenClaw: a private container for each organization on the helper server, handled by
  services/helpers/broker.py. AADHI_HELPERS_URL and AADHI_HELPERS_TOKEN say where it is.
- n8n: one hidden n8n with workflows that Aadhi made (deploy/n8n). They only read public information, so
  nothing of one customer can reach another. AADHI_N8N_URL and AADHI_N8N_TOKEN say where it is.

What is not configured is not offered, and nothing else changes.

A helper thinks with Aadhi Universe. Its key works for that alone: not for the organization's data, and
only while its connector is on.
"""
import hashlib
import hmac
import http.client
import json
import os
from urllib.parse import quote, urlsplit

from . import connector_catalogue as catalogue
from . import storage

KEY_PREFIX = "ahk_"
MAX_ANSWER = 5_000_000


class HelperError(RuntimeError):
    """Safe to show to the customer. Nothing was done."""


class HelperBusy(HelperError):
    pass


class HelperUncertain(HelperError):
    """The task was handed over, and the connection broke before the answer."""


def _settings(helper):
    name = "AADHI_N8N" if helper == "n8n" else "AADHI_HELPERS"
    return os.environ.get(name + "_URL", "").strip().rstrip("/"), os.environ.get(name + "_TOKEN", "").strip()


def offered(template):
    """False for a ready-made helper that this server does not run."""
    return not template.get("helper") or all(_settings(template["helper"]))


def _send(helper, method, path, body=None, *, timeout=20):
    """One request to our own service. Its address comes from the server's settings, never from a customer."""
    url, token = _settings(helper)
    if not url or not token:
        raise HelperError("This helper is not available at the moment")
    place = urlsplit(url)
    link = (http.client.HTTPSConnection if place.scheme == "https" else http.client.HTTPConnection)(place.hostname, place.port, timeout=min(timeout, 10))
    try:
        try:
            link.connect()
        except OSError:
            raise HelperBusy("The helper cannot be reached at the moment")
        link.sock.settimeout(timeout)
        try:
            link.request(method, place.path + path, None if body is None else json.dumps(body), {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
            answer = link.getresponse()
            data = answer.read(MAX_ANSWER + 1)
        except (OSError, http.client.HTTPException):
            raise HelperUncertain("The connection to the helper broke before it answered")
    finally:
        link.close()
    try:
        return answer.status, json.loads(data[:MAX_ANSWER] or b"null")
    except ValueError:
        return answer.status, None


# ---------------------------------------------------------------- the key a helper thinks with

def _signature(connector):
    message = f"aadhi-helper-key:{connector['id']}:{connector['tenant_id']}:{connector['created_at']}"
    return hmac.new(_settings(connector["template"].removeprefix("ready_"))[1].encode(), message.encode(), hashlib.sha256).hexdigest()


def model_key(connector):
    """Not stored anywhere: it follows from the connector, and stops working when that is turned off or removed."""
    return f"{KEY_PREFIX}{connector['id']}.{_signature(connector)}"


def authenticate(key):
    """The context of a model request from a helper, or None. Accepted by the chat API only."""
    if not isinstance(key, str) or not key.startswith(KEY_PREFIX) or len(key) > 200:
        return None
    cid, _, signature = key[len(KEY_PREFIX):].partition(".")
    with storage.connection() as db:
        row = db.execute("SELECT * FROM connectors WHERE id=? AND status='active'", (cid,)).fetchone()
        if not row or not catalogue.BY_ID.get(row["template"], {}).get("helper") or not offered(catalogue.BY_ID[row["template"]]) \
                or not hmac.compare_digest(_signature(row).encode(), signature.encode()):
            return None
        # Counted for whoever turned it on, or for an owner when that person has left.
        member = db.execute("SELECT user_id FROM memberships WHERE tenant_id=? ORDER BY CASE WHEN user_id=? THEN 0 WHEN role='owner' THEN 1 ELSE 2 END LIMIT 1",
                            (row["tenant_id"], row["created_by"])).fetchone()
    return {"uid": member["user_id"], "tenant": row["tenant_id"], "scope": "read", "token_id": "helper:" + cid, "helper": True} if member else None


# ---------------------------------------------------------------- using one

def _path(connector, helper):
    return f"/customers/{hashlib.sha256(('aadhi-helper:' + connector['tenant_id']).encode()).hexdigest()[:24]}/{helper}"


def _problem(status, body):
    code, message = (body.get("code"), body.get("error")) if isinstance(body, dict) else (None, None)
    message = message if isinstance(message, str) and message else "The helper had a problem"
    raise {"busy": HelperBusy, "uncertain": HelperUncertain}.get(code, HelperError)(message[:300])


def turn_on(connector, helper):
    """Set it up if it is not, and wake it. Doing this again changes nothing. Returns a sentence for the customer."""
    if helper == "n8n":
        status, _ = _send(helper, "GET", "/healthz")
        if status != 200:
            raise HelperError("The workflows are not available at the moment")
        return "Ready. Agents can use these workflows now."
    status, body = _send(helper, "PUT", _path(connector, helper), {"model_key": model_key(connector)})
    if status != 200:
        _problem(status, body)
    return "Turned on. Give it a task in Orchestration. The first one takes about a minute longer, while it starts."


def remove(connector, helper):
    if helper == "n8n":
        return
    status, body = _send(helper, "DELETE", _path(connector, helper), timeout=60)
    if status != 200:
        _problem(status, body)


def call(connector, helper, tool, arguments):
    if helper == "n8n":
        try:
            status, body = _send(helper, "POST", "/webhook/aadhi/" + quote(tool, safe=""), arguments, timeout=90)
        except HelperUncertain:
            raise HelperError("The workflow took too long to answer")  # they only read, so it can simply run again
        if status != 200 or not isinstance(body, dict):
            raise HelperError("The workflow could not finish")
        if body.get("error"):
            raise HelperError(str(body["error"])[:300])
        return body
    # The broker gives a task 600 seconds, after up to 200 to start.
    task = {"messages": [{"role": "user", "content": arguments["task"]}]}
    status, body = _send(helper, "POST", _path(connector, helper) + "/chat", task, timeout=830)
    if status == 404 and isinstance(body, dict) and body.get("code") == "not_set_up":
        turn_on(connector, helper)  # for example after the helper server was rebuilt
        status, body = _send(helper, "POST", _path(connector, helper) + "/chat", task, timeout=830)
    if status != 200:
        _problem(status, body)
    try:
        answer = str(body["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, TypeError):
        raise HelperError("The helper sent an answer Aadhi could not read")
    return {"answer": answer}
