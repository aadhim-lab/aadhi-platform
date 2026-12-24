"""Connect a business web application that has no API (most ERPs, CRMs and portals).

The administrator gives the application's address and a login. AADHI signs in like a
person would, discovers the data-entry forms behind the menu ("Add customer", "New
lead", "Create supplier"...), and offers each one as a write tool. Agents then fill a
form per record and AADHI submits it with a fresh anti-forgery token. One sign-in is kept
and shared by every call to the same application, because applications limit how often
someone may sign in ("HTTP 429"); a "slow down" answer is waited for, never hammered.

Nothing here is specific to one product: login forms, menus and data-entry forms are
found from the HTML. Every request goes through connector_http, so the same egress
policy (HTTPS, public addresses only, response caps) applies.
"""
import json
import re
import threading
import time
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit

from . import connector_http

MAX_PAGES = 30
MAX_FORMS = 25
MAX_FIELDS = 60
SKIP_LINK = re.compile(r"logout|log-out|signout|sign-out|delete|remove|backup|restore|import|export|download|print|reset|password|language|setting|role|permission|user_?list|add_user|addon|module|\.(?:css|js|png|jpe?g|gif|svg|ico|pdf|zip)(?:$|\?)", re.I)
LIST_LINK = re.compile(r"(?:^|[/_\-?=])(?:list|lists|manage|all|index|view|report|records|directory|ledger)(?:[/_\-?=]|$)|_list$|list_", re.I)
LIST_TEXT = re.compile(r"\b(list|manage|all|view|report|directory|ledger)\b", re.I)
MAX_LISTS = 15
ENTRY_LINK = re.compile(r"(?:^|[/_\-?=])(?:add|create|new|form|register|entry|insert)(?:[/_\-?=]|$)|_form$|/add_|add_", re.I)
SUCCESS_WORDS = re.compile(r"\b(success(?:fully)?|saved|created|added|inserted|updated)\b", re.I)
ERROR_WORDS = re.compile(r"\b(error|failed|invalid|not allowed|required|denied|exists|duplicate|unable)\b", re.I)


class WebAppError(RuntimeError):
    """A failure that is safe to show to the customer."""


class SignInError(WebAppError):
    """The application refused the user name or password; trying again would only lock the account."""


class Unreachable(WebAppError):
    """No answer from the application."""


class Uncertain(WebAppError):
    """The connection broke after a form was sent, so nobody knows yet whether it was saved."""


class Busy(WebAppError):
    """The application asked to slow down. Nothing was saved by the refused request, so it can be sent again later."""

    def __init__(self, message, retry_after):
        super().__init__(message)
        self.retry_after = max(1, int(retry_after))


def retry_after_seconds(headers, default):
    """The wait an application asks for (seconds or an HTTP date), kept between 1 second and 1 hour."""
    value = str(headers.get("retry-after") or "").strip()
    seconds = None
    if value.isdigit():
        seconds = int(value)
    elif value:
        try:
            seconds = parsedate_to_datetime(value).timestamp() - time.time()
        except (TypeError, ValueError):
            seconds = None
    return max(1, min(3600, int(seconds if seconds is not None else default)))


def wait_text(seconds):
    return f"{seconds} seconds" if seconds < 90 else f"{round(seconds / 60)} minutes"


# ---------------------------------------------------------------- HTML parsing

