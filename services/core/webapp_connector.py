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
import secrets
import struct
import threading
import time
import zlib
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from . import connector_http

MAX_PAGES = 30
MAX_FORMS = 25
MAX_FIELDS = 60
SKIP_LINK = re.compile(r"logout|log-out|signout|sign-out|delete|remove|backup|restore|import|export|download|print|reset|password|language|locale|/lang(?:/|$)|setting|role|permission|user_?list|add_user|addon|module|\.(?:css|js|png|jpe?g|gif|svg|ico|pdf|zip)(?:$|\?)", re.I)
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

# Choice boxes that a script draws (Alpine, Vue, Livewire and similar): the choices are data in an attribute around a hidden field.
PICKER_ATTRIBUTES = ("x-data", "data-options", "data-items", "data-choices", ":options", "v-bind:options", "options")
BOUND = (":value", "x-bind:value", "v-bind:value", "x-model", "v-model", "wire:model", "wire:model.live", "wire:model.defer", "x-ref")


def _picker(text):
    """{"options", "value"} of a scripted choice box, or None when the text holds no list of choices."""
    sources = [text]
    for quoted in re.findall(r"JSON\.parse\(\s*'((?:[^'\\]|\\.)*)'", text)[:10]:
        try:
            sources.insert(0, json.loads('"' + quoted.replace("\\'", "'").replace('"', '\\"') + '"'))
        except ValueError:
            continue
    for source in sources:
        for start in [m.start() for m in re.finditer(r"\[\s*\{|\{\s*\"", source)][:10]:
            try:
                found, _ = json.JSONDecoder().raw_decode(source[start:])
            except ValueError:
                continue
            options = _choices(found)
            if options:
                chosen = re.search(r"\bvalue\s*:\s*[\"']([^\"']+)[\"']", text)
                return {"options": options, "value": chosen.group(1) if chosen and any(o["value"] == chosen.group(1) for o in options) else ""}
    return None


