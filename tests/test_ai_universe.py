import json
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import ai_providers, ai_router, main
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
        tools = post({"model": "aadhi-universe", "messages": hi, "tools": [{"type": "function", "function": {"name": "x"}}]})
        self.assertEqual(tools.status_code, 400)
        self.assertIn("Tool calling", tools.json()["error"]["message"])
        self.assertEqual(post({"model": "aadhi-universe", "messages": [{"role": "system", "content": "x"}]}).status_code, 400)
        self.assertEqual(post({"model": "claude", "messages": hi}).status_code, 422)  # Claude is not configured here
        self.assertEqual(self.fake.requests, [])


if __name__ == "__main__":
    unittest.main()
