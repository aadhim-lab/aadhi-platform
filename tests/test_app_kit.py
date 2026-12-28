import json
import unittest

from services.core import app_kit
from services.core.application_factory import RevisionError, revise_source, source

SPEC = {"title": "Stock Room", "tagline": "Inventory", "entities": [
    {"id": "items", "name": "Items", "fields": [{"key": "name", "type": "string", "required": True},
                                               {"key": "status", "type": "select", "options": ["In stock", "Low", "Out"]},
                                               {"key": "price", "type": "currency"}, {"key": "supplier", "type": "relation", "relation": "suppliers"},
                                               {"key": "due", "type": "date"}],
     "records": [{"name": f"Item {i}", "status": ["In stock", "low", "Nope"][i % 3], "price": "1,200", "supplier": "Acme", "due": "2026-12-01T00:00"} for i in range(5)]},
    {"id": "suppliers", "name": "Suppliers", "fields": [{"key": "name"}], "records": [{"name": "Acme"}]}],
    "dashboard": {"metrics": [{"label": "Stock value", "entity": "items", "op": "sum", "field": "price"}, {"label": "Bad", "entity": "nope"}],
                  "charts": [{"title": "By status", "entity": "items", "groupBy": "status", "type": "donut"}, {"title": "By due", "entity": "items", "groupBy": "due", "type": "bar"}]}}