def _choices(found):
    if isinstance(found, dict):
        pairs = [(k, v) for k, v in found.items() if isinstance(v, str)]
        pairs = pairs if len(pairs) == len(found) else []
    else:
        pairs = []
        for item in found if isinstance(found, list) else []:
            if not isinstance(item, dict):
                return []
            value = next((item[k] for k in ("value", "id", "key", "code") if item.get(k) not in (None, "")), None)
            label = next((item[k] for k in ("label", "text", "name", "title") if item.get(k)), None)
            if value is None or isinstance(value, (dict, list)) or not isinstance(label, str):
                continue
            pairs.append((value, label))
    return [{"value": str(v), "label": " ".join(label.split())[:80], "selected": False} for v, label in pairs[:500]]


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
        self._label_box = None  # the radio button written inside its own label
        self._picker = None  # a choice box drawn by a script: its choices, until its hidden field takes them
        self._near = ""  # a label without "for" belongs to the next field
        self.starred = set()  # labels that end with "*"
        self._button = None
        self._link = None
        self._capture = None
        self._text = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if self._form is not None:
            for name in PICKER_ATTRIBUTES:
                if a.get(name):
                    self._picker = _picker(a[name]) or self._picker
        if tag == "form":
            self._form = {"action": a.get("action", ""), "method": (a.get("method") or "get").lower(), "enctype": a.get("enctype", "").lower(),
                          "id": a.get("id", ""), "classes": a.get("class", "").split(), "fields": [], "files": [], "buttons": [], "has_password": False}
            self._near, self._picker = "", None
        elif "disabled" in a and tag in ("input", "select", "textarea", "button"):
            return  # a browser does not send these
        elif tag == "input" and self._form is not None and (a.get("type") or "text").lower() in ("submit", "image"):
            self._form["buttons"].append({"name": a.get("name", ""), "value": a.get("value", "Submit"), "text": a.get("value", ""), "id": a.get("id", "")})
        elif tag == "button" and self._form is not None:
            if (a.get("type") or "submit").lower() == "submit":
                self._button = {"name": a.get("name", ""), "value": a.get("value", ""), "text": "", "id": a.get("id", "")}
        elif tag == "input" and self._form is not None and a.get("name"):
            kind = (a.get("type") or "text").lower()
            if kind == "password":
                self._form["has_password"] = True
            if kind in ("button", "reset"):
                return
            if kind == "file":
                self._form["files"].append({"name": a["name"], "id": a.get("id", ""), "required": "required" in a, "accept": a.get("accept", ""), "near": self._take_near()})
                return
            if kind == "radio":
                self._radio(a)
                return
            if kind == "checkbox" and "checked" not in a:
                self._form["fields"].append({"name": a["name"], "type": kind, "value": a.get("value", "on"), "id": a.get("id", ""), "unchecked": True})
                return
            if kind == "hidden" and not a.get("value") and any(k in BOUND for k in a):
                # The page's script writes the person's choice in this field.
                picker, self._picker = self._picker or {"options": [], "value": ""}, None
                self._form["fields"].append({"name": a["name"], "type": "select", "value": picker["value"], "id": a.get("id", ""), "required": False,
                                             "options": picker["options"], "picker": True, "near": self._take_near()})
                return
            self._form["fields"].append({"name": a["name"], "type": kind, "value": a.get("value", "on" if kind == "checkbox" else ""), "id": a.get("id", ""),
                                         "required": "required" in a, "placeholder": a.get("placeholder", ""),
                                         "near": "" if kind in ("hidden", "checkbox") else self._take_near()})
        elif tag == "select" and self._form is not None and a.get("name"):
            self._select = {"name": a["name"], "type": "select", "value": "", "id": a.get("id", ""), "required": "required" in a, "options": [], "near": self._take_near()}
        elif tag == "option" and self._select is not None:
            self._end_option()  # "</option>" may be left out
            self._option = {"value": a.get("value"), "label": "", "selected": "selected" in a}
        elif tag == "textarea" and self._form is not None and a.get("name"):
            self._textarea = {"name": a["name"], "type": "textarea", "value": "", "id": a.get("id", ""), "required": "required" in a, "placeholder": a.get("placeholder", ""), "near": self._take_near()}
        elif tag == "label":
            self._label_for, self._label_text, self._label_box = a.get("for", ""), [], None
        elif tag == "a" and a.get("href"):
            self._link = {"href": a["href"], "text": []}
        elif tag in ("title", "h1", "h2", "h3", "h4"):
            self._capture, self._text = tag, []

    def _take_near(self):
        near, self._near = self._near, ""
        return near

    def _end_option(self):
        if self._option is not None and self._select is not None:
            value = self._option["value"] if self._option["value"] is not None else self._option["label"].strip()
            self._select["options"].append({"value": value, "label": self._option["label"].strip()[:80], "selected": self._option["selected"]})
        self._option = None

    def _radio(self, a):
        """Radio buttons of one name are one choice, like a select."""
        group = next((f for f in self._form["fields"] if f["type"] == "radio" and f["name"] == a["name"]), None)
        if group is None:
            group = {"name": a["name"], "type": "radio", "value": "", "id": "", "required": False, "options": [], "near": self._take_near()}
            self._form["fields"].append(group)
        option = {"value": a.get("value", "on"), "label": "", "id": a.get("id", ""), "selected": "checked" in a}
        group["options"].append(option)
        group["required"] = group["required"] or "required" in a
        if option["selected"]:
            group["value"] = option["value"]
        if self._label_for is not None:
            self._label_box = option

    def handle_endtag(self, tag):
        if tag == "form" and self._form is not None:
            self.forms.append(self._form)
            self._form = None
        elif tag == "select" and self._select is not None:
            self._end_option()
            chosen = next((o for o in self._select["options"] if o["selected"]), None)
            first = next((o for o in self._select["options"] if o["value"]), None)
            self._select["value"] = (chosen or first or {"value": ""})["value"] or ""
            if self._form is not None:
                self._form["fields"].append(self._select)
            self._select = None
        elif tag == "option":
            self._end_option()
        elif tag == "textarea" and self._textarea is not None:
            if self._form is not None:
                self._form["fields"].append(self._textarea)
            self._textarea = None
        elif tag == "label" and self._label_for is not None:
            text = " ".join("".join(self._label_text).split())
            name = text.strip("*: ").strip()
            if self._label_box is not None:
                self._label_box["label"] = name[:80]
            elif name:
                if self._label_for:
                    self.labels[self._label_for] = name
                else:
                    self._near = name
                if "*" in text:
                    self.starred.add(self._label_for or name)
            self._label_for = self._label_box = None
        elif tag == "button" and self._button is not None:
            self._button["text"] = " ".join(self._button["text"].split())
            if self._form is not None:
                self._form["buttons"].append(self._button)
            self._button = None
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
        if self._button is not None:
            self._button["text"] += data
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
        for field in form["fields"] + form["files"]:
            near = field.get("near", "")
            field["label"] = parser.labels.get(field.get("id"), "") or near or field.get("placeholder", "") or _pretty(field["name"])
            field["starred"] = field.get("id") in parser.starred or bool(near) and near in parser.starred
            for option in field.get("options", []) if field.get("type") == "radio" else []:
                option["label"] = option["label"] or parser.labels.get(option["id"], "") or option["value"]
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
        self.cookies, self.scripts = {}, {}
        self.user_field = None
        self.patience = patience  # seconds this session may still spend waiting for a busy application
        self._request = request or connector_http.request

    def _absolute(self, url):
        target = urljoin(self.base, url)
        parsed = urlsplit(target)
        if parsed.hostname != self.host or parsed.scheme not in ("https", "http"):
            raise WebAppError("The application tried to leave its own address")
        return target.split("#")[0]

    def same_site(self, url, page_url):
        return urlsplit(urljoin(page_url, url)).hostname == self.host

    def script(self, url):
        """A script file of the application, read once for each sign-in."""
        if url not in self.scripts:
            try:
                status, _, _, text = self.send("GET", url)
            except WebAppError:
                status, text = 0, ""
            self.scripts[url] = text[:400_000] if 200 <= status < 300 else ""
        return self.scripts[url]

    def send(self, method, url, data=None, *, ajax=False, follow=True, referer=None, files=None):
        url = self._absolute(url)
        redirects = waits = 0
        self.moved = False  # whether the application answered by sending the browser to another page
        while redirects < 6:
            headers = {"Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
                       "User-Agent": "Mozilla/5.0 (compatible; AADHI-Agent/1.0; +https://aadhi.io)"}
            if self.cookies:
                headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            body = None
            if data is not None:
                if files is None:
                    body = urlencode(data, doseq=True).encode()
                    headers["Content-Type"] = "application/x-www-form-urlencoded"
                else:
                    body, headers["Content-Type"] = _multipart(data, files)
                headers["Origin"] = f"{urlsplit(self.base).scheme}://{self.host}"
                headers["Referer"] = referer or url  # the page with the form: many applications send errors back there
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
                self.moved = True
                url = self._absolute(response_headers["location"])
                if status in (301, 302, 303):
                    method, data = "GET", None
                continue
            return status, url, response_headers, raw.decode("utf-8", "replace")
        raise WebAppError("Too many redirects")


