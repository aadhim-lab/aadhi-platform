import json
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import ai_providers, ai_router, main, storage
from tests.test_ai_router import FakeProviders


class _Response:
    def __init__(self, lines):
        self.lines = lines

    def __enter__(self):
        return iter(self.lines)

    def __exit__(self, *args):
        return False


class UniverseRoutingTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict("os.environ", {"AADHI_AI_PROVIDER": "ollama", "AADHI_AI_BASE_URL": "http://127.0.0.1:1", "AADHI_AI_MODEL": "qwen3:8b",
                                        "AADHI_OLLAMA_API_KEY": "cloud-key", "AADHI_DEEPSEEK_API_KEY": "", "AADHI_OPENAI_API_KEY": "",
                                        "AADHI_ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEY": "",
                                        "AADHI_LOCAL_DEEP_MODEL": "qwen3-coder:30b"})
        env.start()
        self.addCleanup(env.stop)
        ai_router.health.state.clear()

    def test_universe_brand_and_ollama_cloud_mode(self):
        modes = {m["id"]: m for m in ai_router.modes()}
        self.assertEqual(modes["aadhi"]["label"], "Aadhi Universe")
        self.assertIn("ollama_cloud", modes)
        self.assertEqual(ai_router.configured_providers(), ["ollama_cloud", "local"])
        self.assertTrue(ai_router.cloud_configured())

    def test_open_models_come_before_local_and_local_uses_per_task_models(self):
        code = ai_router.candidates("aadhi", "code")
        self.assertEqual(code[0][:2], ("ollama_cloud", "nemotron-3-super:120b"))
        self.assertIn(("local", "qwen3-coder:30b"), [c[:2] for c in code])
        quick = ai_router.candidates("aadhi", "quick")
        self.assertEqual(quick[0][:2], ("ollama_cloud", "deepseek-v4.1-flash"))
        self.assertEqual(ai_router.candidates("local", "quick")[0][:2], ("local", "qwen3:8b"))
        # Turning cloud off keeps Universe on Aadhi-hosted models only.
        self.assertEqual({c[0] for c in ai_router.candidates("aadhi", "code", allow_cloud=False)}, {"local"})

    def test_ollama_cloud_sends_key_over_https_without_keep_alive(self):
        calls = []

        def fake_post(url, payload, headers, timeout):
            calls.append((url, payload, headers))
            return _Response([json.dumps({"message": {"content": "Hi"}, "done": False}).encode(),
                              json.dumps({"message": {"content": ""}, "done": True}).encode()])

        with patch.object(ai_providers, "_post", fake_post):
            text = "".join(ai_providers.stream("ollama_cloud", "gemma4:31b", [{"role": "user", "content": "hello"}]))
        self.assertEqual(text, "Hi")
        url, payload, headers = calls[0]
        self.assertEqual(url, "https://ollama.com/api/chat")
        self.assertEqual(headers["Authorization"], "Bearer cloud-key")
        self.assertNotIn("keep_alive", payload)
        self.assertNotIn("think", payload)
        with patch.dict("os.environ", {"AADHI_OLLAMA_CLOUD_BASE_URL": "http://ollama.example"}), self.assertRaises(ai_providers.ProviderError):
            list(ai_providers.stream("ollama_cloud", "gemma4:31b", [{"role": "user", "content": "hello"}]))


class CompatApiTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeProviders()
        self.addCleanup(self.fake.close)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict("os.environ", {"AADHI_DATABASE_URL": "", "AADHI_DB_PATH": directory.name + "/test.db", "AADHI_ASSISTANT_ENABLED": "1",
                                        "AADHI_AI_PROVIDER": "ollama", "AADHI_AI_BASE_URL": self.fake.base, "AADHI_AI_MODEL": "fixture",
                                        "AADHI_DEEPSEEK_API_KEY": "test-key", "AADHI_DEEPSEEK_BASE_URL": self.fake.base,
                                        "AADHI_OLLAMA_API_KEY": "", "AADHI_OPENAI_API_KEY": "", "AADHI_ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEY": ""})
        env.start()
        self.addCleanup(env.stop)
        http_ok = patch.object(ai_providers, "_check_endpoint", lambda base, https_only: base.rstrip("/"))
        http_ok.start()
        self.addCleanup(http_ok.stop)
        ai_router.health.state.clear()
        self.client = TestClient(main.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        creds = {"email": "api@example.test", "password": "long-test-password"}
        tenant = self.client.post("/api/register", json={**creds, "tenant_name": "Api"}).json()["tenant_id"]
        owner = {"Authorization": "Bearer " + self.client.post("/api/login", json=creds).json()["access_token"]}
        from services.core import ai_plans
        ai_plans.set_plan(tenant, "pro")
        token = self.client.post(f"/api/tenants/{tenant}/mcp-tokens", json={"name": "Goose", "scope": "read"}, headers=owner).json()["token"]
        self.auth = {"Authorization": "Bearer " + token}

    def test_requires_aadhi_token(self):
        r = self.client.get("/api/openai/v1/models")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["error"]["type"], "invalid_api_key")
        r = self.client.post("/api/openai/v1/chat/completions", headers={"Authorization": "Bearer aadhi_mcp_wrong"},
                             json={"model": "aadhi-universe", "messages": [{"role": "user", "content": "hi"}]})
        self.assertEqual(r.status_code, 401)

    def test_models_list_leads_with_universe(self):
        ids = [m["id"] for m in self.client.get("/api/openai/v1/models", headers=self.auth).json()["data"]]
        self.assertEqual(ids[0], "aadhi-universe")
        self.assertIn("deepseek", ids)
        self.assertNotIn("aadhi", ids)

    def test_chat_completion(self):
        r = self.client.post("/api/openai/v1/chat/completions", headers=self.auth, json={
            "model": "aadhi-universe",
            "messages": [{"role": "system", "content": "Be brief."}, {"role": "user", "content": [{"type": "text", "text": "hi"}]}]})
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["object"], "chat.completion")
        self.assertEqual(data["model"], "aadhi-universe")
        self.assertEqual(data["choices"][0]["message"], {"role": "assistant", "content": "DeepSeek answer"})
        self.assertEqual(data["aadhi_route"]["provider"], "deepseek")
        # The user's own system message reaches the model alongside Aadhi's task style.
        sent = self.fake.requests[-1][1]["messages"]
        self.assertTrue(any(m["role"] == "system" and "Be brief." in m["content"] for m in sent))

    def test_streaming_chunks_end_with_done(self):
        with self.client.stream("POST", "/api/openai/v1/chat/completions", headers=self.auth,
                                json={"model": "local", "stream": True, "messages": [{"role": "user", "content": "hi"}]}) as r:
            self.assertEqual(r.status_code, 200)
            lines = [line for line in r.iter_lines() if line.startswith("data: ")]
        self.assertEqual(lines[-1], "data: [DONE]")
        chunks = [json.loads(line[6:]) for line in lines[:-1]]
        self.assertEqual(chunks[0]["choices"][0]["delta"]["role"], "assistant")
        self.assertEqual("".join(c["choices"][0]["delta"].get("content", "") for c in chunks), "Local answer")
        self.assertEqual(chunks[-1]["choices"][0]["finish_reason"], "stop")
        self.assertEqual(chunks[-1]["aadhi_route"]["provider"], "local")

    def test_clear_errors(self):
        post = lambda body: self.client.post("/api/openai/v1/chat/completions", headers=self.auth, json=body)
        hi = [{"role": "user", "content": "hi"}]
        self.assertEqual(post({"model": "gpt-4o", "messages": hi}).status_code, 404)
        self.assertEqual(post({"model": "aadhi-universe", "messages": hi, "tools": "x"}).status_code, 400)
        self.assertEqual(post({"model": "aadhi-universe", "messages": [{"role": "system", "content": "x"}]}).status_code, 400)
        self.assertEqual(post({"model": "claude", "messages": hi}).status_code, 422)  # Claude is not configured here
        self.assertEqual(self.fake.requests, [])


