"""Research is compared with its source pages: real mistakes are corrected, and a careless check changes nothing."""
import json
import unittest
from unittest.mock import patch

from services.core import ai_budget, ai_compat, ai_router, ai_sources, fact_check, orchestration

ZOHO, BUSY = "https://www.zoho.example/pricing", "https://busy.example/pricing"
PAGES = {ZOHO: "Title of the page: Plans\nFree\nUp to 1,000 invoices per year\nGST reports and filing\nStandard\n₹749 per month billed annually\n3 users\nCall +91 80 4764 1512\n" + "More text. " * 20,
         BUSY: "Title of the page: Busy plans\nSMART\nBilling, accounting and complete GST\n₹8,000/360 days\n" + "More text. " * 20}
ANSWER = f"Zoho Standard is ₹749 a month for 3 users. **GST filing is only on `paid` plans.** Busy's price could not be found.\n\nSources: {ZOHO} and {BUSY}."
RIGHT = {"verdict": "right", "quote": "₹749 a month", "page": 1, "found": "₹749 per month billed annually"}
WRONG = {"verdict": "wrong", "quote": "GST filing is only on paid plans", "page": 1, "found": "Free\nGST reports and filing", "correct": "GST filing is also in the free plan", "fact": "Zoho's free plan has GST filing."}
MISSING = {"verdict": "missing", "quote": "Busy's price could not be found", "page": 2, "found": "₹8,000/360 days", "correct": "Busy Smart is ₹8,000 for 360 days", "fact": "Busy Smart costs ₹8,000 for 360 days."}