OTHER_BUTTON = re.compile(r"\b(cancel|reset|back|close|clear|delete|remove|search|preview|draft)\b", re.I)


def _pressed(form):
    """The name and value of the button a person would press. Many applications save only when they receive it."""
    usual = [b for b in form["buttons"] if not OTHER_BUTTON.search(b["text"] + " " + b["name"])]
    button = next(iter(usual), None)
    return {button["name"]: button["value"]} if button and button["name"] else {}


PICTURE = re.compile(r"image|photo|picture|cover|thumb|logo|avatar|banner", re.I)


def _is_picture(field):
    return "image" in field["accept"] or bool(PICTURE.search(field["name"] + " " + field["label"]))


def _placeholder_picture(width=400, height=600):
    """A plain grey PNG, for sample records in applications that insist on a picture."""
    chunk = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))  # noqa: E731
    rows = (b"\x00" + b"\xd8\xdd\xe6" * width) * height
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def _multipart(data, files):
    """A form with file boxes, as a browser sends it. `files` has the content of each box, or None when no file is chosen."""
    boundary = "----AadhiForm" + secrets.token_hex(12)
    clean = lambda name: str(name).replace('"', "%22").replace("\r", "%0D").replace("\n", "%0A")  # noqa: E731
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{clean(name)}"\r\n\r\n{one}\r\n'
             for name, value in data.items() for one in (value if isinstance(value, list) else [value])]
    body = "".join(parts).encode()
    for name, content in files.items():
        kind = "image/png" if content else "application/octet-stream"
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{clean(name)}"; filename="{"placeholder.png" if content else ""}"\r\n'
                 f"Content-Type: {kind}\r\n\r\n").encode() + (content or b"") + b"\r\n"
    return body + f"--{boundary}--\r\n".encode(), "multipart/form-data; boundary=" + boundary


