"""External material for AI answers: web pages fetched by URL and uploaded files.

Web fetches connect only to validated public IPv4 addresses (the same policy as the
browser egress check) and pin the connection to that address, so DNS rebinding
cannot redirect a fetch into the private network. Redirects are re-validated.
"""
import base64
import csv
import http.client
import io
import json
import os
import re
import secrets
import socket
import ssl
import time
import zipfile
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree
from . import browser_egress, identity, storage

MAX_PAGE_BYTES = 3_000_000
MAX_SOURCE_CHARS = 60_000
USER_AGENT = "AadhiBot/1.0 (+https://aadhi.online)"
URL_PATTERN = re.compile(r"https?://[^\s<>\"'`)\]]+", re.I)


class SourceError(ValueError):
    pass


# ------------------------------------------------------------ web pages -----

class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, address, port, timeout):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._address = address

    def connect(self):
        sock = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host, address, port, timeout):
        super().__init__(host, port, timeout=timeout)
        self._address = address

    def connect(self):
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


def _get(url, *, resolver=socket.getaddrinfo, timeout=12, accept="text/html,application/xhtml+xml,text/plain,application/json;q=0.9,*/*;q=0.5"):
    for _ in range(4):
        try:
            destination = browser_egress.public_destination(url, resolver)
        except ValueError as exc:
            raise SourceError(f"Blocked address: {exc}") from None
        parts = urlsplit(url)
        cls = _PinnedHTTPS if parts.scheme == "https" else _PinnedHTTP
        conn = cls(destination["host"], destination["addresses"][0], destination["port"], timeout)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        try:
            conn.request("GET", path, headers={"User-Agent": USER_AGENT, "Accept": accept, "Accept-Language": "en;q=0.9,*;q=0.5"})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308) and response.getheader("Location"):
                url = urljoin(url, response.getheader("Location"))
                conn.close()
                continue
            if response.status >= 400:
                raise SourceError(f"The site returned HTTP {response.status}")
            body = response.read(MAX_PAGE_BYTES + 1)
            return url, response.getheader("Content-Type") or "", body[:MAX_PAGE_BYTES]
        except (OSError, http.client.HTTPException) as exc:
            raise SourceError(f"Could not reach the site: {exc}") from None
        finally:
            conn.close()
    raise SourceError("Too many redirects")


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "iframe", "template", "aside"}
    BLOCK = {"p", "div", "section", "article", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "blockquote", "table", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.parts = []
        self.title = ""
        self.in_title = False
        self.description = ""

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "title":
            self.in_title = True
        elif tag == "meta":
            a = dict(attrs)
            if (a.get("name") or a.get("property") or "").lower() in ("description", "og:description") and a.get("content"):
                self.description = self.description or a["content"]
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag in ("h1", "h2", "h3") and not self.skip:
            self.parts.append("## " if tag != "h1" else "# ")
        if tag == "li" and not self.skip:
            self.parts.append("- ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag == "title":
            self.in_title = False
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


def html_to_text(html):
    parser = _TextExtractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        pass
    text = "".join(parser.parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n\s*", "\n\n", text).strip()
    return parser.title.strip(), parser.description.strip(), text


def _decode(body, content_type):
    match = re.search(r"charset=([\w-]+)", content_type, re.I)
    for encoding in ([match.group(1)] if match else []) + ["utf-8", "latin-1"]:
        try:
            return body.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", "replace")


def fetch_url(url, *, resolver=socket.getaddrinfo):
    """Fetch a public web page and return {url,title,text}."""
    final, content_type, body = _get(url, resolver=resolver)
    kind = content_type.split(";")[0].strip().lower()
    if kind == "application/pdf" or body[:5] == b"%PDF-":
        text = extract_text("page.pdf", body)
        title = final.rsplit("/", 1)[-1]
    elif kind in ("application/json",) or kind.endswith("+json"):
        title, text = final, _decode(body, content_type)
    elif kind.startswith("text/plain") or kind in ("text/csv", "text/markdown"):
        title, text = final, _decode(body, content_type)
    else:
        title, description, text = html_to_text(_decode(body, content_type))
        if description and description not in text[:2000]:
            text = description + "\n\n" + text
    return {"url": final, "title": (title or final)[:300], "text": text[:MAX_SOURCE_CHARS], "truncated": len(text) > MAX_SOURCE_CHARS}


def urls_in(text, limit=3):
    found = []
    for match in URL_PATTERN.findall(text or ""):
        url = match.rstrip(".,;:!?")
        if url not in found:
            found.append(url)
    return found[:limit]


# ---------------------------------------------------------------- files -----

TEXT_EXTENSIONS = {"txt", "md", "markdown", "csv", "tsv", "json", "xml", "html", "htm", "yaml", "yml", "log", "ini", "toml", "sql",
                   "py", "js", "ts", "tsx", "jsx", "java", "kt", "swift", "go", "rs", "c", "h", "cpp", "cs", "php", "rb", "sh", "ps1",
                   "css", "scss", "dart", "sol", "vue", "svelte", "env.example", "rtf"}
IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}
MAX_FILE_BYTES = 15_000_000
MAX_IMAGE_BYTES = 5_000_000


def _ext(name):
    name = (name or "").lower()
    return name.rsplit(".", 1)[-1] if "." in name else ""


def _xml_text(data, tag_suffixes):
    root = ElementTree.fromstring(data)
    out = []
    for el in root.iter():
        if any(el.tag.endswith(s) for s in tag_suffixes) and el.text:
            out.append(el.text)
    return out


def _docx(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root = ElementTree.fromstring(z.read("word/document.xml"))
    paragraphs = []
    for p in root.iter():
        if p.tag.endswith("}p"):
            paragraphs.append("".join(t.text or "" for t in p.iter() if t.tag.endswith("}t")))
    return "\n".join(x for x in paragraphs if x.strip())


def _pptx(data):
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[0]))
        for i, name in enumerate(slides, 1):
            out.append(f"## Slide {i}\n" + "\n".join(_xml_text(z.read(name), ("}t",))))
    return "\n\n".join(out)


def _xlsx(data):
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ElementTree.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root:
                shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))
        sheets = sorted(n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        for name in sheets[:10]:
            root = ElementTree.fromstring(z.read(name))
            rows = []
            for row in root.iter():
                if not row.tag.endswith("}row"):
                    continue
                cells = []
                for c in row:
                    if not c.tag.endswith("}c"):
                        continue
                    v = next((x.text for x in c if x.tag.endswith("}v")), None)
                    if c.get("t") == "s" and v is not None and v.isdigit() and int(v) < len(shared):
                        v = shared[int(v)]
                    elif c.get("t") == "inlineStr":
                        v = "".join(t.text or "" for t in c.iter() if t.tag.endswith("}t"))
                    cells.append(v or "")
                rows.append(",".join(cells))
                if len(rows) >= 2000:
                    break
            out.append(f"## {name.rsplit('/', 1)[-1]}\n" + "\n".join(rows))
    return "\n\n".join(out)


def _pdf(data):
    try:
        from pypdf import PdfReader
    except ImportError:
        raise SourceError("PDF support is not installed on the server") from None
    reader = PdfReader(io.BytesIO(data))
    pages = []
    for i, page in enumerate(reader.pages[:300], 1):
        try:
            pages.append(f"[Page {i}]\n" + (page.extract_text() or ""))
        except Exception:
            continue
    text = "\n\n".join(pages).strip()
    if not re.search(r"\w{3}", text.replace("[Page", "")):
        raise SourceError("This PDF has no selectable text (it may be a scan). Upload the pages as images instead.")
    return text


def extract_text(name, data):
    ext = _ext(name)
    try:
        if ext == "pdf" or data[:5] == b"%PDF-":
            return _pdf(data)
        if ext == "docx":
            return _docx(data)
        if ext == "pptx":
            return _pptx(data)
        if ext in ("xlsx", "xlsm"):
            return _xlsx(data)
        if ext in ("html", "htm"):
            return html_to_text(_decode(data, ""))[2]
        if ext == "json":
            try:
                return json.dumps(json.loads(data), indent=1, ensure_ascii=False)
            except ValueError:
                return _decode(data, "")
        if ext in TEXT_EXTENSIONS or not ext:
            if b"\x00" in data[:4096]:
                raise SourceError("This file looks binary; upload a document, spreadsheet, image or text file")
            return _decode(data, "")
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, csv.Error):
        raise SourceError("The file could not be read; it may be damaged or password protected") from None
    raise SourceError(f"Unsupported file type .{ext}. Use PDF, Word, Excel, PowerPoint, CSV, text, code or images.")


