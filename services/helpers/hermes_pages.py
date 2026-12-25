"""Page reader for Hermes: opens a public web page and hands its text to the agent.

Hermes' free search can only search. Its page readers are other companies' services that need an account.
This one runs inside the customer's own container, so no other company sees what they read.
The broker mounts it as the Hermes plugin "aadhi-pages".
"""
import io
from html.parser import HTMLParser

MAX_BYTES = 5_000_000
MAX_TEXT = 200_000
SKIP = {"script", "style", "noscript", "template", "svg", "iframe", "head"}
BLOCKS = {"p", "div", "br", "li", "ul", "ol", "tr", "table", "section", "article", "header", "footer", "main", "nav", "aside", "form", "pre", "blockquote", "dt", "dd"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.title, self.skipping, self.in_title, self.link = [], "", 0, False, None

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.in_title = not self.title
        elif tag == "body":
            self.skipping = 0  # also when a page forgets to close its head
        elif tag in SKIP:
            self.skipping += 1
        elif tag in BLOCKS:
            self.parts.append("\n")
        elif len(tag) == 2 and tag[0] == "h" and tag[1].isdigit():
            self.parts.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag in ("td", "th"):
            self.parts.append(" | ")
        elif tag == "a" and not self.skipping:
            self.link = dict(attrs).get("href")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        elif tag in SKIP:
            self.skipping = max(0, self.skipping - 1)
        elif tag in BLOCKS or (len(tag) == 2 and tag[0] == "h" and tag[1].isdigit()):
            self.parts.append("\n")
        elif tag == "a" and self.link:
            if self.link.startswith(("http://", "https://", "/")) and not self.skipping:
                self.parts.append(f" ({self.link}) ")
            self.link = None

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skipping:
            self.parts.append(data)


def page_text(html):
    """The title and the readable text of a page, with its headings, tables and links."""
    reader = _Text()
    reader.feed(html)
    reader.close()
    lines, empty = [], False
    for line in "".join(reader.parts).splitlines():
        line = " ".join(line.split())
        if line or not empty:
            lines.append(line)
        empty = not line
    return " ".join(reader.title.split()), "\n".join(lines).strip()


def read(client, url):
    with client.stream("GET", url) as answer:
        kind = answer.headers.get("content-type", "").split(";")[0].strip().lower()
        if answer.status_code >= 400:
            raise ValueError(f"The page answered with HTTP {answer.status_code}")
        body = bytearray()
        for piece in answer.iter_bytes():
            body += piece
            if len(body) > MAX_BYTES:
                if kind == "application/pdf":
                    raise ValueError("The document is too large to read")
                break
        final, encoding = str(answer.url), answer.encoding or "utf-8"
    if kind == "application/pdf":
        from pypdf import PdfReader
        title, text = "", "\n\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(bytes(body))).pages[:100])
    elif kind in ("text/html", "application/xhtml+xml", ""):
        title, text = page_text(bytes(body).decode(encoding, "replace"))
    elif kind.startswith("text/") or kind.endswith(("json", "xml")):
        title, text = "", bytes(body).decode(encoding, "replace")
    else:
        raise ValueError(f"This is not a page with text ({kind})")
    if not text.strip():
        raise ValueError("The page has no text without a browser. Look for the same information elsewhere.")
    return final, title, text[:MAX_TEXT]


def register(ctx):
    from agent.web_search_provider import WebSearchProvider
    from utils.url_safety import create_ssrf_safe_client

    class Pages(WebSearchProvider):
        name = "aadhi-pages"
        display_name = "Aadhi page reader"

        def is_available(self):
            return True

        def supports_search(self):
            return False

        def supports_extract(self):
            return True

        def extract(self, urls, **kwargs):
            found = []
            # Every address is checked again when it is connected to, also after a redirect.
            with create_ssrf_safe_client(public_only=True, timeout=25, follow_redirects=True, max_redirects=5,
                                         headers={"User-Agent": "Mozilla/5.0 (compatible; Aadhi)", "Accept": "text/html,*/*;q=0.8"}) as client:
                for url in urls:
                    try:
                        final, title, text = read(client, url)
                        found.append({"url": final, "title": title, "content": text, "raw_content": text})
                    except Exception as error:  # noqa: BLE001 - one bad page does not lose the others
                        found.append({"url": url, "title": "", "content": "", "raw_content": "", "error": str(error)[:300] or type(error).__name__})
            return found

    ctx.register_web_search_provider(Pages())