def _sign_in_links(session, page, page_url):
    """Links on a public page that lead to its sign-in page, staff pages first, at most four."""
    found = []
    for link in page.links:
        href = link["href"].strip()
        if not (SIGN_IN_TEXT.search(link["text"]) or SIGN_IN_PATH.search(urlsplit(href).path)):
            continue
        try:
            url = session._absolute(urljoin(page_url, href))
        except WebAppError:
            continue
        if url not in found:
            found.append(url)
    found.sort(key=lambda url: 0 if re.search(r"admin|staff", url, re.I) else 1)
    return found[:4]


SIGN_IN_TEXT = re.compile(r"\b(log ?in|sign ?in)\b", re.I)
SIGN_IN_PATH = re.compile(r"(?:^|/)(?:log-?in|sign-?in)(?:[/.]|$)", re.I)


def login(session, username, password, login_path=""):
    """Find the sign-in form (a form with a password box) and submit it."""
    status, url, _, html = session.send("GET", login_path or session.base)
    page = parse(html)
    form = next((f for f in page.forms if f["has_password"]), None)
    if form is None and not login_path:
        # The address opens a public home page: go to its sign-in page, like a person would.
        for link in _sign_in_links(session, page, url):
            status, url, _, html = session.send("GET", link)
            page = parse(html)
            form = next((f for f in page.forms if f["has_password"]), None)
            if form is not None:
                break
    if form is None:
        if status < 400:
            raise WebAppError("Aadhi did not find a sign-in form at this address. Use the address of the page where you type your user name and password.")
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
    data.update({k: v for k, v in _pressed(form).items() if k not in data})
    status, final_url, _, after = session.send(form["method"].upper() if form["method"] == "post" else "POST", urljoin(url, form["action"] or url), data, referer=url)
    if status >= 400:
        raise WebAppError(f"Sign-in failed (HTTP {status})")
    if any(f["has_password"] and any(x["name"] == user_field for x in f["fields"]) for f in parse(after).forms):
        message = _message(after, html)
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


MESSAGE_BOX = (r'(?is)<(div|p|li)[^>]*class=["\'][^"\']*(?:alert|error|danger|message|toast|notice|flash)[^"\']*["\'][^>]*>(.*?)</\1>',
               r'(?is)<(span)[^>]*class=["\'][^"\']*(?:error|invalid)[^"\']*["\'][^>]*>(.*?)</span>')
# Messages an application shows with a script: toastr.error("..."), Swal.fire({... text: "..."}), alert("...")
MESSAGE_JS = (r"""(?is)toastr\s*\.\s*\w+\(\s*(["'`])(.{3,300}?)\1""", r"""(?is)\b(?:swal|Swal\.fire)\(\s*\{[^}]*?\b(?:text|html|title)\s*:\s*(["'`])(.{3,300}?)\1""",
              r"""(?is)\b(?:swal|Swal\.fire)\(\s*(["'`])(.{3,300}?)\1""", r"""(?is)(?<![\w.])(?:window\.)?alert\(\s*(["'`])(.{3,300}?)\1""")
PROBLEM_TEXT = re.compile(r"((?:SQLSTATE|Duplicate entry|Incorrect (?:date|integer|decimal|string)|Data too long|Column '[^']+' cannot be null|Field '[^']+' doesn't have|"
                          r"Fatal error|Undefined (?:index|array key|variable|offset))[^<]{0,200})", re.I)