class _FormParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms, self.links, self.labels = [], [], {}
        self.title, self.heading = "", ""
        self._form = None
        self._select = None
        self._option = None
        self._textarea = None
        self._label_for = None
        self._label_text = []
        self._link = None
        self._capture = None
        self._text = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "form":
            self._form = {"action": a.get("action", ""), "method": (a.get("method") or "get").lower(),
                          "id": a.get("id", ""), "fields": [], "has_password": False}
        elif tag == "input" and self._form is not None and a.get("name"):
            kind = (a.get("type") or "text").lower()
            if kind == "password":
                self._form["has_password"] = True
            if kind in ("submit", "button", "image", "reset", "file"):
                return
            if kind in ("checkbox", "radio") and "checked" not in a:
                self._form["fields"].append({"name": a["name"], "type": kind, "value": a.get("value", "on"), "id": a.get("id", ""), "unchecked": True})
                return
            self._form["fields"].append({"name": a["name"], "type": kind, "value": a.get("value", ""), "id": a.get("id", ""),
                                         "required": "required" in a, "placeholder": a.get("placeholder", "")})
        elif tag == "select" and self._form is not None and a.get("name"):
            self._select = {"name": a["name"], "type": "select", "value": "", "id": a.get("id", ""), "required": "required" in a, "options": []}
        elif tag == "option" and self._select is not None:
            self._option = {"value": a.get("value"), "label": "", "selected": "selected" in a}
        elif tag == "textarea" and self._form is not None and a.get("name"):
            self._textarea = {"name": a["name"], "type": "textarea", "value": "", "id": a.get("id", ""), "required": "required" in a, "placeholder": a.get("placeholder", "")}
        elif tag == "label":
            self._label_for, self._label_text = a.get("for", ""), []
        elif tag == "a" and a.get("href"):
            self._link = {"href": a["href"], "text": []}
        elif tag in ("title", "h1", "h2", "h3", "h4"):
            self._capture, self._text = tag, []

    def handle_endtag(self, tag):
        if tag == "form" and self._form is not None:
            self.forms.append(self._form)
            self._form = None
        elif tag == "select" and self._select is not None:
            chosen = next((o for o in self._select["options"] if o["selected"]), None)
            first = next((o for o in self._select["options"] if o["value"]), None)
            self._select["value"] = (chosen or first or {"value": ""})["value"] or ""
            if self._form is not None:
                self._form["fields"].append(self._select)
            self._select = None
        elif tag == "option" and self._option is not None and self._select is not None:
            value = self._option["value"] if self._option["value"] is not None else self._option["label"].strip()
            self._select["options"].append({"value": value, "label": self._option["label"].strip()[:80], "selected": self._option["selected"]})
            self._option = None
        elif tag == "textarea" and self._textarea is not None:
            if self._form is not None:
                self._form["fields"].append(self._textarea)
            self._textarea = None
        elif tag == "label" and self._label_for is not None:
            text = " ".join("".join(self._label_text).split())
            if self._label_for and text:
                self.labels[self._label_for] = text.rstrip("*: ").strip()
            self._label_for = None
        elif tag == "a" and self._link is not None:
            self.links.append({"href": self._link["href"], "text": " ".join("".join(self._link["text"]).split())[:80]})
            self._link = None
        elif tag == self._capture:
            text = " ".join("".join(self._text).split())
            if tag == "title" and not self.title:
                self.title = text
            elif tag != "title" and not self.heading and text:
                self.heading = text
            self._capture = None

    def handle_data(self, data):
        if self._option is not None:
            self._option["label"] += data
        elif self._textarea is not None:
            self._textarea["value"] += data
        if self._label_for is not None:
            self._label_text.append(data)
        if self._link is not None:
            self._link["text"].append(data)
        if self._capture:
            self._text.append(data)


def parse(html):
    parser = _FormParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        pass
    for form in parser.forms:
        for field in form["fields"]:
            field["label"] = parser.labels.get(field.get("id"), "") or field.get("placeholder", "") or _pretty(field["name"])
    return parser


def _pretty(name):
    name = re.sub(r"\[\]$", "", name)
    return re.sub(r"[_\-\[\]]+", " ", name).strip().capitalize()


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:48] or "form"


def visible_text(html, limit=600):
    html = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
    text = unescape(re.sub(r"(?s)<[^>]+>", " ", html))
    return " ".join(text.split())[:limit]


def tables(html, limit=50, max_tables=3):
    """Simple table extraction for read tools: header row plus up to `limit` rows."""
    result = []
    for table in re.findall(r"(?is)<table[^>]*>(.*?)</table>", html)[:max_tables]:
        rows = []
        for row in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", table):
            cells = [" ".join(unescape(re.sub(r"(?s)<[^>]+>", " ", c)).split())[:200] for c in re.findall(r"(?is)<t[hd][^>]*>(.*?)</t[hd]>", row)]
            if any(cells):
                rows.append(cells)
            if len(rows) > limit:
                break
        if rows:
            result.append({"header": rows[0], "rows": rows[1:]})
    return result