class ToolCallingTests(CompatApiTests):
    """Agents send tools; the turn goes to each provider's OpenAI-compatible endpoint unchanged."""

    TOOLS = [{"type": "function", "function": {"name": "list_products", "description": "List ERP products",
                                               "parameters": {"type": "object", "properties": {}}}}]

    def _upstream(self, responses):
        calls = []

        def fake(provider, model, body, *, timeout=60, tenant=None):
            calls.append((provider, model, body))
            result = responses.pop(0)
            if isinstance(result, Exception):
                raise result
            return result
        patcher = patch.object(ai_providers, "chat_completion", fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return calls

    def test_tool_call_round_trip_with_fallback(self):
        call = {"id": "call_1", "type": "function", "function": {"name": "list_products", "arguments": "{}"}}
        calls = self._upstream([ai_providers.ProviderError("down"),
                                {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [call]}, "finish_reason": "tool_calls"}],
                                 "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}])
        r = self.client.post("/api/openai/v1/chat/completions", headers=self.auth, json={
            "model": "aadhi-universe", "tools": self.TOOLS, "tool_choice": "auto",
            "messages": [{"role": "developer", "content": "You are an ERP agent."}, {"role": "user", "content": "fetch products"}]})
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["choices"][0]["finish_reason"], "tool_calls")
        self.assertEqual(data["choices"][0]["message"]["tool_calls"], [call])
        self.assertEqual(data["aadhi_route"]["fallbacks"], 1)
        self.assertEqual(len(calls), 2)
        provider, model, body = calls[1]
        self.assertEqual(body["tools"], self.TOOLS)
        self.assertEqual(body["tool_choice"], "auto")
        self.assertEqual(body["messages"][0]["role"], "system")

    def test_aadhis_own_helpers_use_low_cost_models_and_come_to_an_end(self):
        from services.core import ai_compat, helpers, mcp_server
        ctx = {**mcp_server.authenticate(self.auth["Authorization"][7:]), "helper": True}
        done = {"choices": [{"message": {"role": "assistant", "content": "Done."}, "finish_reason": "stop"}]}
        step = [{"role": "assistant", "content": None, "tool_calls": [{"id": "c", "type": "function", "function": {"name": "list_products", "arguments": "{}"}}]},
                {"role": "tool", "tool_call_id": "c", "content": "x"}]
        ask = {"role": "user", "content": "Compare these APIs step by step and design a plan. " * 80}
        cloud = {"AADHI_DEEPSEEK_API_KEY": "d", "AADHI_ANTHROPIC_API_KEY": "c"}
        calls = self._upstream([done, done, ai_providers.ProviderError("down"), ai_providers.ProviderError("down"), done, done])
        with patch.dict("os.environ", cloud), patch.object(helpers, "authenticate", return_value=ctx), patch.object(mcp_server, "authenticate", return_value=None):
            send = lambda messages: self.client.post("/api/openai/v1/chat/completions", headers=self.auth, json={"model": "aadhi-universe", "tools": self.TOOLS, "messages": messages})  # noqa: E731
            self.assertEqual(send([ask] + step).status_code, 200)
            self.assertEqual(calls[0][:2], ("deepseek", "deepseek-flash"))
            self.assertNotIn("tool_choice", calls[0][2])
            send([ask] + step * ai_compat.HELPER_STEPS)
            self.assertEqual(calls[1][2]["tool_choice"], "none")
            self.assertEqual(calls[1][2]["messages"][-1]["content"], ai_compat.ANSWER_NOW)
            self.assertEqual(send([ask]).status_code, 503)
            calls.clear()  # several lookups in one step also count
            many = {**step[0], "tool_calls": [{**step[0]["tool_calls"][0], "id": f"c{i}"} for i in range(ai_compat.HELPER_LOOKUPS)]}
            send([ask, many] + [{**step[1], "tool_call_id": f"c{i}"} for i in range(ai_compat.HELPER_LOOKUPS)])
            self.assertEqual(calls[0][2]["tool_choice"], "none")
            send([ask, step[0], {**step[1], "content": "x" * ai_compat.HELPER_CHARS}])  # room for the answer is left
            self.assertEqual(calls[1][2]["tool_choice"], "none")
            # One task takes dozens of requests: they do not use up the number that people have for a day.
            with storage.connection() as db:
                self.assertIsNone(db.execute("SELECT requests FROM assistant_usage WHERE tenant_id=?", (ctx["tenant"],)).fetchone())
            self.assertNotIn("local", [c[0] for c in calls])
            raw = {"choices": [{"message": {"role": "assistant", "content": "<｜｜DSML｜｜ invoke name=\"search\">"}, "finish_reason": "stop"}]}
            calls = self._upstream([raw, done])  # DeepSeek's own notation for a tool call is no answer: the next model writes one
            self.assertEqual(send([ask]).json()["choices"][0]["message"]["content"], "Done.")
            self.assertEqual([c[0] for c in calls], ["deepseek", "claude"])
            with patch("services.core.ai_budget.blocked", return_value="limit"):
                self.assertEqual(send([ask]).status_code, 429)

    def test_tool_result_turn_streams(self):
        self._upstream([{"choices": [{"message": {"role": "assistant", "content": "3 products found."}, "finish_reason": "stop"}]}])
        messages = [{"role": "user", "content": "fetch products"},
                    {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "list_products", "arguments": "{}"}}]},
                    {"role": "tool", "tool_call_id": "c1", "content": "[\"A\", \"B\", \"C\"]"}]
        with self.client.stream("POST", "/api/openai/v1/chat/completions", headers=self.auth,
                                json={"model": "aadhi-universe", "stream": True, "tools": self.TOOLS, "messages": messages}) as r:
            lines = [line for line in r.iter_lines() if line.startswith("data: ")]
        self.assertEqual(lines[-1], "data: [DONE]")
        chunks = [json.loads(line[6:]) for line in lines[:-1]]
        self.assertEqual(chunks[0]["choices"][0]["delta"]["content"], "3 products found.")
        self.assertEqual(chunks[-1]["choices"][0]["finish_reason"], "stop")

    def test_provider_endpoints(self):
        captured = []

        def fake_post(url, payload, headers, timeout):
            captured.append((url, payload, headers))
            class R:
                def __enter__(self):
                    return self
                def __exit__(self, *a):
                    return False
                def read(self, n):
                    return json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
            return R()
        with patch.object(ai_providers, "_post", fake_post), patch.dict("os.environ", {"AADHI_OPENAI_API_KEY": "k", "AADHI_OPENAI_BASE_URL": "https://api.openai.com/v1"}):
            ai_providers.chat_completion("openai", "gpt", {"messages": [], "max_tokens": 5})
        self.assertEqual(captured[0][0], "https://api.openai.com/v1/chat/completions")
        self.assertEqual(captured[0][1]["max_completion_tokens"], 5)




