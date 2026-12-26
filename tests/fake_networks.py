"""A stand-in for Meta's Graph API and Google's YouTube API, for tests: keeps what it was asked, and can misbehave."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


class Networks:
    def __init__(self):
        self.calls, self.fail, self.containers, self.videos, self.upload, self.state = [], {}, {}, [], b"", "FINISHED"
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self, status, data=None, **headers):
                raw = json.dumps(data).encode() if data is not None else b""
                self.send_response(status)
                for k, v in {"Content-Type": "application/json", "Content-Length": str(len(raw)), **headers}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)

            def handle_all(self):
                place = urlsplit(self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                form = self.headers.get("Content-Type", "").startswith("application/x-www-form")
                values = {k: v[0] for k, v in parse_qs(place.query + ("&" + body.decode() if form else "")).items()}
                path = place.path.removeprefix("/v26.0")
                outer.calls.append((self.command, path, values, dict(self.headers)))
                for part, answers in outer.fail.items():
                    if path.endswith(part) and self.command != "GET" and answers:
                        status, data, happens = answers.pop(0)
                        if happens:
                            outer.route(self, path, values, body, quiet=True)
                        if status is None:  # the line goes dead
                            self.close_connection = True
                            return self.connection.close()
                        return self.answer(status, data)
                return outer.route(self, path, values, body)
            do_GET = do_POST = do_PUT = handle_all

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def sent(self, end):
        return [c for c in self.calls if c[0] in ("POST", "PUT") and c[1].endswith(end)]

    def route(self, h, path, values, body, quiet=False):
        def answer(status, data=None, **headers):
            if not quiet:
                h.answer(status, data, **headers)
        if path == "/oauth/access_token":
            return answer(200, {"access_token": "long" if "fb_exchange_token" in values else "short"})
        if path == "/me/accounts":
            return answer(200, {"data": [{"id": "11", "name": "Asha's Bakery", "access_token": "page-key", "instagram_business_account": {"id": "22", "username": "ashas"}},
                                         {"id": "12", "name": "Other page", "access_token": "other-key"}]})
        if path in ("/11/photos", "/11/feed", "/11/videos"):
            return answer(200, {"id": "p1", "post_id": "11_1"})
        if path == "/22/media":
            self.containers["c1"] = self.state
            return answer(200, {"id": "c1"})
        if path == "/22/media_publish":
            self.containers["c1"] = "PUBLISHED"
            return answer(200, {"id": "ig1"})
        if path == "/c1":
            return answer(200, {"status_code": self.containers["c1"]})
        if path == "/ig1":
            return answer(200, {"permalink": "https://www.instagram.com/p/abc/"})
        if path == "/11_1":
            return answer(200, {"permalink_url": "/11/posts/1"})
        # Google
        if path == "/token":
            return answer(200, {"access_token": "hour-key", "refresh_token": "lasting-key", "scope": "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"})
        if path == "/revoke":
            return answer(200, {})
        if path == "/youtube/v3/channels":
            return answer(200, {"items": [{"id": "UC1", "snippet": {"title": "Asha Bakes"}}]})
        if path == "/upload/youtube/v3/videos":
            self.videos.append(json.loads(body))
            return answer(200, {}, Location=self.url + "/session/1")
        if path == "/session/1":
            span = h.headers.get("Content-Range") or ""
            if span.startswith("bytes */"):
                if len(self.upload) == int(span[8:]):
                    return answer(201, {"id": "yt1"})
                return answer(308, None, **({"Range": f"bytes=0-{len(self.upload) - 1}"} if self.upload else {}))
            self.upload += body
            return answer(201, {"id": "yt1"})
        return answer(404, {"error": {"message": "Unknown path", "code": 100}})