ACTION_COLUMN = re.compile(r"^(action|actions|#|sl\.?|s\.?no\.?|sr\.?\s*no\.?|select|edit|delete|options?|button|buttons|image|images|photo|picture|thumbnail)$", re.I)


def _drop_empty(records):
    """Columns that are empty on every row (controls, images) are not data."""
    keep = [c for c in dict.fromkeys(k for r in records for k in r) if any(str(r.get(c, "")).strip() for r in records)]
    return [{c: r.get(c, "") for c in keep if c in r} for r in records], keep


WIDGET_CELL = re.compile(r"^[\w.+\-*/=%]{0,2}$")


def _is_data_table(table):
    """A records table has real column names; calculators, keypads and calendars do not."""
    named = [h for h in table["header"] if h and not WIDGET_CELL.match(h.strip())]
    return len(named) >= 2 and len(named) * 2 >= len(table["header"])


BUSINESS_HEADER = re.compile(r"(?i)\b(name|product|item|sku|code|customer|supplier|vendor|invoice|order|lead|employee|price|qty|quantity|email|phone|date|amount|total|status)")


def main_table(html, limit=50):
    """The page's records table. Widgets (calculators, keypads) are skipped; among data tables one
    with business column names wins, even when its rows are loaded later by AJAX."""
    found = [t for t in tables(html, limit=limit, max_tables=10) if _is_data_table(t)]
    if not found:
        return None
    business = [t for t in found if BUSINESS_HEADER.search(" ".join(t["header"]))] or found
    filled = [t for t in business if t["rows"]]
    return max(filled, key=lambda t: len(t["rows"])) if filled else business[0]


def records_from(html, search=None, limit=200):
    """Rows of the page's main table as records keyed by column header."""
    best = main_table(html, limit=min(500, max(1, limit)))
    if best is None:
        return {"records": [], "columns": [], "message": "No table of records was found on the page"}
    header = [h or f"Column {i + 1}" for i, h in enumerate(best["header"])]
    keep = [i for i, h in enumerate(header) if not ACTION_COLUMN.match(h.strip())]
    rows = []
    for cells in best["rows"]:
        if len(cells) < 2:
            continue
        record = {header[i]: cells[i] for i in keep if i < len(cells)}
        if search and search.lower() not in " ".join(record.values()).lower():
            continue
        rows.append(record)
    return {"records": rows[:limit], "columns": [header[i] for i in keep], "message": f"Read {len(rows[:limit])} records"}


AJAX_URL = (re.compile(r"""["']?ajax["']?\s*:\s*\{[^{}]*?["']?url["']?\s*:\s*(?:[A-Za-z_$.]+\s*\+\s*)?["']([^"']+)["']""", re.S),
            re.compile(r"""["']?ajax["']?\s*:\s*(?:[A-Za-z_$.]+\s*\+\s*)?["']([^"']+)["']"""),
            re.compile(r"""["']?sAjaxSource["']?\s*:\s*(?:[A-Za-z_$.]+\s*\+\s*)?["']([^"']+)["']"""))
CSRF = re.compile(r"""<(?:input|meta)[^>]*name=["']([^"']*(?:csrf|token)[^"']*)["'][^>]*(?:value|content)=["']([^"']+)["']""", re.I)
CSRF_JS = re.compile(r"""["']?((?:csrf_test_name|csrf_token|_token|csrfName|csrf))["']?\s*[:,]\s*["']([a-f0-9]{16,})["']""", re.I)
CELL_TAGS = re.compile(r"(?s)<[^>]+>")


def _cell(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value)[:200]
    return " ".join(unescape(CELL_TAGS.sub(" ", str("" if value is None else value))).split())[:200]


