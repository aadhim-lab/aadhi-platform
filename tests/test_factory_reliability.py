"""App Builder reliability: streamed calls with continuation, file-by-file apps, stores, projects and resume."""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import application_factory, artifacts, factory_engine, store_kit
from services.core.ai_providers import ProviderError
from services.core.application_factory import revise_source, source, validate_files

STORE_SPEC = {
    "title": "Spice Route", "tagline": "Kerala spices", "currency": "INR", "theme": {"accent": "#c2410c"},
    "categories": ["Whole spices", "Tea"],
    "products": [
        {"name": "Malabar pepper", "category": "Whole spices", "price": 349, "mrp": 399, "gst": 5, "stock": 40, "unit": "200 g", "rating": 4.6, "badge": "Bestseller"},
        {"name": "Cardamom", "category": "Whole spices", "price": "₹1,299", "gst": 7, "stock": 3},
        {"name": "Masala chai", "category": "Tea", "price": 249, "stock": 0, "variants": ["100 g", "250 g"]},
        {"name": "", "price": 10},
        {"name": "Free sample", "price": 0},
    ],
    "shipping": {"free_above": 999, "fee": 60},
    "coupons": [{"code": "welcome-10", "percent": 10, "min": 500}, {"code": "", "percent": 5}],
}


class Candidate:
    """A fake provider stream for the engine: each call pops one scripted answer."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, provider, model, messages, **kwargs):
        self.calls.append(messages)
        text, truncated, error = self.answers.pop(0)
        for part in (text[: len(text) // 2], text[len(text) // 2:]):
            if part:
                yield part
        if error:
            raise error
        kwargs["meta"]["truncated"] = truncated


class EngineTests(unittest.TestCase):
    def run_engine(self, answers, plan=(("local", "qwen3:8b", {"base": "http://x"}, None),)):
        fake = Candidate(answers)
        with patch.object(factory_engine, "candidates", return_value=list(plan)), patch.object(factory_engine.ai_providers, "stream", fake):
            try:
                return factory_engine.complete([{"role": "user", "content": "build"}]), fake
            except factory_engine.GenerationError as exc:
                return exc, fake

    def test_continues_cut_off_output(self):
        text, fake = self.run_engine([("<html><body>", True, None), ("<h1>Hi</h1></body></html>", False, None)])
        self.assertEqual(text, "<html><body><h1>Hi</h1></body></html>")
        self.assertEqual(fake.calls[1][-2], {"role": "assistant", "content": "<html><body>"})
        self.assertIn("Continue exactly", fake.calls[1][-1]["content"])

    def test_dropped_stream_keeps_partial_and_continues(self):
        text, _ = self.run_engine([("first half ", False, TimeoutError("timed out")), ("second half", False, None)])
        self.assertEqual(text, "first half second half")

    def test_overlap_is_not_repeated(self):
        start = "function render() { return items.map(item => item.name); }\n"
        text, _ = self.run_engine([(start, True, None), (start[-30:] + "render();\n", False, None)])
        self.assertEqual(text, start + "render();\n")

    def test_falls_back_to_next_model(self):
        plan = (("claude", "claude-sonnet-5-5", {"key": "k"}, "medium"), ("local", "qwen3:8b", {"base": "http://x"}, None))
        text, _ = self.run_engine([("", False, ProviderError("HTTP 529")), ("ok", False, None)], plan)
        self.assertEqual(text, "ok")

    def test_gives_up_after_bounded_continuations(self):
        with patch.dict(os.environ, {"AADHI_FACTORY_CONTINUATIONS": "1"}):
            result, fake = self.run_engine([("a" * 40, True, None), ("b" * 40, True, None), ("c", False, None)])
        self.assertIsInstance(result, factory_engine.GenerationError)
        self.assertEqual(len(fake.calls), 2)

    def test_local_candidate_without_cloud_keys(self):
        clean = {k: v for k, v in os.environ.items() if "API_KEY" not in k and not k.startswith("AADHI_")}
        with patch.dict(os.environ, clean, clear=True):
            plan = factory_engine.candidates()
        self.assertEqual(plan[0][0], "local")
        self.assertEqual(plan[0][1], "qwen3:8b")


class PartialStepTests(unittest.TestCase):
    def test_restarted_step_continues_saved_text(self):
        class Checkpoint:
            def __init__(self):
                self.state, self.saves = {}, 0

            def save(self, progress=None):
                self.saves += 1
        checkpoint = Checkpoint()
        plan = [("local", "qwen3:8b", {"base": "http://x"}, None)]
        # First run: the stream dies part way (a deploy restarts the worker).
        dying = Candidate([("<main>half", False, KeyboardInterrupt())])
        with patch.object(factory_engine, "candidates", return_value=plan), patch.object(factory_engine.ai_providers, "stream", dying), \
                patch.object(factory_engine, "SAVE_EVERY", 0):
            with factory_engine.step(checkpoint, "web:index.html"):
                with self.assertRaises(KeyboardInterrupt):
                    factory_engine.complete([{"role": "user", "content": "build"}])
        self.assertEqual(checkpoint.state["partial"]["web:index.html"], "<main>half")
        # Resumed run: the model is asked to continue, not to start over.
        resumed = Candidate([(" done</main>", False, None)])
        with patch.object(factory_engine, "candidates", return_value=plan), patch.object(factory_engine.ai_providers, "stream", resumed):
            with factory_engine.step(checkpoint, "web:index.html"):
                text = factory_engine.complete([{"role": "user", "content": "build"}])
        self.assertEqual(text, "<main>half done</main>")
        self.assertIn("Continue exactly", resumed.calls[0][-1]["content"])
        self.assertNotIn("web:index.html", checkpoint.state["partial"])


class RevisionLimitTests(unittest.TestCase):
    def test_cloud_models_allow_large_files(self):
        clean = {k: v for k, v in os.environ.items() if k not in ("AADHI_FACTORY_REVISION_LIMIT", "AADHI_FACTORY_MODEL")}
        cloud = [("deepseek", "deepseek-flash", {"key": "k"}, None), ("local", "qwen3:8b", {"base": "http://x"}, None)]
        with patch.dict(os.environ, clean, clear=True), patch.object(factory_engine, "candidates", return_value=cloud):
            self.assertEqual(artifacts._revision_limit(), 400000)
        with patch.dict(os.environ, clean, clear=True), patch.object(factory_engine, "candidates", return_value=cloud[1:]):
            self.assertEqual(artifacts._revision_limit(), 24000)

    def test_local_fallback_keeps_the_known_model(self):
        clean = {k: v for k, v in os.environ.items() if "API_KEY" not in k and not k.startswith("AADHI_")}
        with patch.dict(os.environ, {**clean, "AADHI_ANTHROPIC_API_KEY": "k", "AADHI_LOCAL_DEEP_MODEL": "qwen3-coder:30b"}, clear=True):
            plan = [(c[0], c[1]) for c in factory_engine.candidates()]
        self.assertEqual(plan[-1], ("local", "qwen3:8b"))


class StoreKitTests(unittest.TestCase):
    def test_normalize_cleans_model_output(self):
        spec = store_kit.normalize(STORE_SPEC)
        self.assertEqual([p["name"] for p in spec["products"]], ["Malabar pepper", "Cardamom", "Masala chai"])
        cardamom = spec["products"][1]
        self.assertEqual(cardamom["price"], 1299)
        self.assertEqual(cardamom["gst"], 18)  # 7% is not a GST slab
        self.assertNotIn("mrp", cardamom)
        self.assertEqual(spec["products"][2]["stock"], 0)
        self.assertEqual(spec["coupons"], [{"code": "WELCOME10", "percent": 10, "min": 500}])
        with self.assertRaises(ValueError):
            store_kit.normalize({"products": [{"name": "x", "price": 0}]})

    def test_store_build_and_revision(self):
        files = source({"title": "Spice Route", "app_type": "ecommerce"}, lambda _: "Sure!\n```json\n" + json.dumps(STORE_SPEC) + "\n```")["files"]
        self.assertTrue(store_kit.is_store(files))
        self.assertEqual(set(files), {"index.html", "styles.css", "app.js", "spec.js", "store.json"})
        self.assertNotIn("http", files["index.html"])
        revised = revise_source(files, "Rename to Spice Trail", lambda m: json.dumps({**json.loads(m[1]["content"])["spec"], "title": "Spice Trail"}))
        self.assertEqual(json.loads(revised["store.json"])["title"], "Spice Trail")
        self.assertEqual(len(json.loads(revised["store.json"])["products"]), 3)

    def test_store_request_it_cannot_express_becomes_code(self):
        files = source({"title": "Spice Route", "app_type": "ecommerce"}, lambda _: json.dumps(STORE_SPEC))["files"]
        replies = iter([json.dumps({"unsupported": "customer accounts need code"}), json.dumps({"change": ["app.js"], "add": []}), "/* accounts */"])
        revised = revise_source(files, "Let customers create accounts", lambda m: next(replies))
        self.assertNotIn("store.json", revised)
        self.assertEqual(revised["app.js"].strip(), "/* accounts */")

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_runtime_is_valid_javascript(self):
        path = os.path.join(os.path.dirname(store_kit.__file__), "store.js")
        subprocess.run(["node", "--check", path], check=True)


class WebAppTests(unittest.TestCase):
    def test_written_file_by_file_with_outline(self):
        prompts = []

        def model(messages):
            prompts.append(messages[-1]["content"])
            if "Write index.html" in prompts[-1]:
                return '<!doctype html><html><head></head><body><section id="catalogue" class="grid"></section><button data-action="add">Add</button></body></html>'
            if "Write styles.css" in prompts[-1]:
                return "```css\n.grid{display:grid}\n```"
            return "=== FILE: app.js ===\n(function(){document.title='Site';})();"
        files = source({"title": "Site", "app_type": "website"}, model)["files"]
        self.assertEqual(len(prompts), 3)
        self.assertIn("section#catalogue.grid", prompts[1])
        self.assertIn("data-action=add", prompts[2])
        self.assertEqual(files["styles.css"], ".grid{display:grid}\n")
        self.assertIn('href="styles.css"', files["index.html"])
        self.assertIn('src="app.js"', files["index.html"])

    def test_bad_step_is_retried(self):
        answers = iter(["   ", "<main id='m'></main>", "body{}", "x();"])
        files = source({"title": "Site", "app_type": "flowchart"}, lambda _: next(answers))["files"]
        self.assertIn("<main", files["index.html"])

    def test_revision_rewrites_only_planned_files(self):
        base = {"index.html": '<html><head><link rel="stylesheet" href="styles.css"></head><body><script src="app.js"></script></body></html>',
                "styles.css": "body{}", "app.js": "go();"}
        calls = []

        def model(messages):
            calls.append(messages)
            if len(calls) == 1:
                return json.dumps({"change": ["styles.css"], "add": [{"path": "charts.js", "purpose": "charts"}]})
            return "body{color:red}" if "styles.css" in messages[-1]["content"][-60:] else "drawCharts();"
        revised = revise_source(base, "Red text and charts", model)
        self.assertEqual(revised["styles.css"], "body{color:red}\n")
        self.assertEqual(revised["app.js"], "go();")
        self.assertIn('src="charts.js"', revised["index.html"])
        self.assertEqual(len(calls), 3)


class ProjectTests(unittest.TestCase):
    def model(self, messages):
        text = messages[-1]["content"]
        if "Write these files now" not in text:
            return json.dumps({"files": [{"path": "pubspec.yaml", "purpose": "deps"}, {"path": "lib/main.dart", "purpose": "app"},
                                         {"path": "../evil.dart", "purpose": "x"}, {"path": "test/widget_test.dart", "purpose": "test"},
                                         {"path": ".github/workflows/x.yml", "purpose": "x"}]})
        asked = [line[2:].split(":")[0] for line in text.split("Write these files now")[1].splitlines() if line.startswith("- ")]
        return "\n".join(f"=== FILE: {p} ===\n// {p}\n" for p in asked)

    def test_flutter_project_with_apk_workflow(self):
        files = source({"title": "Notes", "app_type": "flutter"}, self.model)["files"]
        self.assertIn("lib/main.dart", files)
        self.assertNotIn("../evil.dart", files)
        self.assertIn("flutter build apk", files[".github/workflows/android-apk.yml"])
        self.assertEqual(json.loads(files["aadhi-project.json"])["type"], "flutter")
        self.assertIn("index.html", files)

    def test_workflow_paths_only_for_projects(self):
        with self.assertRaises(ValueError):
            validate_files({"index.html": "x", ".github/workflows/a.yml": "x"})
        with self.assertRaises(ValueError):
            validate_files({"index.html": "x", "aadhi-project.json": "{}", ".github/secret.yml": "x"})
        validate_files({"index.html": "x", "aadhi-project.json": "{}", ".github/workflows/a.yml": "x"})


class ResumeTests(unittest.TestCase):
    def test_failed_build_resumes_from_finished_files(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"AADHI_DB_PATH": directory + "/t.db"}), \
                patch.object(application_factory, "generate", side_effect=AssertionError("no real model")):
            from services.core.main import app
            with TestClient(app) as client:
                credentials = {"email": "r@example.test", "password": "long-password-resume"}
                tenant = client.post("/api/register", json={**credentials, "tenant_name": "resume"}).json()["tenant_id"]
                headers = {"Authorization": "Bearer " + client.post("/api/login", json=credentials).json()["access_token"]}
                base = f"/api/tenants/{tenant}"
                job = client.post(base + "/jobs", json={"description": "Build a site [App type: website]"}, headers=headers).json()["id"]
                plan = client.post(f"{base}/jobs/{job}/plans", json={"agent_id": "4"}, headers=headers).json()["id"]
                client.post(f"{base}/plans/{plan}/review", json={"decision": "approved"}, headers=headers)
                calls = []

                def flaky(messages):
                    calls.append(messages[-1]["content"])
                    if "product designer" in messages[0]["content"]:
                        return json.dumps({"title": "Site", "summary": "s", "features": ["f"]})
                    if "Write app.js" in calls[-1] and len([c for c in calls if "Write app.js" in c]) <= 2:
                        raise factory_engine.GenerationError("cut off")
                    if "Write index.html" in calls[-1]:
                        return "<main id='m'></main>"
                    return "body{}" if "Write styles.css" in calls[-1] else "go();"

                def wait(build_id):
                    for _ in range(200):
                        result = client.get(f"{base}/builds/{build_id}", headers=headers).json()
                        if result["status"] != "running":
                            return result
                        time.sleep(0.05)
                    self.fail("build did not finish")

                with patch.object(artifacts, "blueprint", lambda text: application_factory.blueprint(text, flaky)), \
                        patch.object(artifacts, "source", lambda design, checkpoint=None: application_factory.source(design, flaky, checkpoint)):
                    first = wait(client.post(f"{base}/plans/{plan}/builds", json={}, headers=headers).json()["id"])
                    self.assertEqual(first["status"], "failed")
                    self.assertIn("finished steps are kept", first["error"])
                    before = len(calls)
                    second = wait(client.post(f"{base}/plans/{plan}/builds", json={}, headers=headers).json()["id"])
                self.assertEqual(second["status"], "succeeded", second)
                # The retry asked only for app.js: blueprint, index.html and styles.css came from the checkpoint.
                self.assertEqual([c.split("\n\n")[-1][:14] for c in calls[before:]], ["Write app.js f"])
                files = json.loads(client.get(f"{base}/artifacts/{second['artifact_id']}", headers=headers).json()["files"])
                self.assertEqual(files["app.js"], "go();\n")


if __name__ == "__main__":
    unittest.main()