_schema_ready = set()


def _ensure_schema():
    target = os.environ.get("AADHI_DATABASE_URL") or os.environ.get("AADHI_DB_PATH", "data/aadhi.db")
    if target in _schema_ready:
        return
    with storage.connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS assistant_files (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id),
            user_id TEXT NOT NULL,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            media_type TEXT,
            content TEXT NOT NULL,
            chars INTEGER NOT NULL,
            expires_at INTEGER NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS assistant_files_tenant ON assistant_files(tenant_id,expires_at)")
    _schema_ready.add(target)


def save_upload(uid, tenant, name, data_base64):
    """Validate and store an uploaded file for 24 hours. Returns its public summary."""
    _ensure_schema()
    if not isinstance(name, str) or not 1 <= len(name) <= 200 or "/" in name or "\\" in name:
        raise SourceError("Invalid file name")
    try:
        data = base64.b64decode(data_base64, validate=True)
    except (ValueError, TypeError):
        raise SourceError("File data must be base64") from None
    if not data:
        raise SourceError("The file is empty")
    if len(data) > MAX_FILE_BYTES:
        raise SourceError("Files can be up to 15 MB")
    ext = _ext(name)
    if ext in IMAGE_TYPES:
        if len(data) > MAX_IMAGE_BYTES:
            raise SourceError("Images can be up to 5 MB")
        kind, media_type, content = "image", IMAGE_TYPES[ext], base64.b64encode(data).decode()
        chars = 0
    else:
        text = extract_text(name, data).strip()
        if not text:
            raise SourceError("No text was found in this file")
        kind, media_type, content, chars = "document", None, text[:400_000], min(len(text), 400_000)
    file_id = "file_" + secrets.token_hex(12)
    now = int(time.time())
    with storage.connection() as db:
        identity.require_membership(db, uid, tenant)
        db.execute("DELETE FROM assistant_files WHERE expires_at<?", (now,))
        db.execute("INSERT INTO assistant_files(id,tenant_id,user_id,name,kind,media_type,content,chars,expires_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   (file_id, tenant, uid, name, kind, media_type, content, chars, now + 86400))
    preview = "" if kind == "image" else content[:400]
    return {"id": file_id, "name": name, "kind": kind, "chars": chars, "preview": preview, "expires_at": now + 86400}


def load_files(uid, tenant, file_ids):
    _ensure_schema()
    if not file_ids:
        return [], []
    if len(file_ids) > 10:
        raise SourceError("Attach up to 10 files")
    docs, images = [], []
    now = int(time.time())
    with storage.connection() as db:
        identity.require_membership(db, uid, tenant)
        for fid in file_ids:
            row = db.execute("SELECT name,kind,media_type,content FROM assistant_files WHERE id=? AND tenant_id=? AND user_id=? AND expires_at>?",
                             (fid, tenant, uid, now)).fetchone()
            if not row:
                raise SourceError("An attached file has expired; upload it again")
            if row["kind"] == "image":
                images.append({"name": row["name"], "media_type": row["media_type"], "data": row["content"]})
            else:
                docs.append({"name": row["name"], "text": row["content"]})
    return docs, images