class WarmLocalModelTests(unittest.TestCase):
    """The local model must not reload between chat, agents and App Builder (CPU reloads take a minute)."""

    def setUp(self):
        env = patch.dict("os.environ", {"AADHI_AI_PROVIDER": "ollama", "AADHI_AI_BASE_URL": "http://127.0.0.1:1", "AADHI_AI_MODEL": "qwen3:8b",
                                        "AADHI_OLLAMA_NUM_CTX": "16384", "AADHI_OLLAMA_KEEP_ALIVE": "-1", "AADHI_OLLAMA_API_KEY": ""})
        env.start()
        self.addCleanup(env.stop)
        self.calls = []

    def _post(self, reply):
        outer = self

        class R:
            def __init__(self, body):
                self.lines = [body]

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def __iter__(self):
                return iter(self.lines)

            def read(self, n):
                return self.lines[0]

        def fake(url, payload, headers, timeout):
            outer.calls.append((url, payload))
            return R(json.dumps(reply).encode())
        return patch.object(ai_providers, "_post", fake)

    def test_chat_and_warmup_share_context_and_keep_alive(self):
        with self._post({"message": {"content": "hi"}, "done": True}):
            list(ai_providers.stream("local", "qwen3:8b", [{"role": "user", "content": "hello"}]))
            self.assertEqual(ai_providers.warm_local("qwen3:8b"), [])
        for url, payload in self.calls:
            self.assertEqual(url, "http://127.0.0.1:1/api/chat")
            self.assertEqual(payload["options"]["num_ctx"], 16384)
            self.assertEqual(payload["keep_alive"], -1)
        self.assertEqual(self.calls[1][1]["messages"], [])

    def test_local_tool_calls_use_native_api_and_openai_shape(self):
        reply = {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "list_products", "arguments": {"limit": 5}}}]},
                 "done": True, "prompt_eval_count": 30, "eval_count": 7}
        history = [{"role": "user", "content": "products?"},
                   {"role": "assistant", "content": None, "tool_calls": [{"id": "c0", "type": "function", "function": {"name": "list_products", "arguments": "{\"limit\": 2}"}}]},
                   {"role": "tool", "tool_call_id": "c0", "content": "[]"}]
        with self._post(reply):
            result = ai_providers.chat_completion("local", "qwen3:8b", {"messages": history, "tools": [{"type": "function"}], "max_tokens": 100})
        url, payload = self.calls[0]
        self.assertEqual(url, "http://127.0.0.1:1/api/chat")
        self.assertEqual(payload["options"], {"num_ctx": 16384, "num_predict": 100})
        self.assertEqual(payload["messages"][1]["tool_calls"][0]["function"]["arguments"], {"limit": 2})
        message = result["choices"][0]["message"]
        self.assertEqual(result["choices"][0]["finish_reason"], "tool_calls")
        self.assertEqual(message["tool_calls"][0]["function"], {"name": "list_products", "arguments": "{\"limit\": 5}"})
        self.assertTrue(message["tool_calls"][0]["id"])
        self.assertEqual(result["usage"]["total_tokens"], 37)


