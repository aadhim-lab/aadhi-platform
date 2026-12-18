import unittest
from datetime import date

from services.core import agent_builder as ab
from services.core import agent_templates_more as more

AS_OF = date(2026, 12, 18)


class MoreAgentTests(unittest.TestCase):
    def test_examples_design_to_their_agent_and_run(self):
        for example in more.EXAMPLES:
            blueprint = ab.design(example["text"])
            self.assertEqual(blueprint["template"], example["template"], example["title"])
            summary, items, _ = ab.prepare(blueprint, AS_OF)
            self.assertTrue(summary and items, example["title"])
            for item in items:
                self.assertIn(item["recommendation"], ("act", "hold"))
                if item["recommendation"] == "hold":
                    self.assertTrue(item["reasons"])

    def test_statutory_calendar(self):
        due = {(n, p): d for n, p, d, _ in more.statutory_calendar(AS_OF, 30)}
        self.assertEqual(due[("GSTR-3B", "Nov 2026")], date(2026, 12, 20))
        self.assertEqual(due[("TDS deposit", "Dec 2026")], date(2027, 1, 7))
        self.assertEqual(due[("GSTR-9", "FY 2025-26")], date(2026, 12, 31))
        self.assertNotIn(("GSTR-3B", "Oct 2026"), due)
        march = {(n, p): d for n, p, d, _ in more.statutory_calendar(date(2027, 4, 1), 40)}
        self.assertEqual(march[("TDS deposit", "Mar 2027")], date(2027, 4, 30))

    def test_payroll_holds_each_risk(self):
        _, items, totals = ab.prepare(ab.design(more.EXAMPLES[4]["text"]), AS_OF)
        held = {i["title"]: " ".join(i["reasons"]) for i in items if i["recommendation"] == "hold"}
        self.assertIn("no salary revision", held["Manoj Pillai"])
        self.assertIn("shared with Manoj Pillai", held["Deepa Menon"])
        self.assertIn("left", held["Ravi Teja"])
        self.assertIn("PF", held["Fatima Sheikh"])
        self.assertNotIn("Sunita Rao", held)  # revision on file
        self.assertEqual(totals["held"], 4)

    def test_cashflow_warns_before_shortfall_and_settings_validate(self):
        summary, items, totals = ab.prepare(ab.design(more.EXAMPLES[1]["text"]), AS_OF)
        self.assertIn("drops below", summary)
        self.assertEqual(len(totals["forecast"]), 13)
        self.assertTrue(any(i["id"].startswith("DEFER") for i in items))
        self.assertEqual(ab._merge_settings("cashflow", {}, {"min_balance": 200000})["min_balance"], 200000)
        with self.assertRaises(ValueError):
            ab._merge_settings("cashflow", {}, {"unknown": 1})
        self.assertEqual(ab._inr(-231120), "-₹2,31,120")


if __name__ == "__main__":
    unittest.main()