def _plain(chunk):
    return " ".join(unescape(re.sub(r"(?s)<[^>]+>", " ", chunk)).split())


def _messages(html):
    found = [f"{title}: {text}" if title.lower().strip("!. ") not in ("error", "oops", "success", "warning") else text
             for _, title, _, text in re.findall(r"""(?is)\b(?:swal|Swal\.fire)\(\s*(["'`])(.{2,120}?)\1\s*,\s*(["'`])(.{3,300}?)\3""", html)]
    for pattern in MESSAGE_BOX + MESSAGE_JS:
        for _, chunk in re.findall(pattern, html):
            text = _plain(chunk)
            if 3 <= len(text) <= 300 and text not in found:
                found.append(text)
    return found


def _message(html, before=""):
    """What the page tells the person. Texts that were already on the page before the form was sent say nothing about it."""
    old = set(_messages(before)) if before else set()
    return next((m for m in _messages(html) if m not in old), "")


# ---------------------------------------------------------------- discovery

def _tool_for(form, page_url, title):
    fields = [f for f in form["fields"] if f["type"] not in ("hidden",) and not f.get("unchecked")][:MAX_FIELDS]
    if len(fields) < 2:
        return None
    props, required = {}, []
    for f in fields:
        prop = {"type": "string", "title": f["label"][:80], "description": f["label"][:120]}
        if f["type"] in ("select", "radio") and 1 <= len(f.get("options", [])) <= 500:
            prop["enum"] = [o["value"] for o in f["options"]]
            prop["x-labels"] = [o["label"] or o["value"] for o in f["options"]]
            prop["description"] += " (one of: " + ", ".join(o["label"] or o["value"] for o in f["options"][:12]) + ")"
        if f.get("picker"):
            prop["x-pick"] = True  # the page does not say whether it is needed, so the person sees it before approving
        if f["type"] == "email":
            prop["format"] = "email"
        if f["type"] == "date":
            prop["format"] = "date"
            prop["description"] += " (a full date, YYYY-MM-DD)"
        props[f["name"]] = prop
        if f.get("required") or f.get("starred"):
            required.append(f["name"])
    for f in form["files"]:
        if _is_picture(f) and f["name"] not in props:
            props[f["name"]] = {"type": "string", "title": f["label"][:80], "enum": ["placeholder"], "x-labels": ["A plain placeholder picture"],
                                "description": f["label"][:80] + ": a picture. Leave it out, or choose a plain placeholder picture for sample records"}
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
            url = session._absolute(urljoin(signed_in["url"], href))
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

def _interpret(status, html, headers, before=""):
    text = html.strip()
    if "json" in headers.get("content-type", "") or text[:1] in "{[":
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            flag = next((data[k] for k in ("status", "success", "ok", "result") if k in data), None)
            message = next((str(data[k]) for k in ("message", "msg", "error", "detail") if data.get(k) and not isinstance(data[k], (dict, list))), "")
            refused = next((data[k] for k in ("errors", "error", "messages") if isinstance(data.get(k), (dict, list)) and data[k]), None)
            if refused:  # {"errors": {"isbn": ["The ISBN has already been taken."]}}
                texts = [t for v in (refused.values() if isinstance(refused, dict) else refused) for t in (v if isinstance(v, list) else [v])]
                return False, "; ".join(_plain(str(t)) for t in texts[:3]) or message, data
            ok = flag in (1, "1", True, "success", "ok", "OK", "true", "Success")
            if flag is None:
                ok = status < 400 and not ERROR_WORDS.search(message)
            return ok, message or ("Saved" if ok else "The application rejected the record"), data
    message = _message(html, before)
    if status >= 400:
        return False, message or f"The application returned HTTP {status}", None
    if message and ERROR_WORDS.search(message) and not SUCCESS_WORDS.search(message):
        return False, message, None
    return True, message or "Submitted", None


FIELD_ERROR = re.compile(r"""(?is)<(\w+)[^>]*class=["'][^"']*(?:invalid-feedback|help-block|text-danger|field-error|error-text|errorlist|validation|form-error|is-invalid)[^"']*["'][^>]*>(.*?)</\1>""")