def ajax_records(session, html, page_url, search=None, limit=200):
    """Rows from the page's DataTables (or similar) AJAX source, keyed by the table header."""
    scripts = " ".join(re.findall(r"(?is)<script[^>]*>(.*?)</script>", html))
    source = next((m.group(1) for pattern in AJAX_URL for m in [pattern.search(scripts)] if m), None)
    if not source or source.startswith(("http://", "https://")) and urlsplit(source).hostname != session.host:
        return None
    if not source.startswith(("http://", "https://", "/")):
        base = re.search(r"""base_url\s*=\s*["']([^"']+)["']""", scripts + html)
        source = urljoin(base.group(1) if base else session.base, source)
    data = {"draw": "1", "start": "0", "length": str(max(1, min(500, limit))), "search[value]": search or "", "search[regex]": "false"}
    for name, value in CSRF.findall(html) + CSRF_JS.findall(scripts):
        data.setdefault(name, value)
    table = main_table(html, limit=1)
    header = list(table["header"]) if table else []
    for index, name in enumerate(header):
        data[f"columns[{index}][data]"] = str(index)
    payload = None
    for method in ("POST", "GET"):
        try:
            status, _, _, text = session.send(method, source if method == "POST" else source + ("&" if "?" in source else "?") + urlencode(data),
                                              data if method == "POST" else None, ajax=True)
        except WebAppError:
            continue
        try:
            payload = json.loads(text.strip())
        except ValueError:
            continue
        if status < 400:
            break
    if not isinstance(payload, (dict, list)):
        return None
    rows = payload if isinstance(payload, list) else next((payload[k] for k in ("data", "aaData", "rows", "records", "items") if isinstance(payload.get(k), list)), [])
    records = []
    for row in rows[:limit]:
        if isinstance(row, list):
            record = {(header[i] if i < len(header) and header[i] else f"Column {i + 1}"): _cell(v) for i, v in enumerate(row)}
        elif isinstance(row, dict):
            record = {str(k)[:80]: _cell(v) for k, v in row.items()}
        else:
            continue
        record = {k: v for k, v in record.items() if not ACTION_COLUMN.match(k.strip())}
        if record and (not search or search.lower() in " ".join(record.values()).lower()):
            records.append(record)
    records, columns = _drop_empty(records)
    return {"records": records, "columns": columns, "message": f"Read {len(records)} records"}


# ---------------------------------------------------------------- HTTP session

class Session:
    """Cookie-keeping browser substitute over connector_http (same-site redirects only)."""

    def __init__(self, base_url, request=None, patience=10):
        self.base = base_url.rstrip("/") + "/"
        self.host = urlsplit(self.base).hostname
        self.cookies = {}
        self.user_field = None
        self.patience = patience  # seconds this session may still spend waiting for a busy application
        self._request = request or connector_http.request

    def _absolute(self, url):
        target = urljoin(self.base, url)
        parsed = urlsplit(target)
        if parsed.hostname != self.host or parsed.scheme not in ("https", "http"):
            raise WebAppError("The application tried to leave its own address")
        return target.split("#")[0]

    def send(self, method, url, data=None, *, ajax=False, follow=True):
        url = self._absolute(url)
        redirects = waits = 0
        while redirects < 6:
            headers = {"Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
                       "User-Agent": "Mozilla/5.0 (compatible; AADHI-Agent/1.0; +https://aadhi.io)"}
            if self.cookies:
                headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            body = None
            if data is not None:
                body = urlencode(data, doseq=True).encode()
                headers["Content-Type"] = "application/x-www-form-urlencoded"
                headers["Origin"] = f"{urlsplit(self.base).scheme}://{self.host}"
                headers["Referer"] = url
            if ajax:
                headers["X-Requested-With"] = "XMLHttpRequest"
            try:
                status, response_headers, raw = self._request(method, url, headers=headers, body=body)
            except connector_http.EgressError as exc:
                raise WebAppError(str(exc))
            except ConnectionError:
                raise Unreachable("The application could not be reached")
            for cookie in response_headers.get("_set_cookies") or ([response_headers["set-cookie"]] if response_headers.get("set-cookie") else []):
                pair = cookie.split(";", 1)[0]
                if "=" in pair:
                    name, value = pair.split("=", 1)
                    if value in ("", "deleted"):
                        self.cookies.pop(name.strip(), None)
                    else:
                        self.cookies[name.strip()] = value.strip()
            if status == 429 or (status == 503 and method == "GET" and response_headers.get("retry-after")):
                wait = retry_after_seconds(response_headers, 2 ** (waits + 1))
                if wait > self.patience:
                    asked = retry_after_seconds(response_headers, 60)
                    raise Busy(f"The application is limiting how often it can be used (HTTP {status}). It can be tried again in about {wait_text(asked)}.", asked)
                self.patience -= wait
                waits += 1
                time.sleep(wait)
                continue
            if follow and status in (301, 302, 303, 307, 308) and response_headers.get("location"):
                redirects += 1
                url = self._absolute(response_headers["location"])
                if status in (301, 302, 303):
                    method, data = "GET", None
                continue
            return status, url, response_headers, raw.decode("utf-8", "replace")
        raise WebAppError("Too many redirects")


