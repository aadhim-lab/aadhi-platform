import json
import unittest

from services.core import app_kit
from services.core.application_factory import revise_source, source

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

    def test_plain_file_bundles_still_work(self):
        self.assertEqual(source({}, lambda _: "=== FILE: index.html ===\n<h1>x</h1>")["files"]["index.html"], "<h1>x</h1>\n")


if __name__ == "__main__":
    unittest.main()