def _field_errors(html, before=""):
    """The messages a page shows next to its fields ("The ISBN has already been taken")."""
    found = []
    old = {_plain(chunk) for _, chunk in FIELD_ERROR.findall(before)}
    for _, chunk in FIELD_ERROR.findall(html):
        text = " ".join(unescape(re.sub(r"(?s)<[^>]+>", " ", chunk)).split())
        if 4 <= len(text) <= 200 and text not in found and text not in old:
            found.append(text)
    return "; ".join(found[:3])


ASKS = re.compile(r"\b(required?|must|invalid|already|please|select|choose|cannot|can't|not|missing|empty|failed?|error|wrong|allowed|exists?|unique|mandatory|denied|permission|limit)\b", re.I)


REFUSAL = re.compile(r"\b(?:is|are) (?:required|invalid|not valid)\b|\bmust (?:be|not|have|contain)\b|\b(?:already|has) been taken\b|\balready (?:exists?|in use)\b", re.I)


def _news(html, before, sent):
    """What the page says now and did not say before the form was sent, wherever it says it: applications have endless ways to show a reason."""
    def said(page):
        scripts = " ".join(re.findall(r"(?is)<script[^>]*>(.*?)</script>", page))
        shown = re.split(r"(?s)<[^>]+>", re.sub(r"(?is)<(script|style|noscript|textarea|option)[^>]*>.*?</\1>", "<br>", page))
        quoted = [m.group(2) for m in re.finditer(r"""(["'`])((?:\\.|(?!\1)[^\\\n<>{}]){6,300})\1""", scripts) if " " in m.group(2).strip()]
        return [t for t in (" ".join(unescape(x).split()) for x in shown + quoted) if 6 <= len(t) <= 300 and re.search(r"[^\W\d_]{3}", t)]
    old, values, new = set(said(before)), {v.strip() for v in sent if v.strip()}, []
    for text in said(html):
        if text not in old and text not in values and text not in new:
            new.append(text)
    asking = [t for t in new if ASKS.search(t)]
    return "; ".join((asking or new[:2])[:3])


# A form that a script sends: $('#book').on('submit', function(e){ e.preventDefault(); $.ajax({url: '/books/store', type: 'POST', ...
SENDS = re.compile(r"\$\.(?:ajax|post)\b|\bfetch\(|\baxios\b|ajaxSubmit|ajaxForm|XMLHttpRequest")
SEND_URL = re.compile(r"""(?:\burl\s*:|\$\.post\(|\bfetch\(|\baxios\.post\(|\baxios\()\s*(?:\w+\s*\+\s*)?(["'`])([^"'`\s$]+)\1""")
SAVES = re.compile(r"store|save|add|creat|insert|submit|new|post", re.I)


