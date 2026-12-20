import base64
import io
import json
import os
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from fastapi.testclient import TestClient
from services.core import ai_providers, ai_router, ai_sources, identity, main, plans, runtime, storage


class FakeProviders:
    """One local HTTP server that speaks Ollama /api/chat and OpenAI-format /chat/completions streams."""

    def __init__(self):
        self.requests = []
        self.fail = set()  # paths that should return 500
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, body))
                if self.path in outer.fail:
                    self.send_response(500)
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                if self.path == "/api/chat":
                    for word in ("Local ", "answer"):
                        self.wfile.write((json.dumps({"message": {"content": word}, "done": False}) + "\n").encode())
                    self.wfile.write((json.dumps({"message": {"content": ""}, "done": True}) + "\n").encode())
                else:
                    for word in ("Deep", "Seek ", "answer"):
                        self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {"content": word}}]}) + "\n\n").encode())
                    self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeProviders()
        self.addCleanup(self.fake.close)
        env = patch.dict("os.environ", {"AADHI_AI_PROVIDER": "ollama", "AADHI_AI_BASE_URL": self.fake.base, "AADHI_AI_MODEL": "fixture",
                                        "AADHI_DEEPSEEK_API_KEY": "test-key", "AADHI_DEEPSEEK_BASE_URL": self.fake.base,
                                        "AADHI_OPENAI_API_KEY": "", "AADHI_ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEY": ""})
        env.start()
        self.addCleanup(env.stop)
        http_ok = patch.object(ai_providers, "_check_endpoint", lambda base, https_only: base.rstrip("/"))
        http_ok.start()
        self.addCleanup(http_ok.stop)
        ai_router.health.state.clear()

    def test_classifier_picks_expert_task(self):
        self.assertEqual(ai_router.classify("Format these meeting notes into a clean report"), "writing")
        self.assertEqual(ai_router.classify("Fix this Python function that throws KeyError"), "code")
        self.assertEqual(ai_router.classify("Prove that the square root of 2 is irrational"), "reasoning")
        self.assertEqual(ai_router.classify("What is the latest news on the RBI repo rate?"), "research")
        self.assertEqual(ai_router.classify("Translate this to Hindi"), "translation")
        self.assertEqual(ai_router.classify("hi there"), "quick")
        self.assertEqual(ai_router.classify("what does it say", has_sources=True), "analysis")

    def test_auto_prefers_cloud_and_local_is_last(self):
        plan = ai_router.candidates("auto", "quick")
        self.assertEqual(plan[0][:2], ("deepseek", "deepseek-flash"))
        self.assertEqual(plan[-1][0], "local")

    def test_aadhi_routes_reasoning_to_deep_model(self):
        plan = ai_router.candidates("aadhi", "reasoning")
        self.assertEqual(plan[0][:2], ("deepseek", "deepseek-v4-pro"))

    def test_mode_validation(self):
        with self.assertRaises(ValueError):
            ai_router.candidates("claude", "quick")  # not configured
        with self.assertRaises(ValueError):
            ai_router.candidates("deepseek:not-allowed", "quick")
        with self.assertRaises(ValueError):
            ai_router.candidates("nonsense", "quick")

    def test_streams_and_reports_route(self):
        events = list(ai_router.stream([{"role": "user", "content": "hello"}], mode="auto"))
        self.assertEqual(events[0]["type"], "route")
        self.assertEqual(events[0]["provider"], "deepseek")
        self.assertEqual("".join(e["text"] for e in events if e["type"] == "text"), "DeepSeek answer")
        self.assertEqual(events[-1]["type"], "done")
        path, body = self.fake.requests[-1]
        self.assertEqual(path, "/chat/completions")
        self.assertTrue(body["stream"])
        self.assertEqual(body["messages"][0]["role"], "system")

    def test_falls_back_when_a_provider_fails(self):
        self.fake.fail.add("/chat/completions")
        answer, route = ai_router.complete([{"role": "user", "content": "hello"}], mode="auto")
        self.assertEqual(answer, "Local answer")
        self.assertEqual(route["provider"], "local")
        self.assertEqual(route["fallbacks"], 1)
        local = [b for p, b in self.fake.requests if p == "/api/chat"][-1]
        self.assertEqual(local["keep_alive"], -1)
        self.assertFalse(local["think"])

    def test_circuit_breaker_skips_failing_provider(self):
        self.fake.fail.add("/chat/completions")
        for _ in range(3):
            ai_router.complete([{"role": "user", "content": "hello"}], mode="auto")
        self.assertFalse(ai_router.health.available("deepseek"))
        before = len([p for p, _ in self.fake.requests if p == "/chat/completions"])
        ai_router.complete([{"role": "user", "content": "hello"}], mode="auto")
        # Healthy local is tried first now, so DeepSeek gets no traffic while it cools down.
        self.assertEqual(len([p for p, _ in self.fake.requests if p == "/chat/completions"]), before)

    def test_all_failing_raises_provider_error(self):
        self.fake.fail.update({"/chat/completions", "/api/chat"})
        with self.assertRaises(ai_providers.ProviderError):
            ai_router.complete([{"role": "user", "content": "hello"}], mode="auto")