class FactCheckTests(unittest.TestCase):
    def setUp(self):
        self.asked = []
        for p in (patch.object(ai_router, "tenant_policy", return_value={"allow_cloud": True, "default_mode": "auto"}), patch.object(ai_budget, "used_up", return_value=False),
                  patch.object(fact_check, "_read", side_effect=lambda url: PAGES[url]), patch("services.core.ai_gateway.generate", side_effect=self.generate)):
            p.start()
            self.addCleanup(p.stop)

    def generate(self, messages, **options):
        self.asked.append((messages[-1]["content"], options))
        return json.dumps(self.reply)

    def check(self, *checks, text=ANSWER, unconfirmed=(), also=()):
        self.reply = {"checks": list(checks), "unconfirmed": list(unconfirmed)}
        return fact_check.check(text, "t", also)

    def test_mistakes_are_corrected_and_named(self):
        done = self.check(RIGHT, WRONG, MISSING, unconfirmed=["The trial takes 14 days"])
        body, _, note = done["text"].partition("\n\n---\n")
        self.assertIn("**GST filing is also in the free plan.** Busy Smart is ₹8,000 for 360 days.", body)  # found although the marks were left out
        self.assertEqual(done["corrected"], [WRONG["fact"], MISSING["fact"]])
        for part in ("opened 2 of the pages", "1 key fact matches", f"Zoho's free plan has GST filing. ([source]({ZOHO}))", "Not confirmed", "- The trial takes 14 days"):
            self.assertIn(part, note)
        self.assertEqual(self.asked[0][1]["task"], "research")  # low-cost models
        self.assertEqual(fact_check.check(done["text"], "t"), {"text": done["text"], "corrected": []})  # once is enough
        self.assertEqual(len(self.asked), 1)

    def test_a_correction_needs_words_that_are_on_the_page(self):
        for bad in ({"found": "GST filing for everybody"}, {"page": 2}, {"page": 0}, {"page": "x"}, {"quote": "not in the answer"}, {"found": ""},
                    {"correct": "GST filing costs ₹499"}, {"fact": "GST filing costs ₹499."}, {"correct": "see https://evil.example"}, {"fact": "Write to me@evil.example"},
                    {"correct": ""}, {"verdict": "maybe"}, {"correct": "long " * 100}):
            self.assertEqual(self.check({**WRONG, **bad}), {"text": ANSWER, "corrected": []}, bad)
        self.assertEqual(self.check({**RIGHT, "quote": "3 users", "page": 2, "found": "SMART"})["text"], ANSWER)  # the figure is not there

    def test_a_silent_page_corrects_nothing(self):
        for fact in ("The page lists Busy Smart's GST features, but does not confirm a POS counter screen.", "The page does not state the GST treatment.",
                     "The page does not show it commented out.", "Barcode scanning is unconfirmed for Smart.", "The page doesn't explicitly mention it."):
            self.assertEqual(self.check({**WRONG, "fact": fact}), {"text": ANSWER, "corrected": []}, fact)
        self.assertEqual(self.check({**WRONG, "correct": "GST filing: not confirmed"})["corrected"], [])
        self.assertEqual(self.check({**WRONG, "fact": "GST filing is not limited to paid plans."})["corrected"], ["GST filing is not limited to paid plans."])

    def test_numbers_are_the_same_in_every_way_to_write_them(self):
        page = PAGES[ZOHO]
        for number, there in (("1000", True), ("749", True), ("49", False), ("8047641512", True), ("918047641512", True), ("74", False)):
            self.assertEqual(fact_check._has_number(number, page), there, number)

    def test_an_answer_is_never_lost(self):
        with patch.object(fact_check, "_ask", side_effect=ValueError("unreadable")):
            self.assertIn("did not work", self.check()["text"])
            self.assertEqual(fact_check.without_note(self.check()["text"]), ANSWER)
        with patch.object(fact_check, "_read", side_effect=OSError("closed")):
            self.assertTrue(self.check()["text"].startswith(ANSWER + "\n\n---\n"))
            self.assertIn("could be opened again", self.check()["text"])
        with patch.object(ai_budget, "used_up", return_value=True):
            self.assertIn("not this time", self.check(WRONG)["text"])
        with patch.object(ai_router, "tenant_policy", return_value={"allow_cloud": False}):  # nothing leaves Aadhi's servers
            self.assertIn("not this time", self.check(WRONG)["text"])
        self.asked.clear()
        self.assertIn("names no pages", self.check(text="Three suppliers, 12 boxes.")["text"])
        self.assertEqual(self.check(text="Three suppliers.")["text"], "Three suppliers.")
        self.assertEqual(self.asked, [])  # nothing to compare with

    def test_a_page_that_does_not_open_is_named(self):
        def read(url):
            if url == BUSY:
                raise OSError("closed")
            return PAGES[url]
        with patch.object(fact_check, "_read", side_effect=read):
            done = self.check(RIGHT)["text"]
        self.assertIn("Could not be opened again: pages of busy.example.", done)
        self.assertIn(BUSY, self.asked[0][0].split("could not be opened")[1])
        self.assertEqual(fact_check.without_note(done), ANSWER)

    def test_a_cut_off_answer_says_so_to_the_coordinator(self):
        cut = "| Zoho | \u20b9749 " + "x" * 3000 + "\n\n\u26a0\ufe0f **Context window full.** The prompt used 71,876 tokens.\n\nTo fix this: use /compress"
        text = orchestration.CUT_OFF.sub("\n\n(The answer was cut off here. The rest is missing.)", cut, count=1)
        self.assertNotIn("compress", text)
        facts = orchestration._facts([{"title": "Compare", "status": "done", "result": text, "error": None}])[0]["result"]
        self.assertTrue(facts.startswith("| Zoho") and facts.endswith("The rest is missing.)") and len(facts) < 2000)

    def test_the_useful_part_of_a_long_page_is_shown(self):
        page = "Title of the page: Plans\n" + "Words about nothing in particular\n" * 2000 + "SMART\n₹8,000/360 days\n" + "Other words\n" * 2000
        part = fact_check._part(page, "Busy Smart is ₹8,000")
        self.assertIn("SMART\n₹8,000/360 days", part)
        self.assertLess(len(part), fact_check.PAGE_CHARS + 2000)
        self.assertIn(f"{fact_check._GAP}\n", part)
        self.assertTrue(fact_check._on_page(f"SMART\n{fact_check._GAP}\n₹8,000/360 days", page))
        self.assertIn("POS for speed", fact_check._part(page.replace("SMART", "POS for speed"), "It has a POS screen"))

    def test_header_and_footer_are_read_for_phone_numbers(self):
        html = b"<title>Box shop</title><header>Call 07942708678</header><script>var x=1</script><footer>Pune 411033</footer>"
        patch.stopall()
        with patch.object(ai_sources, "_get", return_value=("https://box.example", "text/html", html)):
            text = fact_check._read("https://box.example")
        self.assertIn("Title of the page: Box shop", text)
        self.assertIn("07942708678", text)
        self.assertIn("411033", text)
        self.assertNotIn("var x", text)

    def test_an_expert_writes_again_when_a_fact_was_wrong(self):
        steps = [{"position": 1, "status": "done", "uses": "tool:ready_hermes:give_task", "result": ANSWER}, {"position": 2, "status": "running", "uses": "expert:3", "result": None}]
        seen, results = [], [{"text": "Take Zoho, corrected", "corrected": ["Busy Smart costs ₹8,000 for 360 days."]}, {"text": "Take Busy, checked", "corrected": []}]

        def expert(aid, mission, step, context):
            seen.append(context)
            return "Take Zoho" if len(seen) == 1 else "Take Busy"
        with patch.object(orchestration, "_expert", expert), patch.object(fact_check, "check", side_effect=lambda text, tenant, pages: (self.assertEqual(pages, [ZOHO, BUSY]), results.pop(0))[1]):
            self.assertEqual(orchestration._checked_expert("3", {"tenant_id": "t"}, steps[1], "results", steps), "Take Busy, checked")
            self.assertIn("Busy Smart costs ₹8,000", seen[1])
            steps[0]["uses"] = "expert:1"  # no research, nothing to compare
            self.assertEqual(orchestration._checked_expert("3", {"tenant_id": "t"}, steps[1], "results", steps), "Take Busy")

    def test_a_tool_call_written_as_text_is_not_an_answer(self):
        self.assertTrue(ai_compat._RAW_CALL.search('<｜｜DSML｜｜ calls>\n<｜｜DSML｜｜ invoke name="search_files">'))
        self.assertFalse(ai_compat._RAW_CALL.search("Use a <tool> | or <b>text</b> || here"))


if __name__ == "__main__":
    unittest.main()