if __name__ == "__main__":
    unittest.main()


class KeepAliveTests(unittest.TestCase):
    def test_comments_while_waiting_then_chunks(self):
        import time as _time
        from services.core import ai_compat

        def slow():
            _time.sleep(0.25)
            yield "data: 1\n\n"
            yield "data: [DONE]\n\n"
        out = list(ai_compat.with_keepalive(slow(), interval=0.05))
        self.assertGreaterEqual(out.count(": keep-alive\n\n"), 2)
        self.assertEqual([o for o in out if o.startswith("data:")], ["data: 1\n\n", "data: [DONE]\n\n"])

    def test_errors_reach_the_consumer(self):
        from services.core import ai_compat

        def broken():
            yield "data: 1\n\n"
            raise RuntimeError("boom")
        with self.assertRaises(RuntimeError):
            list(ai_compat.with_keepalive(broken(), interval=0.05))

    def test_local_agent_calls_get_a_long_timeout(self):
        from services.core import ai_compat
        self.assertGreaterEqual(ai_compat._timeout("local"), 900)


class LocalPoolTests(unittest.TestCase):
    """Several Aadhi-hosted Ollama servers share the load and cover for each other."""

    def setUp(self):
        self.a, self.b = FakeProviders(), FakeProviders()
        self.addCleanup(self.a.close)
        self.addCleanup(self.b.close)

    def _env(self, primary, extra):
        return patch.dict("os.environ", {"AADHI_AI_PROVIDER": "ollama", "AADHI_AI_BASE_URL": primary, "AADHI_AI_EXTRA_BASE_URLS": extra,
                                         "AADHI_AI_MODEL": "fixture", "AADHI_OLLAMA_NUM_CTX": "16384"})

    def test_fails_over_to_a_reachable_server(self):
        with self._env("http://127.0.0.1:9", self.b.base):
            text = "".join(ai_providers.stream("local", "fixture", [{"role": "user", "content": "hi"}], timeout=5))
        self.assertEqual(text, "Local answer")
        self.assertEqual(len(self.b.requests), 1)

    def test_busy_server_is_skipped_and_warmup_covers_all(self):
        with self._env(self.a.base, self.b.base):
            first = ai_providers.stream("local", "fixture", [{"role": "user", "content": "one"}], timeout=5)
            next(first)  # request 1 is still streaming on server A
            "".join(ai_providers.stream("local", "fixture", [{"role": "user", "content": "two"}], timeout=5))
            list(first)
            self.assertEqual([len(self.a.requests), len(self.b.requests)], [1, 1])
            self.assertTrue(all(s["in_flight"] == 0 for s in ai_providers.local_pool_status()))
            ai_providers.warm_local("fixture")
        self.assertEqual([len(self.a.requests), len(self.b.requests)], [2, 2])