class AppKitTests(unittest.TestCase):
    def test_normalize_cleans_model_output(self):
        spec = app_kit.normalize(SPEC)
        items = spec["entities"][0]
        self.assertEqual([f["type"] for f in items["fields"]], ["text", "select", "money", "relation", "date"])
        self.assertEqual(items["board"], "status")
        self.assertEqual(items["records"][0]["price"], 1200)
        self.assertEqual(items["records"][1]["status"], "Low")
        self.assertNotIn("status", items["records"][2])
        self.assertEqual(items["records"][0]["due"], "2026-12-01")
        self.assertEqual(len(spec["dashboard"]["metrics"]), 1)
        self.assertEqual([c["type"] for c in spec["dashboard"]["charts"]], ["donut", "line"])
        with self.assertRaises(ValueError):
            app_kit.normalize({"entities": []})

    def test_source_renders_kit_bundle_and_revision_keeps_records(self):
        files = source({"title": "Stock Room"}, lambda _: "Here you go:\n" + json.dumps(SPEC))["files"]
        self.assertTrue(app_kit.is_kit(files))
        self.assertIn('src="spec.js"', files["index.html"])
        self.assertIn("window.APP_SPEC", files["spec.js"])
        self.assertNotIn("</script", files["spec.js"])

        def revise(messages):
            sent = json.loads(messages[1]["content"])["spec"]
            self.assertEqual(len(sent["entities"][0]["records"]), 2)
            sent["title"] = "Stock Room Pro"
            sent["entities"][0]["fields"].append({"key": "bin", "label": "Bin", "type": "text"})
            for r in sent["entities"][0]["records"]:
                r["bin"] = "A1"
            return json.dumps(sent)
        revised = revise_source(files, "Add a bin location", revise)
        spec = json.loads(revised["app.json"])
        self.assertEqual(spec["title"], "Stock Room Pro")
        self.assertEqual(len(spec["entities"][0]["records"]), 5)
        self.assertTrue(all(r.get("bin") == "A1" for r in spec["entities"][0]["records"]))

    def test_accounts_are_normalized_and_passwords_never_stored(self):
        spec = app_kit.normalize({**SPEC, "accounts": {"enabled": True, "private": "yes", "start": "signup", "welcome": "Trade safely"},
                                  "entities": SPEC["entities"] + [{"id": "people", "name": "People", "fields": [
                                      {"key": "email", "type": "email"}, {"key": "password", "type": "text"}, {"key": "pwd_hash"}]}]})
        self.assertEqual(spec["accounts"], {"enabled": True, "private": True, "start": "register", "welcome": "Trade safely"})
        people = [e for e in spec["entities"] if e["id"] == "people"][0]
        self.assertEqual([f["key"] for f in people["fields"]], ["email"])
        self.assertNotIn("accounts", app_kit.normalize(SPEC))
        self.assertNotIn("accounts", app_kit.normalize({**SPEC, "accounts": {"enabled": False}}))
        self.assertIn("accounts", app_kit.SPEC_PROMPT)
        self.assertIn("unsupported", app_kit.REVISE_PROMPT)

    def test_login_request_turns_on_accounts(self):
        files = source({"title": "Coin Desk"}, lambda _: json.dumps(SPEC))["files"]

        def revise(messages):
            sent = json.loads(messages[1]["content"])["spec"]
            sent["accounts"] = {"enabled": True, "private": True}
            return json.dumps(sent)
        revised = revise_source(files, "Add user login and registration, with a logout button", revise)
        self.assertTrue(app_kit.is_kit(revised))
        self.assertTrue(json.loads(revised["app.json"])["accounts"]["enabled"])
        for needed in ("authScreen", "Create account", "Log out", "My profile", "crypto.subtle"):
            self.assertIn(needed, revised["app.js"])

    def test_request_the_kit_cannot_express_becomes_a_code_change(self):
        files = source({"title": "Coin Desk"}, lambda _: json.dumps(SPEC))["files"]
        calls = []

        def model(messages):
            if "You decide whether" in messages[0]["content"]:
                return json.dumps({"fits": True})  # the check says yes; the spec edit itself then says unsupported
            calls.append(messages)
            if len(calls) == 1:
                return json.dumps({"unsupported": "a live price ticker needs custom code"})
            if len(calls) == 2:
                self.assertNotIn("app.json", messages[1]["content"])
                return json.dumps({"change": ["app.js"], "add": []})
            self.assertIn("window.APP_SPEC", messages[1]["content"])
            return "/* ticker */\n" + files["app.js"]
        revised = revise_source(files, "Add a live price ticker at the top", model)
        self.assertNotIn("app.json", revised)
        self.assertTrue(revised["app.js"].startswith("/* ticker */"))
        self.assertEqual(revised["spec.js"], files["spec.js"])
        self.assertFalse(app_kit.is_kit(revised))

    def test_spec_edit_that_changes_nothing_is_not_reported_as_done(self):
        files = source({"title": "Coin Desk"}, lambda _: json.dumps(SPEC))["files"]
        calls = []

        def model(messages):
            if "You decide whether" in messages[0]["content"]:
                return "not sure"  # an unclear answer goes on to the spec edit
            calls.append(messages)
            if len(calls) == 1:
                return json.dumps(json.loads(messages[1]["content"])["spec"])  # same spec back
            if len(calls) == 2:
                return json.dumps({"change": ["app.js"], "add": []})
            return files["app.js"]  # and the code is left as it was
        with self.assertRaises(RevisionError) as caught:
            revise_source(files, "Make it better somehow", model)
        self.assertIn("nothing in the app changed", str(caught.exception))
        self.assertEqual(len(calls), 3)

    def test_visual_request_skips_the_spec_and_is_written_as_code(self):
        files = source({"title": "Coin Desk"}, lambda _: json.dumps(SPEC))["files"]
        asked = []

        def model(messages):
            system = messages[0]["content"]
            asked.append("fit" if "You decide whether" in system else "plan" if "decide which existing files" in system else "spec" if "JSON spec (shape" in system else "file")
            if asked[-1] == "fit":
                self.assertIn("ticker", system)
                return json.dumps({"fits": False, "reason": "a scrolling strip is a visual element"})
            if asked[-1] == "plan":
                return json.dumps({"change": ["app.js", "styles.css"], "add": []})
            return "/* ticker */\n" + (files["app.js"] if "app.js" in messages[1]["content"][-80:] else files["styles.css"])
        revised = revise_source(files, "Add a live price ticker strip scrolling across the top of every page", model)
        self.assertNotIn("spec", asked)  # never squeezed into a new table
        self.assertEqual(asked[:2], ["fit", "plan"])
        self.assertNotIn("app.json", revised)
        self.assertTrue(revised["app.js"].startswith("/* ticker */"))

    def test_plain_file_bundles_still_work(self):
        self.assertEqual(source({}, lambda _: "=== FILE: index.html ===\n<h1>x</h1>")["files"]["index.html"], "<h1>x</h1>\n")


if __name__ == "__main__":
    unittest.main()