def login(session, username, password, login_path=""):
    """Find the sign-in form (a form with a password box) and submit it."""
    status, url, _, html = session.send("GET", login_path or session.base)
    page = parse(html)
    form = next((f for f in page.forms if f["has_password"]), None)
    if form is None:
        if status < 400:
            return {"url": url, "note": "No sign-in form found; the application may not need one."}
        raise WebAppError(f"The application returned HTTP {status}")
    data, user_field, pass_field = {}, None, None
    for field in form["fields"]:
        if field["type"] == "password" and pass_field is None:
            pass_field = field["name"]
        elif field["type"] in ("text", "email") and user_field is None:
            user_field = field["name"]
        elif field.get("unchecked"):
            continue
        else:
            data[field["name"]] = field["value"]
    if not user_field or not pass_field:
        raise WebAppError("Could not identify the user name and password boxes on the sign-in form")
    data[user_field], data[pass_field] = username, password
    status, final_url, _, after = session.send(form["method"].upper() if form["method"] == "post" else "POST", form["action"] or url, data)
    if status >= 400:
        raise WebAppError(f"Sign-in failed (HTTP {status})")
    if any(f["has_password"] and any(x["name"] == user_field for x in f["fields"]) for f in parse(after).forms):
        message = _message(after)
        raise SignInError("Sign-in was rejected" + (f": {message}" if message else ". Check the user name and password."))
    session.user_field = user_field
    return {"url": final_url, "user_field": user_field, "page": after}


# ---------------------------------------------------------------- shared sign-in

SESSION_IDLE = 20 * 60
_POOL, _POOL_LOCK = {}, threading.Lock()


class _Shared:
    """One signed-in session per connection. Calls take turns, like one person at one browser."""

    def __init__(self):
        self.lock = threading.Lock()
        self.session, self.used, self.blocked_until = None, 0.0, 0.0


def _shared(key):
    with _POOL_LOCK:
        for old in [k for k, v in _POOL.items() if k != key and time.time() - v.used > SESSION_IDLE and time.time() > v.blocked_until and not v.lock.locked()]:
            del _POOL[old]
        return _POOL.setdefault(key, _Shared())


def _signed_out(session, status, html):
    if status in (401, 403, 419):
        return True
    return bool(session.user_field) and any(f["has_password"] and any(x["name"] == session.user_field for x in f["fields"]) for f in parse(html).forms)


def _open(state, base_url, username, password, request, patience):
    """The shared session, signing in only when there is none or it has been idle too long."""
    if state.blocked_until > time.time():
        left = int(state.blocked_until - time.time()) + 1
        raise Busy(f"The application is limiting how often it can be used. It can be tried again in about {wait_text(left)}.", left)
    fresh = state.session is None or time.time() - state.used > SESSION_IDLE
    if fresh:
        state.session = None
        session = Session(base_url, request, patience)
        if username:
            login(session, username, password)
        state.session = session
    state.session.patience = patience
    state.used = time.time()
    return state.session, fresh