class SourceTests(unittest.TestCase):
    def test_html_to_text_skips_scripts(self):
        title, desc, text = ai_sources.html_to_text("<html><head><title>T</title><meta name=description content='D'><script>evil()</script></head>"
                                                    "<body><nav>menu</nav><h1>Head</h1><p>Hello <b>world</b></p><ul><li>a</li></ul></body></html>")
        self.assertEqual((title, desc), ("T", "D"))
        self.assertIn("# Head", text)
        self.assertIn("Hello world", text)
        self.assertNotIn("evil", text)
        self.assertNotIn("menu", text)

    def test_private_addresses_are_blocked(self):
        for url in ("http://127.0.0.1/", "http://localhost/admin", "http://169.254.169.254/latest/meta-data", "file:///etc/passwd"):
            with self.assertRaises(ai_sources.SourceError):
                ai_sources.fetch_url(url)

    def test_urls_in_prompt(self):
        self.assertEqual(ai_sources.urls_in("see https://example.com/a, and http://x.org/b."), ["https://example.com/a", "http://x.org/b"])

    def test_office_documents(self):
        def zipped(files):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as z:
                for name, data in files.items():
                    z.writestr(name, data)
            return buffer.getvalue()
        w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        docx = zipped({"word/document.xml": f'<w:document {w}><w:body><w:p><w:r><w:t>Invoice total</w:t></w:r></w:p></w:body></w:document>'})
        self.assertIn("Invoice total", ai_sources.extract_text("a.docx", docx))
        s = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        xlsx = zipped({"xl/sharedStrings.xml": f'<sst {s}><si><t>Item</t></si></sst>',
                       "xl/worksheets/sheet1.xml": f'<worksheet {s}><sheetData><row><c t="s"><v>0</v></c><c><v>42</v></c></row></sheetData></worksheet>'})
        self.assertIn("Item,42", ai_sources.extract_text("a.xlsx", xlsx))
        self.assertEqual(ai_sources.extract_text("notes.md", b"# Title"), "# Title")
        with self.assertRaises(ai_sources.SourceError):
            ai_sources.extract_text("a.exe", b"MZ\x00\x00")


class ChatApiTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeProviders()
        self.addCleanup(self.fake.close)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict("os.environ", {"AADHI_DATABASE_URL": "", "AADHI_DB_PATH": directory.name + "/test.db", "AADHI_ASSISTANT_ENABLED": "1",
                                        "AADHI_AI_PROVIDER": "ollama", "AADHI_AI_BASE_URL": self.fake.base, "AADHI_AI_MODEL": "fixture",
                                        "AADHI_DEEPSEEK_API_KEY": "test-key", "AADHI_DEEPSEEK_BASE_URL": self.fake.base,
                                        "AADHI_OPENAI_API_KEY": "", "AADHI_ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEY": ""})
        env.start()
        self.addCleanup(env.stop)
        http_ok = patch.object(ai_providers, "_check_endpoint", lambda base, https_only: base.rstrip("/"))
        http_ok.start()
        self.addCleanup(http_ok.stop)
        ai_router.health.state.clear()
        for module in (storage, plans, runtime):
            module.initialize()
        account = identity.register("chat@example.test", "long-test-password", "Chat")
        self.tenant = account["tenant_id"]
        from services.core import ai_plans as real_plans
        real_plans.initialize()
        real_plans.set_plan(self.tenant, "pro")  # cloud modes are part of the paid plans
        self.client = TestClient(main.app)
        token = self.client.post("/api/login", json={"email": "chat@example.test", "password": "long-test-password"}).json()["access_token"]
        self.auth = {"Authorization": "Bearer " + token}

    def test_status_lists_modes(self):
        data = self.client.get(f"/api/tenants/{self.tenant}/assistant", headers=self.auth).json()
        ids = [m["id"] for m in data["modes"]]
        self.assertEqual(ids[:2], ["auto", "aadhi"])
        self.assertIn("deepseek", ids)
        self.assertEqual(data["models"][0], "auto")

    def test_chat_with_history_and_upload(self):
        upload = self.client.post(f"/api/tenants/{self.tenant}/assistant/files", headers=self.auth,
                                  json={"name": "notes.txt", "data_base64": base64.b64encode(b"Revenue rose 12% in Q3.").decode()})
        self.assertEqual(upload.status_code, 200, upload.text)
        file_id = upload.json()["id"]
        response = self.client.post(f"/api/tenants/{self.tenant}/assistant", headers=self.auth,
                                    json={"prompt": "What changed?", "model": "aadhi", "file_ids": [file_id],
                                          "messages": [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}]})
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["answer"], "DeepSeek answer")
        self.assertEqual(data["route"]["task"], "analysis")
        self.assertEqual(data["sources"][0]["title"], "notes.txt")
        sent = self.fake.requests[-1][1]["messages"]
        self.assertIn("Revenue rose 12%", json.dumps(sent))
        self.assertEqual([m["role"] for m in sent][-3:], ["user", "assistant", "user"])

    def test_stream_endpoint(self):
        with self.client.stream("POST", f"/api/tenants/{self.tenant}/assistant/stream", headers=self.auth, json={"prompt": "hello"}) as r:
            self.assertEqual(r.status_code, 200)
            events = [json.loads(line[5:]) for line in r.iter_lines() if line.startswith("data:")]
        self.assertEqual([e["type"] for e in events][:2], ["sources", "route"])
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual("".join(e.get("text", "") for e in events), "DeepSeek answer")

    def test_errors_are_specific_not_502(self):
        self.fake.fail.update({"/chat/completions", "/api/chat"})
        r = self.client.post(f"/api/tenants/{self.tenant}/assistant", headers=self.auth, json={"prompt": "hello"})
        self.assertEqual(r.status_code, 503)
        self.assertIn("unavailable", r.json()["detail"])
        r = self.client.post(f"/api/tenants/{self.tenant}/assistant", headers=self.auth, json={"prompt": "hello", "model": "claude"})
        self.assertEqual(r.status_code, 422)

    def test_other_tenant_files_are_private(self):
        other = identity.register("other@example.test", "long-test-password", "Other")
        saved = ai_sources.save_upload(other["user_id"], other["tenant_id"], "x.txt", base64.b64encode(b"secret").decode())
        r = self.client.post(f"/api/tenants/{self.tenant}/assistant", headers=self.auth, json={"prompt": "read it", "file_ids": [saved["id"]]})
        self.assertEqual(r.status_code, 422)

    def test_parallel_requests_do_not_fail_busy(self):
        from concurrent.futures import ThreadPoolExecutor
        def ask(_):
            return self.client.post(f"/api/tenants/{self.tenant}/assistant", headers=self.auth, json={"prompt": "hello"}).status_code
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(set(pool.map(ask, range(6))), {200})