def _script_target(session, html, form, page_url):
    """(sent by a script, address). A browser sends a form to its action, unless a script of the page sends it somewhere else."""
    action = urljoin(page_url, form["action"] or page_url)  # relative to the page, not to the start page
    names = ["#" + form["id"]] * bool(form["id"]) + ["#" + b["id"] for b in form["buttons"] if b["id"]] + ["." + c for c in form["classes"] if not re.match(r"form|row|col|needs", c)]
    if not names:
        return False, action
    scripts = re.findall(r"(?is)<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html)
    for src in re.findall(r"""(?is)<script[^>]*\bsrc=["']([^"']+)["']""", html):
        if len(scripts) > 40 or not session.same_site(src, page_url) or re.search(r"jquery|bootstrap|vendor|plugin|popper|select2|datatable|chart|editor|\.min\.js", src, re.I):
            continue
        scripts.append(session.script(urljoin(page_url, src)))
    for script in scripts:
        for name in names:
            for found in re.finditer(r"""["'`][^"'`]*""" + re.escape(name) + r"""(?![\w-])[^"'`]*["'`]""", script):
                handler = re.split(r"""\n\s*(?:\$|jQuery)\(\s*["'`]""", script[found.end():found.end() + 4000])[0]
                start = re.search(r"submit|click|ajaxForm", script[max(0, found.start() - 40):found.start()] + handler[:200])  # also $(document).on('submit', '#book', ...
                sends = SENDS.search(handler) if start else None
                if not sends:
                    continue
                url = SEND_URL.search(handler, max(0, sends.start() - 5))
                if url and SAVES.search(url.group(2)) and session.same_site(url.group(2), page_url):
                    return True, urljoin(page_url, url.group(2))
                return True, action
    return False, action


def _outcome(session, spec, page_url, status, final, headers, html, before="", hints="", sent=()):
    """(saved, confirmed, message, payload). A page without an error is not proof that anything was saved: the
    application has to say so, or move on from the form. Otherwise the record counts as not confirmed."""
    ok, message, payload = _interpret(status, html, headers, before)
    if payload is not None or not ok:
        return ok, ok, message, payload
    if _signed_out(session, status, html):
        return False, False, "The application asked to sign in again instead of saving the record.", None
    said = message != "Submitted" and bool(SUCCESS_WORDS.search(message))
    moved = getattr(session, "moved", False)
    names = {f["name"] for f in spec.get("fields", [])}
    # The list of records often has a search form with the same address, so the form counts as shown again only with its own fields.
    same_form = next((f for f in parse(html).forms if ((spec["form_id"] and f["id"] == spec["form_id"]) or
                      urljoin(final, f["action"] or final) == urljoin(spec["page"], spec["action"] or spec["page"])) and
                      f["method"] == "post" and (not names or 2 * len(names & {x["name"] for x in f["fields"]}) >= len(names))), None)
    if same_form and not said:
        problem = _field_errors(html, before)
        if problem:
            return False, False, problem, None
        technical = PROBLEM_TEXT.search(visible_text(html, 20000))
        if technical and technical.group(1) not in visible_text(before, 20000):
            return False, False, f"The application had an error while saving: {technical.group(1).strip()[:200]}", None
        news = _news(html, before, sent) if message == "Submitted" else ""
        if news:
            message = news
        if message != "Submitted" and REFUSAL.search(message):
            return False, False, message[:300], None  # a clear no, so nothing has to be looked up or doubted
        if message != "Submitted":
            return True, False, f"The application showed the form again and answered: “{message[:250]}”." + hints, None
        return True, False, "The application showed the form again and did not say that it saved the record." + hints, None
    if said:
        return True, True, message, None
    text = visible_text(html, 300)
    if len(text) < 200 and SUCCESS_WORDS.search(text) and not ERROR_WORDS.search(text):
        return True, True, text, None
    if not same_form and final.split("?")[0].rstrip("/") != page_url.split("?")[0].rstrip("/") and \
            (moved or final.split("?")[0].rstrip("/") != urljoin(page_url, spec["action"] or page_url).split("?")[0].rstrip("/")):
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


def read_form(base_url, username, password, tool, session_key=None):
    """The same form tool as the application shows it now: new fields, new choices in its lists, changed rules."""
    return call(base_url, username, password, tool, None, session_key=session_key)[0]


def _and(names):
    names = [n[:60] for n in names[:6]]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _date(value, label):
    """A date box only takes a full date. Usual ways to write one are turned around; anything else is said, not sent."""
    for pattern in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value.strip(), pattern).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise WebAppError(f"Not sent, because {label} needs a full date such as 2026-05-31, and this record has “{value[:40]}”.")


PAGE_WORDS = ("page", "p", "pg", "pagina", "per_page", "offset", "start")
MAX_LIST_PAGES = 8


