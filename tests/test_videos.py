"""Video Maker: storyboards are checked, stay with their organization, and state nothing the person did not say."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import storage, videos
from services.core.main import app

BOARD = {"title": "Asha's Bakery", "look": "coral", "music": "happy", "scenes": [
    {"kind": "title", "place": "village", "time": "sunset", "line": "Fresh bread *before sunrise*", "strong": "before sunrise", "things": [{"picture": "chef"}, {"picture": "Bread"}]},
    {"kind": "journey", "place": "city", "time": "day", "line": "It rides to your door", "things": [{"picture": "red scooter"}, {"picture": "home", "label": "Your home"}]},
    {"kind": "number", "place": "shapes", "line": "Homes we feed", "number": {"value": 300, "after": "homes"}, "things": [{"picture": "house"}]},
    {"kind": "end", "place": "moonbase", "line": "Asha's Bakery", "words": "Order before 9 pm", "things": ["bread", "cookie", "no such thing"]}]}
CONCEPT = "Asha's Bakery feeds 300 homes every morning. Order before 9 pm."


class CheckTests(unittest.TestCase):
    def test_names_are_understood_and_unknown_things_are_dropped(self):
        board = videos.check(BOARD, CONCEPT, 30)
        self.assertEqual([t["picture"] for t in board["scenes"][0]["things"]], ["man-cook", "bread"])
        self.assertEqual([t["picture"] for t in board["scenes"][1]["things"]], ["motor-scooter", "house"])
        self.assertEqual([t["picture"] for t in board["scenes"][3]["things"]], ["bread", "cookie"])
        self.assertEqual(board["scenes"][3]["place"], "shapes")
        self.assertEqual(board["scenes"][0]["line"], "Fresh bread before sunrise")

    def test_every_other_name_leads_to_a_real_picture(self):
        self.assertEqual({v for v in videos.ALSO.values() if v not in videos.pictures()}, set())

    def test_figures_must_come_from_the_person(self):
        self.assertEqual(videos.check(BOARD, CONCEPT)["scenes"][2]["number"]["value"], 300)
        made_up = videos.check(BOARD, "A bakery that delivers bread")
        self.assertFalse(any("number" in s or s["kind"] == "number" for s in made_up["scenes"]))
        claim = {"title": "x", "scenes": [{"kind": "story", "line": "Loved by 5000 people", "things": ["heart"]}, {"kind": "story", "line": "In 3 easy steps", "words": "Only ₹499", "things": ["star"]}]}
        kept = videos.check(claim, "A bakery")["scenes"]
        self.assertEqual([(s["line"], s["words"]) for s in kept], [("In 3 easy steps", "")])

    def test_unusable_answers_are_refused(self):
        for bad in (None, [], {}, {"scenes": []}, {"scenes": ["x", {"kind": "story"}]}, {"scenes": [{"line": "", "things": ["star"]}]}):
            with self.assertRaises(ValueError):
                videos.check(bad)
        odd = videos.check({"title": {"a": 1}, "look": ["x"], "scenes": [{"kind": {}, "place": 4, "line": "Hello there <b>friend</b>", "things": [{"picture": None}, 5, "star"], "number": "7"}]})
        self.assertEqual((odd["look"], odd["scenes"][0]["kind"], odd["scenes"][0]["place"]), ("sunny", "story", "shapes"))
        self.assertNotIn("<", odd["scenes"][0]["line"])
        self.assertIsNone(videos._number({"value": "nan"}, None))

    def test_a_checked_storyboard_stays_the_same(self):
        once = videos.check(BOARD, CONCEPT, 30)
        self.assertEqual(videos.check(once, None, 30), once)

    def test_length(self):
        long = {"title": "x", "scenes": [{"kind": "story", "line": f"Scene {i % 9} goes on", "things": ["star"]} for i in range(16)]}
        for seconds, count in videos.LENGTHS.items():
            scenes = videos.check(long, None, seconds)["scenes"]
            self.assertLessEqual(len(scenes), count)
            self.assertAlmostEqual(sum(s["seconds"] for s in scenes), seconds, delta=seconds * .3)

    def test_simple_version_uses_the_persons_words(self):
        board = videos.simple("A bakery in Pune. We bake bread at 4 am, and a scooter brings it to 300 homes. दिवाली की शुभकामनाएं", 30)
        self.assertEqual(board["scenes"][0]["line"], "A bakery in Pune")
        self.assertIn("दिवाली की शुभकामनाएं", [s["line"] for s in board["scenes"]])
        self.assertEqual(board["scenes"][-1]["kind"], "end")
        self.assertTrue(videos.simple("xyz", 15)["scenes"])
        self.assertTrue(videos.simple("a" * 3000, 15)["scenes"])


class VideoApiTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, {"AADHI_DB_PATH": folder.name + "/t.db", "AADHI_ASSISTANT_DAILY_LIMIT": "5"})
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.asked, self.answer = [], json.dumps(BOARD)
        for p in (patch("services.core.ai_gateway.generate", side_effect=self.generate), patch.object(videos._pool, "submit", side_effect=lambda f, *a: f(*a))):
            p.start()
            self.addCleanup(p.stop)
        self.h, self.base = self.account("owner")

    def account(self, name):
        creds = {"email": name + "@example.test", "password": "long-password-" + name}
        tenant = self.client.post("/api/register", json={**creds, "tenant_name": name}).json()["tenant_id"]
        return {"Authorization": "Bearer " + self.client.post("/api/login", json=creds).json()["access_token"]}, f"/api/tenants/{tenant}/videos"

    def generate(self, messages, *args, **kwargs):
        self.asked.append(messages)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def make(self, **more):
        return self.client.post(self.base, headers=self.h, json={"concept": CONCEPT, **more})

    def test_make_change_edit_and_delete(self):
        made = self.make(shape="tall", seconds=15)
        self.assertEqual(made.status_code, 202, made.text)
        video = made.json()
        self.assertEqual((video["status"], video["title"], video["shape"], len(video["board"]["scenes"])), ("ready", "Asha's Bakery", "tall", 4))
        path = f"{self.base}/{video['id']}"
        self.assertEqual(len(self.client.get(self.base, headers=self.h).json()[0]["board"]["scenes"]), 1)

        self.answer = json.dumps({**BOARD, "look": "neon"})
        changed = self.client.post(path + "/rewrite", headers=self.h, json={"change": "Make it night, from 50 rupees"}).json()
        self.assertEqual(changed["board"]["look"], "neon")
        self.assertIn("Make it night", self.asked[-1][1]["content"])

        board = changed["board"]
        board["scenes"][0]["line"] = "Hot bread at 6"
        saved = self.client.patch(path, headers=self.h, json={"board": board, "shape": "square"}).json()
        self.assertEqual((saved["board"]["scenes"][0]["line"], saved["shape"]), ("Hot bread at 6", "square"))
        self.assertEqual(self.client.patch(path, headers=self.h, json={"board": {"scenes": []}}).status_code, 422)

        self.assertEqual(self.client.delete(path, headers=self.h).status_code, 204)
        self.assertEqual(self.client.get(path, headers=self.h).status_code, 404)

    def test_a_failed_change_keeps_the_video(self):
        video = self.make().json()
        self.answer = OSError("down")
        after = self.client.post(f"{self.base}/{video['id']}/rewrite", headers=self.h, json={"change": "Shorter"}).json()
        self.assertEqual((after["status"], after["board"]), ("ready", video["board"]))
        self.assertIn("as it was", after["note"])

    def test_without_ai_the_person_still_gets_a_video(self):
        self.answer = "Sorry, I cannot"
        video = self.make().json()
        self.assertEqual(video["status"], "ready")
        self.assertIn("simple version", video["note"])

    def test_other_organizations_and_limits(self):
        video = self.make().json()
        other, base = self.account("other")
        self.assertEqual(self.client.get(f"{base}/{video['id']}", headers=other).status_code, 404)
        self.assertEqual(self.client.get(f"{self.base}/{video['id']}", headers=other).status_code, 403)
        self.assertEqual(self.client.get(self.base).status_code, 401)
        self.assertEqual(self.make(seconds=45).status_code, 422)
        self.assertEqual(self.make(concept="  a  ").status_code, 422)
        with storage.connection() as db:
            db.execute("UPDATE videos SET status='writing'")
        self.assertEqual(self.client.post(f"{self.base}/{video['id']}/rewrite", headers=self.h, json={}).status_code, 409)
        with storage.connection() as db:
            db.execute("UPDATE videos SET updated_at=1")
        self.assertEqual(self.client.get(f"{self.base}/{video['id']}", headers=self.h).json()["status"], "ready")
        for _ in range(4):
            self.make()
        self.assertEqual(self.make().status_code, 429)


if __name__ == "__main__":
    unittest.main()