if __name__ == "__main__":
    unittest.main()


class CloudAdapterTests(unittest.TestCase):
    """Claude (official SDK) and OpenAI Responses streaming against local fixtures."""

    def setUp(self):
        self.seen = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.seen.append((self.path, dict(self.headers), body))
                if self.path.endswith("/messages") or "/messages?" in self.path:
                    events = [
                        ("message_start", {"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
                                                                                 "content": [], "stop_reason": None, "stop_sequence": None,
                                                                                 "usage": {"input_tokens": 3, "output_tokens": 0}}}),
                        ("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}),
                        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Claude "}}),
                        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "answer"}}),
                        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
                        ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 2}}),
                        ("message_stop", {"type": "message_stop"}),
                    ]
                    payload = "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events).encode()
                else:
                    events = [{"type": "response.created"}, {"type": "response.output_text.delta", "delta": "OpenAI "},
                              {"type": "response.output_text.delta", "delta": "answer"}, {"type": "response.completed"}]
                    payload = "".join(f"data: {json.dumps(e)}\n\n" for e in events).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(5)))
        base = f"http://127.0.0.1:{server.server_port}"
        env = patch.dict("os.environ", {"AADHI_ANTHROPIC_API_KEY": "sk-test", "AADHI_ANTHROPIC_BASE_URL": base,
                                        "AADHI_OPENAI_API_KEY": "sk-test", "AADHI_OPENAI_BASE_URL": base + "/v1"})
        env.start()
        self.addCleanup(env.stop)
        http_ok = patch.object(ai_providers, "_check_endpoint", lambda base, https_only: base.rstrip("/"))
        http_ok.start()
        self.addCleanup(http_ok.stop)

    def test_claude_stream_uses_sdk_with_fallbacks(self):
        text = "".join(ai_providers.stream("claude", "claude-sonnet-5-5", [{"role": "system", "content": "S"}, {"role": "user", "content": "hi"}], effort="low"))
        self.assertEqual(text, "Claude answer")
        path, headers, body = self.seen[-1]
        self.assertEqual(body["system"], "S")
        self.assertEqual(body["output_config"], {"effort": "low"})
        self.assertEqual(body["fallbacks"], "default")
        self.assertIn("server-side-fallback-2026-07-01", {k.lower(): v for k, v in headers.items()}["anthropic-beta"])

    def test_openai_responses_stream(self):
        text = "".join(ai_providers.stream("openai", "gpt-6-luna", [{"role": "system", "content": "S"}, {"role": "user", "content": "hi"}]))
        self.assertEqual(text, "OpenAI answer")
        path, headers, body = self.seen[-1]
        self.assertEqual(path, "/v1/responses")
        self.assertEqual(body["instructions"], "S")
        self.assertEqual(body["input"][0]["content"][0], {"type": "input_text", "text": "hi"})