def _message(html):
    for pattern in (r'(?is)<div[^>]*class="[^"]*(?:alert|error|danger|message|toast)[^"]*"[^>]*>(.*?)</div>',
                    r'(?is)<span[^>]*class="[^"]*(?:error|invalid)[^"]*"[^>]*>(.*?)</span>'):
        for chunk in re.findall(pattern, html):
            text = " ".join(unescape(re.sub(r"(?s)<[^>]+>", " ", chunk)).split())
            if 3 <= len(text) <= 300:
                return text
    return ""


# ---------------------------------------------------------------- discovery

def _tool_for(form, page_url, title):
    fields = [f for f in form["fields"] if f["type"] not in ("hidden",) and not f.get("unchecked")][:MAX_FIELDS]
    if len(fields) < 2:
        return None
    props, required = {}, []
    for f in fields:
        prop = {"type": "string", "title": f["label"][:80], "description": f["label"][:120]}
        if f["type"] == "select" and 1 <= len(f.get("options", [])) <= 60:
            prop["enum"] = [o["value"] for o in f["options"]]
            prop["x-labels"] = [o["label"] or o["value"] for o in f["options"]]
            prop["description"] += " (one of: " + ", ".join(o["label"] or o["value"] for o in f["options"][:12]) + ")"
        if f["type"] == "email":
            prop["format"] = "email"
        props[f["name"]] = prop
        if f.get("required"):
            required.append(f["name"])
    schema = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = required
    name = "submit_" + _slug(title)
    return {"name": name, "title": title, "access": "write",
            "description": f"Fill and submit the '{title}' form ({len(fields)} fields) in the connected application.",
            "input_schema": schema,
            "form": {"page": page_url, "action": form["action"], "method": form["method"], "form_id": form["id"],
                     "fields": [{"name": f["name"], "label": f["label"], "type": f["type"]} for f in fields]}}


def discover(base_url, username, password, request=None):
    """Sign in, walk the menu for data-entry pages and return (tools, info)."""
    session = Session(base_url, request, patience=40)
    signed_in = login(session, username, password) if username else {"url": session.base, "page": session.send("GET", session.base)[3]}
    landing = parse(signed_in["page"])
    seen, candidates, list_pages = set(), [], []
    for link in landing.links:
        href = link["href"].strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        try:
            url = session._absolute(href)
        except WebAppError:
            continue
        path = urlsplit(url).path
        if url in seen or SKIP_LINK.search(path) or SKIP_LINK.search(link["text"]):
            continue
        seen.add(url)
        if ENTRY_LINK.search(path) or re.search(r"\b(add|new|create)\b", link["text"], re.I):
            candidates.append((url, link["text"]))
        else:
            list_pages.append((url, link["text"]))
    tools, actions = [], set()
    for url, text in candidates[:MAX_PAGES]:
        try:
            status, final, _, html = session.send("GET", url)
        except WebAppError:
            continue
        if status >= 400:
            continue
        page = parse(html)
        for form in page.forms:
            if form["method"] != "post" or form["has_password"]:
                continue
            action = urljoin(final, form["action"] or final)
            if action in actions:
                continue
            title = text or page.heading or page.title or urlsplit(final).path
            tool = _tool_for(form, final, title.strip()[:60])
            if tool:
                actions.add(action)
                if any(t["name"] == tool["name"] for t in tools):
                    tool["name"] = (tool["name"] + "_" + _slug(urlsplit(action).path))[:64]
                tools.append(tool)
            if len(tools) >= MAX_FORMS:
                break
        if len(tools) >= MAX_FORMS:
            break
    lists = 0
    # Pages that look like lists first ("Manage customers", "/customer_list"), then other menu pages.
    list_pages.sort(key=lambda p: 0 if (LIST_LINK.search(urlsplit(p[0]).path) or LIST_TEXT.search(p[1])) else 1)
    for url, text in list_pages[:MAX_PAGES]:
        if lists >= MAX_LISTS:
            break
        try:
            status, final, _, html = session.send("GET", url)
        except WebAppError:
            continue
        table = main_table(html, limit=5)
        if status >= 400 or table is None:
            continue
        found = [table]
        page = parse(html)
        title = (text or page.heading or page.title or urlsplit(final).path).strip()[:60]
        name = "list_" + _slug(title)
        if any(t["name"] == name for t in tools):
            name = (name + "_" + _slug(urlsplit(final).path))[:64]
        tools.append({"name": name, "title": title, "access": "read",
                      "description": f"Read the records listed on '{title}' ({', '.join(found[0]['header'][:8])}).",
                      "input_schema": {"type": "object", "properties": {"search": {"type": "string", "description": "Only rows containing this text"},
                                                                        "limit": {"type": "integer", "minimum": 1, "maximum": 500, "description": "Maximum rows"}},
                                       "additionalProperties": False},
                      "list": {"page": final, "columns": found[0]["header"][:30]}})
        lists += 1
    tools.append({"name": "read_page", "title": "Read a page", "access": "read",
                  "description": "Open a page of the connected application and return its tables and visible text, for checking records.",
                  "input_schema": {"type": "object", "properties": {"path": {"type": "string", "description": "Path under the application address, for example /customer_list"}},
                                   "required": ["path"], "additionalProperties": False}})
    info = {"name": landing.title[:120] or urlsplit(base_url).hostname, "version": "web forms", "protocol": "web",
            "signed_in": bool(username), "forms": sum(t["access"] == "write" for t in tools), "lists": lists,
            "pages_checked": min(len(candidates), MAX_PAGES) + min(len(list_pages), MAX_PAGES)}
    return tools, info