class LocalPromptBudgetTests(unittest.TestCase):
    def test_sources_are_shortened_for_the_local_model_only(self):
        block = "Sources for this question (numbered for citations):\n\n" + "\n\n".join(
            f'<source n="{i}" title="t{i}" origin="u{i}">\n' + ("word " * 5000) + "\n</source>" for i in (1, 2, 3))
        messages = [{"role": "system", "content": "You are Aadhi."}, {"role": "system", "content": block}, {"role": "user", "content": "summarise"}]
        with patch.dict("os.environ", {"AADHI_LOCAL_SOURCE_CHARS": "6000"}):
            fitted = ai_router.fit_local(messages, "code")
        short = fitted[1]["content"]
        self.assertLess(len(short), 7000)
        self.assertEqual(short.count("</source>"), 3)  # every source keeps a share
        self.assertIn("shortened", short)
        self.assertEqual(fitted[2], messages[2])
        self.assertEqual(messages[1]["content"], block)  # the caller's copy (used for cloud models) is unchanged


    def test_local_summaries_are_brief_and_capped_but_code_is_not(self):
        messages = [{"role": "system", "content": "You are Aadhi."}, {"role": "user", "content": "summarise"}]
        fitted = ai_router.fit_local(messages, "research")
        self.assertEqual(fitted[1]["content"], ai_router.LOCAL_BRIEF)
        self.assertEqual(fitted[2], messages[1])
        self.assertEqual(ai_router.fit_local(messages, "code"), messages)
        self.assertEqual(ai_router.local_max_tokens("research", 8000), 900)
        self.assertEqual(ai_router.local_max_tokens("code", 8000), 8000)
        self.assertEqual(ai_router.local_max_tokens("quick", 300), 300)

    def test_router_sends_the_shortened_prompt_and_cap_to_the_local_model(self):
        page = "word " * 3000
        block = 'Sources for this question (numbered for citations):\n\n<source n="1" title="t" origin="u">\n' + page + "\n</source>"
        messages = [{"role": "system", "content": "You are Aadhi."}, {"role": "system", "content": block}, {"role": "user", "content": "summarise"}]
        seen = {}

        def fake_stream(provider, model, sent, **kw):
            seen.update(provider=provider, chars=sum(len(m["content"]) for m in sent), max_tokens=kw["max_tokens"])
            yield "ok"
        with patch.object(ai_router, "candidates", return_value=[("local", "m", None)]), \
                patch.object(ai_router.ai_providers, "stream", fake_stream):
            list(ai_router.stream(messages, mode="local", task="research"))
        self.assertEqual(seen["provider"], "local")
        self.assertLess(seen["chars"], 5000)
        self.assertEqual(seen["max_tokens"], 900)


class WarmPrimeTests(unittest.TestCase):
    def test_prime_reads_the_chat_prefix_on_every_server_and_reports_failures(self):
        a = FakeProviders()
        self.addCleanup(a.close)
        prime = [{"role": "system", "content": "You are Aadhi."}, {"role": "user", "content": "hi"}]
        with patch.dict("os.environ", {"AADHI_AI_PROVIDER": "ollama", "AADHI_AI_BASE_URL": a.base,
                                       "AADHI_AI_EXTRA_BASE_URLS": "http://127.0.0.1:9", "AADHI_OLLAMA_NUM_CTX": "16384"}):
            failed = ai_providers.warm_local("fixture", prime=prime, timeout=5)
        self.assertEqual(len(failed), 1)
        self.assertIn("127.0.0.1:9", failed[0])
        body = a.requests[0][1]
        self.assertEqual(body["messages"], prime)
        self.assertEqual(body["options"], {"num_ctx": 16384, "num_predict": 1})


