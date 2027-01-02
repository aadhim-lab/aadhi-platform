"""Serves the workspace's own pages, scripts and styles quickly.

Text files leave compressed (compressed once and kept in memory), and the page asks for each script and style
under an address that carries its version. A browser may then keep such a file for good, and still gets the
new one at the first visit after an update."""
import gzip
import hashlib
import re
from pathlib import Path

from fastapi.staticfiles import StaticFiles
from starlette.responses import Response

TEXT = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".html": "text/html; charset=utf-8",
        ".json": "application/json", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json"}
FOREVER = "public, max-age=31536000, immutable"
CHECK = "no-cache"  # kept, but the browser asks each time whether it changed
WEEK = "public, max-age=604800"
_kept = {}


def _load(path: Path, versioned_page=False):
    """(body, compressed body, version) of a text file, read again only when a file on disk has changed."""
    stat = path.stat()
    key = (str(path), versioned_page)
    stamp = [(stat.st_mtime_ns, stat.st_size)]
    linked = _linked(path) if versioned_page else {}
    stamp += [(f.stat().st_mtime_ns, f.stat().st_size) for f in linked.values()]
    held = _kept.get(key)
    if held and held[0] == stamp:
        return held[1]
    body = path.read_bytes()
    for name, file in linked.items():
        body = body.replace(f'"/{name}"'.encode(), f'"/{name}?v={_load(file)[2]}"'.encode())
    result = (body, gzip.compress(body, 9, mtime=0), hashlib.sha256(body).hexdigest()[:16])
    _kept[key] = (stamp, result)
    return result


def _linked(page: Path):
    names = set(re.findall(r'(?:src|href)="/([\w.-]+\.(?:js|css))"', page.read_text(encoding="utf-8")))
    return {n: page.parent / n for n in sorted(names) if (page.parent / n).is_file()}


def _respond(request, loaded, media_type, cache):
    body, packed, version = loaded
    zipped = "gzip" in request.headers.get("accept-encoding", "").lower()
    etag = f'"{version}{"-gz" if zipped else ""}"'
    headers = {"ETag": etag, "Cache-Control": cache, "Vary": "Accept-Encoding"}
    asked = {tag.strip().removeprefix("W/") for tag in request.headers.get("if-none-match", "").split(",")}
    if etag in asked:
        return Response(status_code=304, headers=headers)
    if zipped:
        headers["Content-Encoding"] = "gzip"
    return Response(packed if zipped else body, media_type=media_type, headers=headers)


def page(request, path: Path):
    """An HTML page whose own scripts and styles are asked for under versioned addresses."""
    return _respond(request, _load(path, versioned_page=True), TEXT[".html"], CHECK)


class Assets(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        file = getattr(response, "path", None)
        if response.status_code == 304:
            response.headers["Cache-Control"] = CHECK
            return response
        if response.status_code != 200 or file is None:
            return response
        from starlette.requests import Request
        request, suffix = Request(scope), Path(file).suffix.lower()
        if suffix in TEXT:
            loaded = _load(Path(file))
            # Only the exact version may be kept for good; an old or invented one must not hold a new file.
            cache = FOREVER if request.query_params.get("v") == loaded[2] else CHECK
            return _respond(request, loaded, TEXT[suffix], cache)
        response.headers["Cache-Control"] = WEEK
        return response