# ---------------------------------------------------------------- calls

def _interpret(status, html, headers):
    text = html.strip()
    if "json" in headers.get("content-type", "") or text[:1] in "{[":
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            flag = next((data[k] for k in ("status", "success", "ok", "result") if k in data), None)
            message = next((str(data[k]) for k in ("message", "msg", "error", "detail") if data.get(k)), "")
            ok = flag in (1, "1", True, "success", "ok", "OK", "true", "Success")
            if flag is None:
                ok = status < 400 and not ERROR_WORDS.search(message)
            return ok, message or ("Saved" if ok else "The application rejected the record"), data
    message = _message(html)
    if status >= 400:
        return False, message or f"The application returned HTTP {status}", None
    if message and ERROR_WORDS.search(message) and not SUCCESS_WORDS.search(message):
        return False, message, None
    return True, message or "Submitted", None


FIELD_ERROR = re.compile(r"""(?is)<(\w+)[^>]*class=["'][^"']*(?:invalid-feedback|help-block|text-danger|field-error|error-text|errorlist|validation|form-error|is-invalid)[^"']*["'][^>]*>(.*?)</\1>""")


def _field_errors(html):
    """The messages a page shows next to its fields ("The ISBN has already been taken")."""
    found = []
    for _, chunk in FIELD_ERROR.findall(html):
        text = " ".join(unescape(re.sub(r"(?s)<[^>]+>", " ", chunk)).split())
        if 4 <= len(text) <= 200 and text not in found:
            found.append(text)
    return "; ".join(found[:3])


def _outcome(session, spec, page_url, status, final, headers, html):
    """(saved, confirmed, message, payload). A page without an error is not proof that anything was saved: the
    application has to say so, or move on from the form. Otherwise the record counts as not confirmed."""
    ok, message, payload = _interpret(status, html, headers)
    if payload is not None or not ok:
        return ok, ok, message, payload
    if _signed_out(session, status, html):
        return False, False, "The application asked to sign in again instead of saving the record.", None
    said = message != "Submitted" and bool(SUCCESS_WORDS.search(message))
    same_form = next((f for f in parse(html).forms if (spec["form_id"] and f["id"] == spec["form_id"]) or
                      urljoin(final, f["action"] or final) == urljoin(spec["page"], spec["action"] or spec["page"])), None)
    if same_form and not said:
        problem = _field_errors(html)
        if problem:
            return False, False, problem, None
        return True, False, "The application showed the form again and did not say that it saved the record.", None
    if said:
        return True, True, message, None
    text = visible_text(html, 300)
    if len(text) < 200 and SUCCESS_WORDS.search(text) and not ERROR_WORDS.search(text):
        return True, True, text, None
    if not same_form and final.split("?")[0].rstrip("/") != page_url.split("?")[0].rstrip("/") and \
            final.split("?")[0].rstrip("/") != urljoin(page_url, spec["action"] or page_url).split("?")[0].rstrip("/"):
        return True, True, "Saved", None  # the usual "saved, back to the list" answer
    return True, False, "The application did not say whether it saved the record.", None


