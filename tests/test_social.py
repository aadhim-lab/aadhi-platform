"""Social Media Agent: writes from what was said, publishes only after a yes, never twice, and keeps people's data out."""
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import agent_actions, social, storage
from services.core.main import app
from tests.fake_networks import Networks

JPEG, MP4 = b"\xff\xd8\xff" + b"x" * 200, b"\x00\x00\x00\x20ftypisom" + b"v" * 500
SCENE = {"line": "Sweets for Diwali", "words": "20% off", "look": "royal", "place": "shop", "time": "night", "things": ["diya-lamp", "wrapped-gift"]}
POSTS = {"title": "Diwali offer", "posts": [{"when": "now", "facebook": "Diwali is here! 20% off all sweets until Sunday.", "instagram": "Sweet Diwali ✨\n\n20% off all sweets.\n#diwali #sweets",
                                             "youtube": {"title": "Diwali sweets", "description": "See our sweets, 20% off."}, "picture": SCENE}]}
FILM = {"title": "Diwali", "look": "royal", "music": "festive", "scenes": [{"kind": k, "line": f"Sweets for you {k}", "things": ["star", "shop", "wrapped-gift"]} for k in ("title", "story", "many", "end")]}
BRIEF = "Post our Diwali offer, 20% off all sweets until Sunday"


class SocialTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.net = Networks()
        self.addCleanup(self.net.close)
        for p in (patch.dict(os.environ, {"AADHI_DB_PATH": folder.name + "/t.db", "AADHI_META_APP_ID": "app", "AADHI_META_APP_SECRET": "app-secret", "AADHI_META_GRAPH_URL": self.net.url,
                                          "AADHI_GOOGLE_CLIENT_ID": "gid", "AADHI_GOOGLE_CLIENT_SECRET": "gsecret", "AADHI_GOOGLE_API_URL": self.net.url, "AADHI_CONNECTOR_ALLOW_PRIVATE": "1",
                                          "AADHI_PUBLIC_URL": "https://aadhi.test", "AADHI_ASSISTANT_DAILY_LIMIT": "50"}),
                  patch("services.core.ai_gateway.generate", side_effect=self.generate), patch.object(social._pool, "submit", side_effect=lambda f, *a: f(*a))):
            p.start()
            self.addCleanup(p.stop)
        self.asked, self.answer, self.film = [], POSTS, FILM
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.h, self.base, self.tenant = self.account("owner")

    def account(self, name):
        creds = {"email": name + "@example.test", "password": "long-password-" + name}
        tenant = self.client.post("/api/register", json={**creds, "tenant_name": name}).json()["tenant_id"]
        return {"Authorization": "Bearer " + self.client.post("/api/login", json=creds).json()["access_token"]}, f"/api/tenants/{tenant}/social", tenant

    def generate(self, messages, *args, **kwargs):
        self.asked.append(messages)
        answer = self.film if "director" in messages[0]["content"] else self.answer
        if isinstance(answer, Exception):
            raise answer
        return json.dumps(answer)

    def call(self, method, path, status=None, headers=None, **more):
        r = self.client.request(method, self.base + path, headers=headers or self.h, **more)
        self.assertEqual(r.status_code, status or {"POST": r.status_code if r.is_success else 200}.get(method, 200), r.text)
        return r.json() if r.content else None

    def connect(self, provider="meta"):
        url = self.call("POST", "/login", json={"provider": provider})["url"]
        state = url.split("state=")[1].split("&")[0]
        found = self.call("POST", "/login/finish", json={"state": state, "code": "one-time-code"})
        return self.call("POST", "/login/choose", json={"state": state, "pages": [found["pages"][0]["id"]]}), state

    def write(self, *networks, brief=BRIEF, **more):
        return self.call("POST", "/requests", json={"brief": brief, "networks": networks or ["facebook", "instagram"], **more})

    def approve(self, post, status=200, data=JPEG):
        if data and not post["media_id"]:
            media = self.call("POST", "/media", content=data)["id"]
            post = next(p for p in self.call("PATCH", "/posts/" + post["id"], json={"media": post["media"], "media_id": media})["posts"] if p["id"] == post["id"])
        return self.call("POST", f"/posts/{post['id']}/decision", status, json={"action": "approve", "version": post["version"]})

    def post(self, request, network):
        return next(p for p in self.call("GET", "/requests/" + request["id"])["posts"] if p["network"] == network)

    def go(self, turns=1):
        for _ in range(turns):
            with storage.connection() as db:
                db.execute("UPDATE social_posts SET next_at=0 WHERE status='publishing'")
            social.tick()

    # ---- accounts

    def test_connect_choose_and_disconnect(self):
        data, state = self.connect()
        self.assertEqual([(a["network"], a["name"]) for a in data["accounts"]], [("facebook", "Asha's Bakery"), ("instagram", "ashas")])
        with storage.connection() as db:
            self.assertFalse(any("page-key" in r["token"] for r in db.execute("SELECT token FROM social_accounts").fetchall()))
        self.assertNotIn("key", json.dumps(self.call("GET", "")))
        self.call("POST", "/login/finish", 422, json={"state": state, "code": "one-time-code"})  # used up
        self.assertTrue(all("appsecret_proof" in c[2] for c in self.net.calls if c[1] == "/me/accounts"))
        self.assertEqual(self.call("DELETE", "/accounts/" + data["accounts"][0]["id"])["accounts"][0]["network"], "instagram")
        channel = self.connect("google")[0]["accounts"][-1]
        self.assertEqual((channel["network"], channel["name"]), ("youtube", "Asha Bakes"))
        self.call("DELETE", "/accounts/" + channel["id"])
        self.assertEqual(self.net.sent("/revoke")[0][2]["token"], "lasting-key")

    def test_a_sign_in_belongs_to_the_person_who_started_it(self):
        state = self.call("POST", "/login", json={})["url"].split("state=")[1].split("&")[0]
        other, base, _ = self.account("other")
        r = self.client.post(base + "/login/finish", headers=other, json={"state": state, "code": "one-time-code"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.net.calls, [])

    # ---- writing

    def test_writes_for_each_network_and_marks_what_nobody_said(self):
        self.answer = {**POSTS, "posts": [{**POSTS["posts"][0], "facebook": "20% off, was 900 rupees. Order at www.sweets.example.com or +91 98765 43210"}]}
        made = self.write()
        by = {p["network"]: p for p in made["posts"]}
        self.assertEqual((made["status"], made["title"], list(by)), ("ready", "Diwali offer", ["facebook", "instagram"]))
        self.assertEqual(set(by["facebook"]["check"]), {"900", "www.sweets.example.com", "+91 98765 43210"})
        self.assertEqual(by["instagram"]["check"], [])
        self.assertIn("\n\n", by["instagram"]["text"])
        self.assertEqual(by["facebook"]["picture"]["scenes"][0]["line"], "Sweets for Diwali")
        edited = self.call("PATCH", "/posts/" + by["instagram"]["id"], json={"text": "Now 35% off"})  # typed by the person
        self.assertEqual(next(p for p in edited["posts"] if p["network"] == "instagram")["check"], [])

    def test_times_changes_and_no_ai(self):
        soon = time.strftime("%Y-%m-%dT%H:%M", time.gmtime(time.time() + 86400 + 330 * 60))
        self.answer = {"title": "Week", "posts": [{**POSTS["posts"][0], "when": soon}, {**POSTS["posts"][0], "when": "2001-01-01T10:00"}]}
        made = self.write("facebook")
        self.assertAlmostEqual(made["posts"][0]["publish_at"] / 1000, time.time() + 86400, delta=120)
        self.assertIsNone(made["posts"][1]["publish_at"])
        self.answer = OSError("down")
        same = self.call("POST", f"/requests/{made['id']}/rewrite", json={"change": "Shorter"})
        self.assertEqual([p["text"] for p in same["posts"]], [p["text"] for p in made["posts"]])
        self.assertIn("as they were", same["note"])
        plain = self.write("instagram")
        self.assertEqual((plain["posts"][0]["text"], "own words" in plain["note"]), (BRIEF, True))

    def test_business_lists_are_used_without_people(self):
        lists = [{"connector_id": "c", "connector": "Shop", "tool": t, "title": n, "access": "read"} for t, n in (("list_products", "Products"), ("list_customers", "Customers"), ("list_invoices", "Invoices"))]
        rows = [{"product": "Kaju katli", "price": 450, "cost_price": 210, "supplier": "Ravi Foods", "note": "ask ravi@foods.example or 98765 43210", "from": "2026-10-20"}]
        with patch.object(agent_actions, "targets", return_value=lists), patch.object(agent_actions, "read_rows", return_value=rows):
            self.assertEqual([s["name"] for s in self.call("GET", "/sources")], ["Products"])
            self.answer = {**POSTS, "posts": [{**POSTS["posts"][0], "facebook": "Kaju katli for 450 rupees"}]}
            made = self.write("facebook", use=[{"connector_id": "c", "tool": "list_products"}])
            self.call("POST", "/requests", 422, json={"brief": BRIEF, "networks": ["facebook"], "use": [{"connector_id": "c", "tool": "list_customers"}]})
        seen = self.asked[0][1]["content"]
        self.assertIn("Kaju katli", seen)
        self.assertIn("2026-10-20", seen)
        for private in ("210", "Ravi Foods", "ravi@", "43210"):
            self.assertNotIn(private, seen)
        self.assertEqual((made["posts"][0]["check"], made["sources"]), ([], ["Shop: Products"]))

    # ---- publishing

    def test_nothing_goes_out_without_a_yes(self):
        self.connect()
        made = self.write()
        self.go(3)
        self.assertEqual(self.net.sent("/photos") + self.net.sent("/media"), [])
        for p in made["posts"]:
            self.approve(p)
        self.go(2)
        facebook, instagram = self.post(made, "facebook"), self.post(made, "instagram")
        self.assertEqual((facebook["status"], facebook["link"]), ("published", "https://www.facebook.com/11/posts/1"))
        self.assertEqual((instagram["status"], instagram["link"]), ("published", "https://www.instagram.com/p/abc/"))
        sent = self.net.sent("/photos")[0]
        self.assertEqual((sent[2]["caption"], sent[3]["Authorization"]), (facebook["text"], "Bearer page-key"))
        self.assertTrue(sent[2]["url"].startswith("https://aadhi.test/social-media/"))
        self.go(3)
        self.assertEqual((len(self.net.sent("/photos")), len(self.net.sent("/media_publish"))), (1, 1))

    def test_an_approval_counts_for_what_was_seen(self):
        self.connect()
        post = self.write("facebook")["posts"][0]
        now = self.call("PATCH", "/posts/" + post["id"], json={"media": "none"})["posts"][0]
        self.call("PATCH", "/posts/" + post["id"], json={"text": "Something else"})
        self.approve(now, 409, data=None)
        self.go()
        self.assertEqual(self.net.sent("/feed"), [])

    def test_only_owners_and_admins_approve(self):
        self.connect()
        post = self.write("facebook")["posts"][0]
        with storage.connection() as db:
            db.execute("UPDATE memberships SET role='member'")
        self.approve(post, 403)
        self.call("POST", "/login", 403, json={})
        self.write("facebook")  # writing is fine

    def test_a_planned_post_waits_and_can_be_taken_back(self):
        self.connect()
        made = self.write("facebook")
        at = int(time.time() * 1000) + 3600_000
        post = self.call("PATCH", "/posts/" + made["posts"][0]["id"], json={"publish_at": at})["posts"][0]
        self.assertEqual(self.approve(post)["posts"][0]["status"], "approved")
        self.go()
        self.assertEqual(self.net.sent("/photos"), [])
        self.call("DELETE", "/requests/" + made["id"], 409)
        back = self.call("POST", f"/posts/{post['id']}/decision", json={"action": "take_back"})["posts"][0]
        self.assertEqual((back["status"], back["publish_at"]), ("draft", at))
        self.approve(back)
        with storage.connection() as db:
            db.execute("UPDATE social_posts SET publish_at=?", (at - 5 * 3600_000,))
        self.go()
        self.assertEqual((self.post(made, "facebook")["status"], self.net.sent("/photos")), ("failed", []))  # hours late: ask again

    def test_a_lost_answer_never_posts_twice(self):
        self.connect()
        made = self.write()
        self.net.fail = {"/photos": [(None, None, True)], "/media_publish": [(None, None, True)]}
        for p in made["posts"]:
            self.approve(p)
        self.go(4)
        self.assertEqual((self.post(made, "facebook")["status"], self.post(made, "instagram")["status"]), ("check", "published"))
        self.assertEqual((len(self.net.sent("/photos")), len(self.net.sent("/media_publish"))), (1, 1))
        done = self.call("POST", f"/posts/{self.post(made, 'facebook')['id']}/decision", json={"action": "was_posted"})
        self.assertEqual({p["status"] for p in done["posts"]}, {"published"})

    def test_a_restart_in_the_middle_asks_instead_of_posting_again(self):
        self.connect()
        made = self.write("facebook")
        self.approve(made["posts"][0])
        with storage.connection() as db:
            db.execute("UPDATE social_posts SET status='publishing',stage='sending',lease=1")
        self.go()
        self.assertEqual((self.post(made, "facebook")["status"], self.net.sent("/photos")), ("check", []))

    def test_refusals_limits_and_ended_permission(self):
        self.connect()
        made = self.write("facebook")
        self.net.fail = {"/photos": [(400, {"error": {"code": 32, "message": "Page request limit reached"}}, False), (400, {"error": {"code": 190, "message": "Session has expired"}}, False)]}
        self.approve(made["posts"][0])
        self.go()
        self.assertEqual(self.post(made, "facebook")["status"], "publishing")  # waits its turn
        self.go()
        post = self.post(made, "facebook")
        self.assertEqual((post["status"], self.call("GET", "")["accounts"][0]["status"]), ("failed", "reconnect"))
        self.assertIn("again", self.approve(post, 422, data=None)["detail"])
        self.connect()
        self.approve(post, data=None)
        self.go()
        self.assertEqual(self.post(made, "facebook")["status"], "published")

    def test_a_stopped_organization_posts_nothing(self):
        self.connect()
        made = self.write("facebook")
        self.approve(made["posts"][0])
        with storage.connection() as db:
            db.execute("INSERT INTO tenant_stop VALUES(?)", (self.tenant,))
        self.go()
        self.assertEqual((self.post(made, "facebook")["status"], self.net.sent("/photos")), ("approved", []))

    # ---- YouTube

    def film_ready(self):
        self.connect("google")
        made = self.write("youtube")
        post = made["posts"][0]
        self.assertEqual((post["title"], len(post["picture"]["scenes"]), post["options"]["kids"]), ("Diwali sweets", 4, None))
        self.assertIn("children", self.approve(post, 422, data=MP4)["detail"])
        post = self.call("PATCH", "/posts/" + post["id"], json={"kids": False, "privacy": "unlisted"})["posts"][0]
        self.approve(post)
        return made

    def test_uploads_a_video(self):
        made = self.film_ready()
        self.go()
        post = self.post(made, "youtube")
        self.assertEqual((post["status"], post["link"]), ("published", "https://www.youtube.com/watch?v=yt1"), post)
        self.assertEqual(self.net.videos, [{"snippet": {"title": "Diwali sweets", "description": "See our sweets, 20% off."}, "status": {"privacyStatus": "unlisted", "selfDeclaredMadeForKids": False}}])
        self.assertEqual(self.net.upload, MP4)

    def test_a_broken_upload_goes_on_where_it_stopped(self):
        made = self.film_ready()
        self.net.fail = {"/session/1": [(None, None, False)]}
        self.net.upload = MP4[:100]
        self.go(2)
        self.assertEqual((self.post(made, "youtube")["status"], self.net.upload, len(self.net.videos)), ("published", MP4, 1))

    def test_a_finished_upload_with_a_lost_answer_is_not_repeated(self):
        made = self.film_ready()
        self.net.fail = {"/session/1": [(None, None, True)]}
        self.go(2)
        self.assertEqual((self.post(made, "youtube")["status"], self.net.upload, len(self.net.videos)), ("published", MP4, 1))

    # ---- files, organizations, the rest of Aadhi

    def test_files_are_public_only_while_their_post_goes_out(self):
        self.connect()
        self.call("POST", "/media", 422, content=b"<html>")
        made = self.write("instagram")
        self.approve(made["posts"][0])
        with storage.connection() as db:
            token = db.execute("SELECT token FROM social_media").fetchone()["token"]
        self.assertEqual(self.client.get(f"/social-media/{token}.jpg").status_code, 404)
        self.net.state = "IN_PROGRESS"
        self.go()
        shown = self.client.get(f"/social-media/{token}.jpg")
        self.assertEqual((shown.content, shown.headers["content-type"], self.client.head(f"/social-media/{token}.jpg").status_code), (JPEG, "image/jpeg", 200))
        self.net.containers["c1"] = "FINISHED"
        self.go()
        self.assertEqual(self.post(made, "instagram")["status"], "published")
        with storage.connection() as db:
            db.execute("UPDATE social_posts SET updated_at=1")
        self.assertEqual(self.client.get(f"/social-media/{token}.jpg").status_code, 404)

    def test_wrong_files_for_a_network(self):
        posts = {p["network"]: p for p in self.write("instagram", "youtube")["posts"]}
        media = {k: self.call("POST", "/media", content=v)["id"] for k, v in (("jpeg", JPEG), ("opus", MP4 + b"Opus"), ("webm", b"\x1a\x45\xdf\xa3xx"))}
        for network, kind in (("youtube", "jpeg"), ("instagram", "opus"), ("instagram", "webm")):
            self.call("PATCH", "/posts/" + posts[network]["id"], 422, json={"media": "own", "media_id": media[kind]})
        self.call("PATCH", "/posts/" + posts["youtube"]["id"], json={"media": "own", "media_id": media["webm"]})
        self.call("PATCH", "/posts/" + posts["instagram"]["id"], 422, json={"media": "none"})

    def test_other_organizations_see_nothing(self):
        made = self.write("facebook")
        other, base, _ = self.account("other")
        for path in (f"/requests/{made['id']}",):
            self.assertEqual(self.client.get(base + path, headers=other).status_code, 404)
            self.assertEqual(self.client.get(self.base + path, headers=other).status_code, 403)
        self.assertEqual(self.client.patch(f"{base}/posts/{made['posts'][0]['id']}", headers=other, json={"text": "x"}).status_code, 404)

    def test_shows_in_approvals_and_activity(self):
        made = self.write()
        place = f"/api/tenants/{self.tenant}"
        items = self.client.get(place + "/approvals", headers=self.h).json()["items"]
        self.assertEqual([(i["kind"], i["summary"]) for i in items], [("social", "2 posts to check")])
        self.assertIn("social", [i["kind"] for i in self.client.get(place + "/activity", headers=self.h).json()["items"]])
        self.assertEqual(self.client.post(f"{place}/approvals/social/{made['id']}", headers=self.h, json={"approve": True}).status_code, 422)
        self.client.post(f"{place}/approvals/social/{made['id']}", headers=self.h, json={"approve": False})
        self.assertEqual(self.client.get(place + "/approvals", headers=self.h).json()["items"], [])


if __name__ == "__main__":
    unittest.main()
