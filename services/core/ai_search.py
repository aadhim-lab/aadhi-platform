"""Aadhi Search: private web search with AI answers and citations.

Backends, first configured wins:

1. ``AADHI_SEARCH_URL``      Self-hosted SearXNG (see infra/search). No per-query cost, no tracking,
                              aggregates Google, Bing, DuckDuckGo, Brave, Wikipedia and others.
2. ``AADHI_BRAVE_API_KEY``    Brave Search API.
3. DuckDuckGo HTML results   Last-resort fallback so search works on a fresh install.

Safe search is strict by default (clean browsing); ``moderate`` can be requested.
"""
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from urllib.parse import quote_plus, urlsplit, parse_qs
from urllib.request import Request, build_opener
from . import ai_sources

SAFE = {"strict": 2, "moderate": 1}


class SearchError(RuntimeError):
    pass


def _get_json(url, headers=None, timeout=10):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": ai_sources.USER_AGENT, **(headers or {})})
    with build_opener().open(request, timeout=timeout) as response:
        return json.loads(response.read(3_000_000))


def _searxng(base, query, safe, limit):
    data = _get_json(f"{base.rstrip('/')}/search?q={quote_plus(query)}&format=json&safesearch={SAFE[safe]}&language=auto")
    return [{"title": r.get("title") or r.get("url"), "url": r["url"], "snippet": r.get("content") or "", "source": r.get("engine") or "searxng"}
            for r in data.get("results", []) if r.get("url", "").startswith(("http://", "https://"))][:limit]


def _brave(key, query, safe, limit):
    data = _get_json(f"https://api.search.brave.com/res/v1/web/search?q={quote_plus(query)}&count={limit}&safesearch={safe}",
                     {"X-Subscription-Token": key})
    return [{"title": r.get("title"), "url": r["url"], "snippet": re.sub(r"<[^>]+>", "", r.get("description") or ""), "source": "brave"}
            for r in (data.get("web") or {}).get("results", [])][:limit]


_DDG_RESULT = re.compile(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?(?:class="result__snippet"[^>]*>(.*?)</a>)?', re.S)


def _duckduckgo(query, safe, limit):
    _, _, body = ai_sources._get(f"https://html.duckduckgo.com/html/?q={quote_plus(query)}&kp={'1' if safe == 'strict' else '-1'}",
                                 accept="text/html")
    html = body.decode("utf-8", "replace")
    results = []
    for href, title, snippet in _DDG_RESULT.findall(html):
        href = unescape(href)
        if href.startswith("//duckduckgo.com/l/") or "duckduckgo.com/l/?" in href:
            href = parse_qs(urlsplit(href if href.startswith("http") else "https:" + href).query).get("uddg", [""])[0]
        if not href.startswith(("http://", "https://")) or "duckduckgo.com/y.js" in href:
            continue
        clean = lambda s: unescape(re.sub(r"<[^>]+>", "", s or "")).strip()
        results.append({"title": clean(title) or href, "url": href, "snippet": clean(snippet), "source": "duckduckgo"})
        if len(results) >= limit:
            break
    return results


def backend():
    if os.environ.get("AADHI_SEARCH_URL"):
        return "searxng"
    if os.environ.get("AADHI_BRAVE_API_KEY"):
        return "brave"
    return "duckduckgo"


def search(query, *, safe="strict", limit=8):
    if not isinstance(query, str) or not query.strip() or len(query) > 400:
        raise ValueError("Invalid search query")
    if safe not in SAFE:
        raise ValueError("Invalid safe search level")
    limit = max(1, min(int(limit), 20))
    chain = []
    if os.environ.get("AADHI_SEARCH_URL"):
        chain.append(lambda: _searxng(os.environ["AADHI_SEARCH_URL"], query, safe, limit))
    if os.environ.get("AADHI_BRAVE_API_KEY"):
        chain.append(lambda: _brave(os.environ["AADHI_BRAVE_API_KEY"], query, safe, limit))
    chain.append(lambda: _duckduckgo(query, safe, limit))
    last = None
    for attempt in chain:
        try:
            results = attempt()
            if results:
                return _dedupe(results)
        except Exception as exc:  # try the next backend
            last = exc
    if last:
        raise SearchError("Search is unavailable right now") from last
    return []


def _dedupe(results):
    seen, out = set(), []
    for r in results:
        key = r["url"].split("#")[0].rstrip("/")
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def gather(query, *, safe="strict", results=6, pages=3):
    """Search, then read the top pages, for AI answers with citations."""
    hits = search(query, safe=safe, limit=results)

    def read(hit):
        try:
            return ai_sources.fetch_url(hit["url"])["text"][:8000]
        except ai_sources.SourceError:
            return ""

    with ThreadPoolExecutor(max_workers=max(1, pages)) as pool:
        bodies = list(pool.map(read, hits[:pages]))
    return [{"n": i, "title": hit["title"], "url": hit["url"], "text": (bodies[i - 1] if i <= len(bodies) else "") or hit["snippet"]}
            for i, hit in enumerate(hits, 1)]