def call(base_url, username, password, tool, arguments, request=None, session_key=None, patience=10):
    """Run one tool. With a session_key the sign-in is shared by every call for that connection."""
    state = _shared(session_key) if session_key else _Shared()
    with state.lock:
        try:
            for _ in range(2):
                session, fresh = _open(state, base_url, username, password, request, patience)
                result = _call(session, tool, arguments, can_sign_in_again=bool(username) and not fresh)
                state.used = time.time()
                if result is not None:
                    return result
                state.session = None  # the application signed us out: sign in once more and repeat
        except Busy as exc:
            state.blocked_until = time.time() + exc.retry_after
            raise
        except SignInError:
            state.session = None
            raise
    raise WebAppError("The application signed Aadhi out again. Test the connection, then try once more.")


def _call(session, tool, arguments, can_sign_in_again=False):
    """(result, is_error), or None when the session had ended and nothing was submitted."""
    if tool["name"] == "read_page":
        path = arguments.get("path", "")
        if not isinstance(path, str) or not path.startswith("/") or ".." in path or len(path) > 500:
            raise ValueError("Path must start with / and stay inside the application")
        status, url, _, html = session.send("GET", path)
        if can_sign_in_again and _signed_out(session, status, html):
            return None
        return {"status": status, "url": urlsplit(url).path, "tables": tables(html), "text": visible_text(html, 1500)}, status >= 400
    if tool.get("list"):
        status, url, _, html = session.send("GET", tool["list"]["page"])
        if can_sign_in_again and _signed_out(session, status, html):
            return None
        if status >= 400:
            return {"status": status, "records": [], "message": f"The page returned HTTP {status}"}, True
        limit = int(arguments.get("limit") or 200)
        result = records_from(html, arguments.get("search"), limit)
        if not result["records"]:
            # Many ERPs draw the table in the browser from an AJAX endpoint (DataTables); read that instead.
            loaded = ajax_records(session, html, url, arguments.get("search"), limit)
            if loaded is not None:
                result = loaded
        return {"status": status, **result}, False
    spec = tool["form"]
    status, page_url, _, html = session.send("GET", spec["page"])
    if can_sign_in_again and _signed_out(session, status, html):
        return None
    page = parse(html)
    form = next((f for f in page.forms if (spec["form_id"] and f["id"] == spec["form_id"]) or
                 urljoin(page_url, f["action"] or page_url) == urljoin(spec["page"], spec["action"] or spec["page"])), None)
    if form is None:
        raise WebAppError("The form was not found any more; test the connection to refresh it")
    data = {}
    for field in form["fields"]:
        if field.get("unchecked"):
            continue
        data[field["name"]] = field["value"]
    known = {f["name"] for f in form["fields"]}
    for name, value in arguments.items():
        if name not in known:
            raise ValueError(f"Unknown field {name}")
        data[name] = "" if value is None else str(value)
    try:
        status, final, headers, response = session.send("POST", form["action"] or page_url, data, ajax=True)
    except Unreachable:
        raise Uncertain("The connection broke while saving. Check in the application whether this record was added before trying it again.")
    ok, confirmed, message, payload = _outcome(session, spec, page_url, status, final, headers, response)
    result = {"submitted": ok, "confirmed": confirmed, "message": message[:300], "status": status}
    if payload is not None:
        result["response"] = {k: v for k, v in payload.items() if isinstance(v, (str, int, float, bool))}
    return result, not ok