def _more_pages(session, html, url, result, search, limit):
    """Lists often show 10 rows at a time ("?page=2"). Reads the following pages and the last ones, where new records often are."""
    here, found = urlsplit(url), {}
    for link in parse(html).links:
        try:
            target = urlsplit(session._absolute(urljoin(url, link["href"])))
        except WebAppError:
            continue
        if target.path.rstrip("/") != here.path.rstrip("/"):
            tail = re.fullmatch(re.escape(here.path.rstrip("/")) + r"/(\d{1,6})", target.path.rstrip("/"))
            number = int(tail.group(1)) if tail and link["text"].strip().isdigit() else None  # "/books/20" behind a page number
        else:
            number = next((int(v[0]) for k, v in parse_qs(target.query).items() if k.lower() in PAGE_WORDS and v[0].isdigit()), None)
        if number is not None and number > 0:
            found.setdefault(number, target.geturl())
    current = next((int(v[0]) for k, v in parse_qs(here.query).items() if k.lower() in PAGE_WORDS and v[0].isdigit()), None)
    order = [n for n in sorted(found) if n != current and not (n == 1 and current is None)]
    if len(order) >= MAX_LIST_PAGES:
        order = order[:MAX_LIST_PAGES - 4] + order[-3:]
    seen = {json.dumps(r, sort_keys=True) for r in result["records"]}
    for number in order:
        if len(result["records"]) >= limit:
            break
        try:
            status, _, _, more = session.send("GET", found[number])
        except Busy:
            break  # what was read so far is still right
        except WebAppError:
            continue
        rows = records_from(more, search, limit)["records"] if status < 400 else []
        for row in rows:
            key = json.dumps(row, sort_keys=True)
            if key not in seen and len(result["records"]) < limit:
                seen.add(key)
                result["records"].append(row)
    result["message"] = f"Read {len(result['records'])} records"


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
        if result["records"]:
            _more_pages(session, html, url, result, arguments.get("search"), limit)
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
    if arguments is None:
        return {**(_tool_for(form, spec["page"], tool["title"]) or tool), "name": tool["name"]}, False
    data = {}
    for field in form["fields"]:
        if field.get("unchecked") or field["type"] == "radio" and not field["value"]:
            continue
        if field["name"] in data and field["name"].endswith("[]"):
            data[field["name"]] = [*(data[field["name"]] if isinstance(data[field["name"]], list) else [data[field["name"]]]), field["value"]]
        else:
            data[field["name"]] = field["value"]
    known = {f["name"]: f for f in form["fields"]}
    pictures = {f["name"] for f in form["files"] if _is_picture(f) and arguments.get(f["name"]) == "placeholder"}
    for name, value in arguments.items():
        if any(f["name"] == name for f in form["files"]):
            continue
        if name not in known:
            raise ValueError(f"Unknown field {name}")
        data[name] = "" if value is None else str(value)
        if known[name]["type"] == "date" and data[name]:
            data[name] = _date(data[name], known[name]["label"])
    visible = [f for f in form["fields"] if f["type"] != "hidden" and not f.get("unchecked")]
    empty = [f for f in visible if not str(data.get(f["name"], "")).strip()]
    needed = [f["label"] for f in empty if f.get("required")]
    if needed:  # a browser would not send the form either
        raise WebAppError(f"Not sent, because the application needs {_and(needed)}. Fill it in and try again." + (
            " Aadhi found no choices for it; add one in the application first." if any(f["type"] == "select" and not any(o["value"] for o in f["options"]) for f in empty if f.get("required")) else ""))
    data.update({k: v for k, v in _pressed(form).items() if k not in data})
    files = {f["name"]: _placeholder_picture() if f["name"] in pictures else None for f in form["files"]} if "multipart" in form["enctype"] or pictures else None
    unfilled = [f for f in form["files"] if f["name"] not in pictures]
    missing = [f["label"] for f in empty if f.get("starred")] + [f["label"] + " (a file)" for f in unfilled if f.get("required") or f.get("starred")]
    others = [f["label"] for f in empty] + [f["label"] + " (a file)" for f in unfilled]
    hints = f" It marks these as needed, and they were empty: {_and(missing)}." if missing else f" These were empty, and one of them may be needed: {_and(others)}." if others else ""
    by_script, target = _script_target(session, html, form, page_url)
    try:
        status, final, headers, response = session.send("POST", target, data, ajax=by_script, referer=page_url, files=files)
    except Unreachable:
        raise Uncertain("The connection broke while saving. Check in the application whether this record was added before trying it again.")
    ok, confirmed, message, payload = _outcome(session, spec, page_url, status, final, headers, response, html, hints, [v for v in data.values() if isinstance(v, str)])
    result = {"submitted": ok, "confirmed": confirmed, "message": message[:500], "status": status}
    if payload is not None:
        result["response"] = {k: v for k, v in payload.items() if isinstance(v, (str, int, float, bool))}
    return result, not ok