class OrganizationPolicyTests(ChatApiTests):
    """The organization's model choice and cloud switch (ai_plans) apply to every request."""

    def install_plans(self, mode="auto", allow_cloud=True, plan="pro"):
        import sys
        import types
        fake = types.ModuleType("services.core.ai_plans")
        effective = "local" if not allow_cloud else mode
        fake.settings_of = lambda tenant: {"mode": mode, "allow_cloud": allow_cloud, "effective_mode": effective}
        fake.plan_of = lambda tenant: plan
        fake.mode_of = lambda tenant=None: effective
        import services.core as package
        for patcher in (patch.dict(sys.modules, {"services.core.ai_plans": fake}), patch.object(package, "ai_plans", fake, create=True)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_cloud_switch_off_keeps_requests_local(self):
        self.install_plans(mode="aadhi", allow_cloud=False)
        status = self.client.get(f"/api/tenants/{self.tenant}/assistant", headers=self.auth).json()
        self.assertEqual(status["default_model"], "local")
        self.assertNotIn("deepseek", [m["id"] for m in status["modes"]])
        r = self.client.post(f"/api/tenants/{self.tenant}/assistant", headers=self.auth, json={"prompt": "hello"})
        self.assertEqual(r.json()["route"]["provider"], "local")
        r = self.client.post(f"/api/tenants/{self.tenant}/assistant", headers=self.auth, json={"prompt": "hello", "model": "aadhi"})
        self.assertEqual(r.json()["route"]["provider"], "local")
        r = self.client.post(f"/api/tenants/{self.tenant}/assistant", headers=self.auth, json={"prompt": "hello", "model": "deepseek"})
        self.assertEqual(r.status_code, 422)
        self.assertIn("turned off", r.json()["detail"])
        self.assertNotIn("/chat/completions", [p for p, _ in self.fake.requests])

    def test_local_mode_never_falls_back_to_cloud(self):
        self.install_plans(mode="local")
        self.fake.fail.add("/api/chat")
        r = self.client.post(f"/api/tenants/{self.tenant}/assistant", headers=self.auth, json={"prompt": "hello"})
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("/chat/completions", [p for p, _ in self.fake.requests])

    def test_free_plan_limits_provider_modes(self):
        self.install_plans(plan="free")
        r = self.client.post(f"/api/tenants/{self.tenant}/assistant", headers=self.auth, json={"prompt": "hello", "model": "deepseek"})
        self.assertEqual(r.status_code, 422)
        r = self.client.post(f"/api/tenants/{self.tenant}/assistant", headers=self.auth, json={"prompt": "hello", "model": "aadhi"})
        self.assertEqual(r.status_code, 200)

    def test_agents_use_organization_mode(self):
        from services.core import ai_gateway
        self.install_plans(mode="local")
        self.assertEqual(ai_gateway.generate([{"role": "user", "content": "plan"}]), "Local answer")
        self.assertNotIn("/chat/completions", [p for p, _ in self.fake.requests])


class LocalWarmTests(unittest.TestCase):
    def test_stream_and_warm_send_same_num_ctx(self):
        from unittest import mock
        from services.core import ai_providers
        sent = []

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def __iter__(self): return iter([b'{"message":{"content":"hi"},"done":true}'])
            def read(self): return b"{}"

        def fake_post(url, payload, headers, timeout):
            sent.append((url, payload))
            return Resp()

        env = {"AADHI_AI_PROVIDER": "ollama", "AADHI_OLLAMA_NUM_CTX": "16384", "AADHI_AI_BASE_URL": "http://127.0.0.1:11435"}
        with mock.patch.dict(os.environ, env), mock.patch.object(ai_providers, "_post", fake_post):
            cfg = ai_providers.provider_config("local")
            list(ai_providers._local_stream(cfg, "qwen3:8b", [{"role": "user", "content": "x"}],
                                            images=None, max_tokens=50, effort=None, timeout=5))
            self.assertTrue(ai_providers.warm_local())
        self.assertEqual(sent[0][1]["options"]["num_ctx"], 16384)
        self.assertTrue(sent[1][0].endswith("/api/generate"))
        self.assertEqual(sent[1][1]["options"]["num_ctx"], 16384)
        self.assertEqual(sent[1][1]["keep_alive"], -1)

    def test_keep_warm_off_unless_configured(self):
        from unittest import mock
        from services.core import ai_providers
        with mock.patch.dict(os.environ, {"AADHI_AI_PROVIDER": "ollama"}):
            os.environ.pop("AADHI_OLLAMA_WARM_SECONDS", None)
            self.assertIsNone(ai_providers.start_keep_warm())