class PoolAffinityTests(unittest.TestCase):
    def test_same_conversation_prefers_the_same_idle_server(self):
        cfg = {"base": "http://a:1", "pool": ["http://a:1", "http://b:1", "http://c:1"]}
        convo = {"messages": [{"role": "system", "content": "sys"}, {"role": "user", "content": "summarise x"}]}
        later = {"messages": convo["messages"] + [{"role": "assistant", "content": "ok"}, {"role": "user", "content": "more"}]}
        first = ai_providers._pool(cfg, convo)[0]
        self.assertEqual(ai_providers._pool(cfg, later)[0], first)
        firsts = {ai_providers._pool(cfg, {"messages": [{"role": "user", "content": f"q{i}"}]})[0] for i in range(30)}
        self.assertGreater(len(firsts), 1)  # different conversations spread over the servers
        ai_providers._busy[first] = 1
        try:
            self.assertNotEqual(ai_providers._pool(cfg, later)[0], first)  # a busy server is still skipped
        finally:
            ai_providers._busy[first] = 0


class SpendingCapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict("os.environ", {"AADHI_DB_PATH": self.tmp.name + "/t.db", "AADHI_DATABASE_URL": "",
                                        "AADHI_AI_PROVIDER": "ollama", "AADHI_AI_BASE_URL": "http://127.0.0.1:1", "AADHI_AI_MODEL": "qwen3:8b",
                                        "AADHI_DEEPSEEK_API_KEY": "d", "AADHI_ANTHROPIC_API_KEY": "c", "AADHI_OPENAI_API_KEY": "o",
                                        "AADHI_OLLAMA_API_KEY": "", "AADHI_DEEPSEEK_DAILY_USD": "0.01", "AADHI_ORG_DAILY_USD": "0.05"})
        env.start()
        self.addCleanup(env.stop)
        ai_router.health.state.clear()

    def test_prices_and_ledger_limits(self):
        from services.core import ai_budget
        self.assertEqual(ai_budget.price("claude", "claude-haiku-5-5-20261101"), (0.10, 0.50))
        self.assertEqual(ai_budget.price("openai", "mystery-model"), ai_budget.UNKNOWN_PRICE)
        self.assertIsNone(ai_budget.blocked("deepseek", "org1"))
        self.assertIsNone(ai_budget.blocked("local", "org1"))
        ai_budget.record("deepseek", "deepseek-flash", 10_000, 10_000, "org1")  # $0.015
        self.assertIn("daily limit", ai_budget.blocked("deepseek", "org2"))
        self.assertIsNone(ai_budget.blocked("claude", "org2"))
        ai_budget.record("claude", "claude-sonnet-5-5", 10_000, 5_000, "org1")  # $0.07
        self.assertIn("organization", ai_budget.blocked("claude", "org1"))
        self.assertIsNone(ai_budget.blocked("claude", "org2"))
        status = ai_budget.status()["providers"]
        self.assertAlmostEqual(status["deepseek"]["today_usd"], 0.015, places=4)
        with patch.dict("os.environ", {"AADHI_ANTHROPIC_BUDGET_USD": "0.05", "AADHI_ORG_DAILY_USD": "100"}):
            self.assertIn("credit limit", ai_budget.blocked("claude", "org3"))

    def test_repeated_input_is_counted_at_its_own_price(self):
        from services.core import ai_budget
        self.assertAlmostEqual(ai_budget.cost("deepseek", "deepseek-flash", 1_000_000, 0), 0.30)
        self.assertAlmostEqual(ai_budget.cost("deepseek", "deepseek-flash", 1_000_000, 0, 900_000), 0.0354)
        self.assertAlmostEqual(ai_budget.cost("claude", "claude-haiku-5-5", 1_000_000, 0, 900_000), 0.10)  # no known price: counted in full
        answer = {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 100_000, "completion_tokens": 0, "prompt_cache_hit_tokens": 90_000}}
        with patch.object(ai_providers, "_remote_chat_completion", return_value=answer):
            ai_providers.chat_completion("deepseek", "deepseek-flash", {"messages": []}, tenant="org1")
        self.assertAlmostEqual(ai_budget.status()["providers"]["deepseek"]["today_usd"], 0.0035, places=4)

    def test_used_up_only_when_no_paid_model_is_left(self):
        from services.core import ai_budget
        ai_budget.record("deepseek", "deepseek-flash", 10_000, 10_000, "org1")
        self.assertFalse(ai_budget.used_up("org1"))
        ai_budget.record("claude", "claude-sonnet-5-5", 10_000, 5_000, "org1")
        self.assertTrue(ai_budget.used_up("org1"))
        self.assertFalse(ai_budget.used_up("org2"))

    def test_everyday_work_goes_to_low_cost_models_and_capped_providers_are_skipped(self):
        from services.core import ai_budget
        quick = ai_router.candidates("aadhi", "quick")
        self.assertEqual(quick[0][:2], ("deepseek", "deepseek-flash"))
        self.assertEqual([c[1] for c in ai_router.candidates("aadhi", "writing")][:1], ["claude-haiku-5-5"])
        self.assertNotIn("claude-opus-5-5", [c[1] for c in ai_router.candidates("aadhi", "code")])
        self.assertNotIn("gpt-6.3-astra", [c[1] for c in ai_router.candidates("aadhi", "reasoning")])
        auto = ai_router.candidates("auto", "analysis")
        self.assertEqual(auto[0][0], "deepseek")  # Flash before Sonnet and Terra
        self.assertEqual(auto[-1][0], "local")
        ai_budget.record("deepseek", "deepseek-flash", 10_000, 10_000, "org1")
        seen = []

        def fake_stream(provider, model, sent, **kw):
            seen.append(provider)
            yield "ok"
        with patch.object(ai_router.ai_providers, "stream", fake_stream):
            ai_router.complete([{"role": "user", "content": "hi"}], mode="aadhi", task="quick", tenant="org2")
        self.assertEqual(seen, ["openai"])

    def test_provider_stream_refuses_and_records(self):
        from services.core import ai_budget
        ai_budget.record("deepseek", "deepseek-flash", 10_000, 10_000, "org1")
        with self.assertRaises(ai_providers.ProviderError):
            list(ai_providers.stream("deepseek", "deepseek-flash", [{"role": "user", "content": "hi"}], tenant="org2"))

        def adapter(cfg, model, messages, **kw):
            yield "x" * 4000
        with patch.dict(ai_providers._ADAPTERS, {"openai": adapter}):
            list(ai_providers.stream("openai", "gpt-6-luna", [{"role": "user", "content": "y" * 4000}], tenant="org2"))
        self.assertGreater(ai_budget.status()["providers"]["openai"]["today_usd"], 0)


class SpecialistLocalModelTests(unittest.TestCase):
    def test_task_models_and_their_own_servers(self):
        with patch.dict("os.environ", {"AADHI_AI_PROVIDER": "ollama", "AADHI_AI_BASE_URL": "http://a:1", "AADHI_AI_EXTRA_BASE_URLS": "http://b:1",
                                       "AADHI_AI_MODEL": "qwen3:8b", "AADHI_LOCAL_CODE_MODEL": "qwen3-coder:30b",
                                       "AADHI_LOCAL_MODEL_SERVERS": "qwen3-coder:30b=http://c:1|http://d:1",
                                       "AADHI_DEEPSEEK_API_KEY": "", "AADHI_OPENAI_API_KEY": "", "AADHI_ANTHROPIC_API_KEY": "",
                                       "ANTHROPIC_API_KEY": "", "AADHI_OLLAMA_API_KEY": ""}):
            self.assertEqual(ai_router.candidates("local", "code")[0][1], "qwen3-coder:30b")
            self.assertEqual(ai_router.candidates("local", "quick")[0][1], "qwen3:8b")
            cfg = ai_providers.provider_config("local")
            self.assertEqual(set(ai_providers._pool(cfg, {"model": "qwen3-coder:30b"})), {"http://c:1", "http://d:1"})
            self.assertEqual(set(ai_providers._pool(cfg, {"model": "qwen3:8b"})), {"http://a:1", "http://b:1"})
            self.assertEqual(len(ai_providers.local_pool_status()), 4)
