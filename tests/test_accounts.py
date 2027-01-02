import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.core import accounts, identity
from services.core.main import app
from services.core.storage import connection


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {
            "AADHI_DB_PATH": self.tmp.name + "/test.db", "AADHI_EMAIL_VERIFICATION": "off",
            "AADHI_PLATFORM_ADMINS": "ops@example.test", "AADHI_UPI_VPA": "aadhi@upi", "AADHI_UPI_NAME": "Aadhi",
            "RAZORPAY_KEY_ID": "", "RAZORPAY_KEY_SECRET": "", "AADHI_SMTP_HOST": "",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def signup(self, name, **extra):
        body = {"email": name + "@example.test", "password": "long-password-" + name, "tenant_name": name, "accept_terms": True, **extra}
        created = self.client.post("/api/register", json=body)
        self.assertEqual(created.status_code, 201, created.text)
        token = self.client.post("/api/login", json={"email": body["email"], "password": body["password"]}).json()["access_token"]
        return created.json(), {"Authorization": "Bearer " + token}

    def test_sliding_session(self):
        _, headers = self.signup("slide")
        token = headers["Authorization"][7:]
        with connection() as db:
            db.execute("UPDATE sessions SET expires_at=? WHERE token_hash=?", (int(time.time()) + 120, identity.digest(token)))
        self.assertEqual(self.client.get("/api/me", headers=headers).status_code, 200)
        info = self.client.get("/api/session", headers=headers).json()
        self.assertGreater(info["expires_in"], 11 * 3600)
        refreshed = self.client.post("/api/session/refresh", headers=headers).json()
        self.assertEqual(refreshed["access_token"], token)
        with connection() as db:
            db.execute("UPDATE sessions SET issued_at=? WHERE token_hash=?", (int(time.time()) - 31 * 86400, identity.digest(token)))
        self.client.get("/api/me", headers=headers)
        with connection() as db:
            db.execute("UPDATE sessions SET expires_at=? WHERE token_hash=?", (int(time.time()) - 1, identity.digest(token)))
        self.assertEqual(self.client.get("/api/me", headers=headers).status_code, 401)

    def test_terms_must_not_be_refused(self):
        refused = self.client.post("/api/register", json={"email": "x@example.test", "password": "long-password-x", "tenant_name": "x", "accept_terms": False})
        self.assertEqual(refused.status_code, 400)

    def test_email_verification_starts_trial(self):
        with patch.dict(os.environ, {"AADHI_EMAIL_VERIFICATION": "required"}):
            created, headers = self.signup("verify")
            tenant = created["tenant_id"]
            self.assertFalse(created["email_verified"])
            me = self.client.get("/api/me", headers=headers).json()
            self.assertFalse(me["email_verified"])
            self.assertEqual(me["organizations"][tenant]["subscription"]["status"], "trial")
            draft = lambda: self.client.post(f"/api/tenants/{tenant}/jobs", json={"description": "x"}, headers=headers)  # noqa: E731
            self.assertEqual(draft().status_code, 201)  # work starts without waiting for the email
            invite = self.client.post(f"/api/tenants/{tenant}/invitations", json={"email": "friend@example.test", "role": "member"}, headers=headers)
            self.assertEqual((invite.status_code, invite.json()["code"]), (403, "email_unverified"))  # nothing goes to others in Aadhi's name
            with connection() as db:
                db.execute("UPDATE subscriptions SET started_at=started_at-? WHERE tenant_id=?", (4 * 86400, tenant))
            self.assertEqual(draft().status_code, 201)  # the link never left the server, so nobody is locked out over it
            with connection() as db:
                db.execute("UPDATE email_outbox SET status='sent' WHERE kind='verification'")
            blocked = draft()
            self.assertEqual((blocked.status_code, blocked.json()["code"]), (403, "email_unverified"))
            with connection() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM email_outbox WHERE kind='verification'").fetchone()["n"], 1)
            # Read the token back the way the email link would carry it.
            token = "known-token-for-the-test-0123456789"
            with connection() as db:
                db.execute("UPDATE email_verifications SET token_hash=?", (identity.digest(token),))
            self.assertEqual(self.client.post("/api/verify-email", json={"token": "wrong-token-0123456789abcdef"}).status_code, 404)
            self.assertTrue(self.client.post("/api/verify-email", json={"token": token}).json()["verified"])
            sub = self.client.get(f"/api/tenants/{tenant}/subscription", headers=headers).json()
            self.assertEqual(sub["status"], "trial")
            self.assertEqual(sub["days_left"], 7)
            self.assertEqual(self.client.post(f"/api/tenants/{tenant}/jobs", json={"description": "x"}, headers=headers).status_code, 201)

    def test_sign_up_needs_only_an_email_and_a_password(self):
        with patch.dict(os.environ, {"AADHI_EMAIL_VERIFICATION": "required"}):
            created = self.client.post("/api/register", json={"email": "asha@example.test", "password": "long-password-asha", "accept_terms": True})
            self.assertEqual(created.status_code, 201, created.text)
            token = self.client.post("/api/login", json={"email": "asha@example.test", "password": "long-password-asha"}).json()["access_token"]
            headers = {"Authorization": "Bearer " + token}
            # An account from before, which was left waiting for its email, starts its trial at the next visit.
            with connection() as db:
                db.execute("UPDATE subscriptions SET status='pending_verification',started_at=NULL,ends_at=NULL WHERE tenant_id=?", (created.json()["tenant_id"],))
            me = self.client.get("/api/me", headers=headers).json()
            self.assertEqual(me["tenants"][0]["name"], "asha")
            self.assertEqual(me["organizations"][created.json()["tenant_id"]]["subscription"]["days_left"], 7)
        for wanted, target in (("/login", "/workspace"), ("/signup", "/workspace?signup=1"), ("/register", "/workspace?signup=1")):
            answer = self.client.get(wanted, follow_redirects=False)
            self.assertEqual((answer.status_code, answer.headers["location"]), (302, target))

    def test_links_that_the_mail_server_refused_are_sent_again(self):
        with patch.dict(os.environ, {"AADHI_EMAIL_VERIFICATION": "auto", "AADHI_SMTP_HOST": "mail.example.test"}):
            with patch("services.core.mailer._deliver", side_effect=OSError("(535, b'5.7.8 Authentication failed.')")) as deliver:
                _, headers = self.signup("first")
                self.signup("second")
                self.assertEqual(deliver.call_count, 2)
                self.assertFalse(self.client.get("/api/me", headers=headers).json()["confirmation_sent"])
                self.assertEqual(accounts.resend_failed_confirmations(), 0)
                self.assertEqual(deliver.call_count, 2)  # not again straight away
                self.assertEqual(accounts.resend_failed_confirmations(time.time() + 3600), 0)
                self.assertEqual(deliver.call_count, 3)  # one try to see whether mail works again
                _, ops = self.signup("ops")
                with connection() as db:
                    db.execute("UPDATE users SET email_verified_method='link' WHERE email='ops@example.test'")
                self.assertIn("535", self.client.get("/api/me", headers=ops).json()["mail_failing"])
            with patch("services.core.mailer._deliver") as deliver:
                self.assertEqual(accounts.resend_failed_confirmations(time.time() + 7200), 3)
                self.assertEqual({c.args[0] for c in deliver.call_args_list}, {"first@example.test", "second@example.test", "ops@example.test"})
                self.assertEqual(accounts.resend_failed_confirmations(time.time() + 9000), 0)
            self.assertTrue(self.client.get("/api/me", headers=headers).json()["confirmation_sent"])

    def test_operator_organization_is_internal(self):
        with patch.dict(os.environ, {"AADHI_EMAIL_VERIFICATION": "required"}):
            created, headers = self.signup("ops")
            tenant = created["tenant_id"]
            token = "operator-token-for-the-test-0123456789"
            with connection() as db:
                db.execute("UPDATE email_verifications SET token_hash=?", (identity.digest(token),))
            self.assertTrue(self.client.post("/api/verify-email", json={"token": token}).json()["verified"])
            sub = self.client.get(f"/api/tenants/{tenant}/subscription", headers=headers).json()
            self.assertEqual((sub["status"], sub["plan"]), ("complimentary", "internal"))
            # An operator org that already started a trial is moved on the next startup.
            with connection() as db:
                db.execute("UPDATE subscriptions SET plan='trial',status='trial' WHERE tenant_id=?", (tenant,))
            accounts.initialize()
            sub = self.client.get(f"/api/tenants/{tenant}/subscription", headers=headers).json()
            self.assertEqual(sub["status"], "complimentary")

    def test_forgot_password_flow(self):
        created, headers = self.signup("forgot")
        # Unknown addresses get the same answer, so the form cannot be used to find accounts.
        self.assertEqual(self.client.post("/api/password/forgot", json={"email": "nobody@example.test"}).json(), {"requested": True})
        self.assertEqual(self.client.post("/api/password/forgot", json={"email": "forgot@example.test"}).json(), {"requested": True})
        with connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM email_outbox WHERE kind='password_reset'").fetchone()["n"], 1)
            token = "reset-token-for-the-test-0123456789"
            db.execute("UPDATE password_resets SET token_hash=?", (identity.digest(token),))
        self.assertEqual(self.client.post("/api/password/reset/peek", json={"token": token}).json()["email"], "forgot@example.test")
        self.assertEqual(self.client.post("/api/password/reset", json={"token": token, "password": "short"}).status_code, 422)
        done = self.client.post("/api/password/reset", json={"token": token, "password": "a-brand-new-password"})
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(self.client.get("/api/me", headers=headers).status_code, 401)  # every device signed out
        self.assertEqual(self.client.post("/api/password/reset", json={"token": token, "password": "another-new-password"}).status_code, 404)
        self.assertEqual(self.client.post("/api/login", json={"email": "forgot@example.test", "password": "long-password-forgot"}).status_code, 401)
        self.assertEqual(self.client.post("/api/login", json={"email": "forgot@example.test", "password": "a-brand-new-password"}).status_code, 200)

    def test_operator_support_tools(self):
        customer, customer_headers = self.signup("customer")
        _, ops_headers = self.signup("ops")
        with connection() as db:
            db.execute("UPDATE users SET email_verified_method='link' WHERE email='ops@example.test'")
        # Customers cannot use operator tools.
        self.assertEqual(self.client.get("/api/admin/users", headers=customer_headers).status_code, 403)
        found = self.client.get("/api/admin/users?q=customer", headers=ops_headers).json()
        self.assertEqual([u["email"] for u in found], ["customer@example.test"])
        user_id = found[0]["id"]
        self.assertEqual(found[0]["memberships"][0]["role"], "owner")
        reset = self.client.post(f"/api/admin/users/{user_id}/password-reset", headers=ops_headers).json()
        self.assertEqual(reset["email"], "customer@example.test")
        self.assertIn("/workspace?reset=", reset["link"])  # no SMTP in tests: the operator gets the one-time link
        self.assertTrue(self.client.post(f"/api/admin/users/{user_id}/verify-email", headers=ops_headers).json()["verified"])
        self.assertEqual(self.client.post(f"/api/admin/users/{user_id}/sign-out", headers=ops_headers).json()["sessions_ended"], 1)
        self.assertEqual(self.client.get("/api/me", headers=customer_headers).status_code, 401)
        suspended = self.client.post(f"/api/admin/users/{user_id}/suspension", json={"suspended": True, "reason": "test"}, headers=ops_headers)
        self.assertTrue(suspended.json()["suspended"])
        login = self.client.post("/api/login", json={"email": "customer@example.test", "password": "long-password-customer"})
        self.assertEqual(login.status_code, 403)
        self.assertEqual(self.client.post(f"/api/admin/users/{user_id}/password-reset", headers=ops_headers).status_code, 422)
        self.client.post(f"/api/admin/users/{user_id}/suspension", json={"suspended": False}, headers=ops_headers)
        self.assertEqual(self.client.post("/api/login", json={"email": "customer@example.test", "password": "long-password-customer"}).status_code, 200)
        detail = self.client.get(f"/api/admin/organizations/{customer['tenant_id']}", headers=ops_headers).json()
        self.assertEqual(detail["members"][0]["email"], "customer@example.test")
        self.assertIsNotNone(detail["members"][0]["last_login_at"])
        actions = {e["action"] for e in detail["events"]}
        self.assertTrue({"operator_password_reset", "operator_email_confirmed", "operator_signed_out", "operator_suspended", "operator_restored"} <= actions)
        self.assertIn("ai_requests_30d", detail["usage"])

    def test_nothing_runs_after_the_trial(self):
        from services.core import agent_actions, agent_builder, ai_plans, ai_router, artifacts, followups, mcp_server, orchestration, runtime, scheduling
        created, headers = self.signup("ended")
        tenant, uid = created["tenant_id"], created["user_id"]
        for part in (agent_actions, agent_builder, artifacts, followups, orchestration, runtime, scheduling):
            part.initialize()
        now = int(time.time())
        cadence = json.dumps({"every": "interval", "seconds": 3600})
        job = self.client.post(f"/api/tenants/{tenant}/jobs", json={"description": "x"}, headers=headers).json()["id"]
        token = mcp_server.create_token(uid, tenant, "tool", "write", 30)["token"]
        with connection() as db:
            db.execute("INSERT INTO plans(id,job_id,tenant_id,body,status) VALUES ('p',?,?,'[]','approved')", (job, tenant))
            db.execute("INSERT INTO schedules(id,tenant_id,plan_id,owner,interval_seconds,next_at,cadence) VALUES ('s',?,'p',?,3600,?,?)", (tenant, uid, now - 5, cadence))
            db.execute("INSERT INTO execution_queue(id,plan_id,tenant_id,body,available_at) VALUES ('q','p',?,'{}',0)", (tenant,))
            db.execute("""INSERT INTO missions(id,tenant_id,goal,title,status,round,cadence,next_at,created_by,created_at,updated_at)
                          VALUES ('m',?,'g','g','scheduled',1,?,?,?,1,1)""", (tenant, cadence, now * 1000 - 5000, uid))
            db.execute("""INSERT INTO missions(id,tenant_id,goal,title,status,round,created_by,created_at,updated_at)
                          VALUES ('open',?,'g','g','active',1,?,1,1)""", (tenant, uid))
            db.execute("INSERT INTO artifact_builds(id,tenant_id,plan_id,user_id,status,started,heartbeat) VALUES ('b',?,'p',?,'queued',?,?)", (tenant, uid, now, now))
            db.execute("""INSERT INTO custom_agents(id,tenant_id,name,purpose,template,blueprint,status,next_run_at,created_by,created_at,updated_at)
                          VALUES ('a',?,'n','p','custom',?,'active',?,?,1,1)""", (tenant, json.dumps({"schedule": {"kind": "interval", "minutes": 60}}), now - 5, uid))
            # The second it ends, before the sweep has marked it.
            db.execute("UPDATE subscriptions SET ends_at=? WHERE tenant_id=?", (now - 1, tenant))

        def work():
            """Everything the worker starts by itself. Returns what was started."""
            started = []
            with patch.object(scheduling, "spawn", side_effect=lambda *a: started.append("schedule") or "r"), \
                    patch.object(orchestration, "_advance", side_effect=lambda mission, _: started.append("goal " + mission["id"]) or []), \
                    patch.object(artifacts, "_run_build", side_effect=lambda *a: started.append("build")), \
                    patch.object(agent_builder, "start_run", side_effect=lambda *a, **k: started.append("agent")):
                scheduling.tick()
                orchestration.tick(wait=True)
                agent_builder.run_due()
                artifacts.run_queued_builds()
                if runtime.claim():
                    started.append("run")
                time.sleep(0.2)  # builds start in a thread
            return sorted(started)

        self.assertEqual(work(), [])
        self.assertTrue(self.client.get("/api/me", headers=headers).json()["organizations"][tenant]["subscription"]["read_only"])
        self.assertEqual(self.client.post(f"/api/tenants/{tenant}/jobs", json={"description": "x"}, headers=headers).status_code, 402)
        key = {"Authorization": "Bearer " + token}
        self.assertEqual(self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=key).status_code, 402)
        self.assertEqual(self.client.post("/api/openai/v1/chat/completions", json={"model": "auto", "messages": [{"role": "user", "content": "hi"}]}, headers=key).status_code, 402)
        scope = ai_plans.use_tenant(tenant)
        try:
            with self.assertRaises(accounts.PlanEnded):
                ai_router.complete([{"role": "user", "content": "hi"}])
        finally:
            ai_plans._tenant.reset(scope)
        accounts.sweep()
        self.assertEqual(work(), [])
        # With a plan, queued work goes on. Missed times are not made up; the next regular time runs.
        with connection() as db:
            accounts.activate_paid(db, tenant, "pro", "monthly", None)
        self.assertEqual(work(), ["build", "goal open", "run"])
        with connection() as db:
            db.execute("UPDATE schedules SET next_at=?", (now - 1,))
            db.execute("UPDATE missions SET next_at=? WHERE id='m'", (now * 1000 - 1,))
            db.execute("UPDATE custom_agents SET next_run_at=?", (now - 1,))
        self.assertEqual(work(), ["agent", "goal m", "goal open", "schedule"])

    def test_trial_reminder_expiry_and_reset(self):
        created, headers = self.signup("trial")
        tenant = created["tenant_id"]
        self.client.post(f"/api/tenants/{tenant}/jobs", json={"description": "keep me?"}, headers=headers)
        ends = accounts.subscription(tenant)["ends_at"]
        self.assertEqual(accounts.sweep(now=ends - 6 * 86400)["reminded"], 0)
        self.assertEqual(accounts.sweep(now=ends - 86400)["reminded"], 1)
        self.assertEqual(accounts.sweep(now=ends - 3600)["reminded"], 0)
        self.assertEqual(accounts.sweep(now=ends + 1)["expired"], 1)
        self.assertEqual(self.client.post(f"/api/tenants/{tenant}/jobs", json={"description": "x"}, headers=headers).status_code, 402)
        self.assertEqual(self.client.get(f"/api/tenants/{tenant}/jobs", headers=headers).status_code, 200)
        self.assertEqual(accounts.sweep(now=ends + 86400)["reset"], 0)
        self.assertEqual(accounts.sweep(now=int(time.time()) + 8 * 86400 + 3 * 86400 + 60)["reset"], 1)
        self.assertEqual(self.client.get(f"/api/tenants/{tenant}/jobs", headers=headers).json(), [])
        with connection() as db:
            kinds = [r["kind"] for r in db.execute("SELECT kind FROM email_outbox ORDER BY created_at")]
        self.assertEqual(kinds, ["trial_reminder", "trial_expired", "trial_reset"])
        # The team survives a reset and can still ask for a quote.
        self.assertEqual(self.client.get("/api/me", headers=headers).status_code, 200)
        order = self.client.post(f"/api/tenants/{tenant}/billing/orders", json={"plan": "pro", "cycle": "monthly"}, headers=headers)
        self.assertEqual(order.status_code, 201, order.text)

    def test_roles_and_invitations(self):
        owner, oh = self.signup("owner")
        tenant = owner["tenant_id"]
        invite = self.client.post(f"/api/tenants/{tenant}/invitations", json={"email": "viewer@example.test", "role": "viewer"}, headers=oh)
        self.assertEqual(invite.status_code, 201)
        self.assertIn("/workspace?invite=", invite.json()["link"])
        code = invite.json()["code"]
        peek = self.client.post("/api/invitations/peek", json={"code": code}).json()
        self.assertEqual((peek["organization"], peek["role"], peek["has_account"]), ("owner", "viewer", False))
        wrong = self.client.post("/api/register", json={"email": "other@example.test", "password": "long-password-x", "invite_code": code})
        self.assertEqual(wrong.status_code, 409)
        joined = self.client.post("/api/register", json={"email": "viewer@example.test", "password": "long-password-v", "invite_code": code, "accept_terms": True})
        self.assertEqual(joined.json()["tenant_id"], tenant)
        vh = {"Authorization": "Bearer " + self.client.post("/api/login", json={"email": "viewer@example.test", "password": "long-password-v"}).json()["access_token"]}
        me = self.client.get("/api/me", headers=vh).json()
        self.assertEqual(me["tenants"], [{"id": tenant, "name": "owner", "role": "viewer"}])
        self.assertTrue(me["email_verified"])
        denied = self.client.post(f"/api/tenants/{tenant}/jobs", json={"description": "x"}, headers=vh)
        self.assertEqual((denied.status_code, denied.json()["code"]), (403, "read_only_role"))
        self.assertEqual(self.client.get(f"/api/tenants/{tenant}/jobs", headers=vh).status_code, 200)
        # Admins invite members and viewers only.
        self.assertEqual(self.client.patch(f"/api/tenants/{tenant}/members", json={"email": "viewer@example.test", "role": "admin"}, headers=oh).status_code, 204)
        self.assertEqual(self.client.post(f"/api/tenants/{tenant}/invitations", json={"email": "a2@example.test", "role": "admin"}, headers=vh).status_code, 403)
        self.assertEqual(self.client.post(f"/api/tenants/{tenant}/invitations", json={"email": "m2@example.test", "role": "member"}, headers=vh).status_code, 201)
        self.assertEqual(self.client.post(f"/api/tenants/{tenant}/members/remove", json={"email": "owner@example.test"}, headers=vh).status_code, 403)
        self.assertEqual(self.client.post(f"/api/tenants/{tenant}/owner", json={"email": "viewer@example.test"}, headers=oh).status_code, 204)
        self.assertEqual(self.client.post(f"/api/tenants/{tenant}/members/remove", json={"email": "owner@example.test"}, headers=vh).status_code, 204)
        self.assertEqual(self.client.get(f"/api/tenants/{tenant}/jobs", headers=oh).status_code, 403)

    def test_environment_requires_acknowledgement(self):
        created, headers = self.signup("env")
        tenant = created["tenant_id"]
        self.assertEqual(self.client.get(f"/api/tenants/{tenant}/environment", headers=headers).json()["environment"], "sandbox")
        self.assertEqual(self.client.put(f"/api/tenants/{tenant}/environment", json={"environment": "prod"}, headers=headers).status_code, 422)
        changed = self.client.put(f"/api/tenants/{tenant}/environment", json={"environment": "prod", "acknowledge": True}, headers=headers)
        self.assertEqual(changed.json()["environment"], "prod")
        self.assertIsNotNone(changed.json()["acknowledged_at"])

    def legacy_order(self, tenant, method, plan="pro", cycle="monthly", total=294882, gateway_ref=None):
        """An order placed while prices were public."""
        with connection() as db:
            uid = db.execute("SELECT user_id FROM memberships WHERE tenant_id=?", (tenant,)).fetchone()["user_id"]
            db.execute("""INSERT INTO billing_orders(id,tenant_id,plan,cycle,amount,tax,total,method,status,gateway_ref,created_by,created_at)
                          VALUES ('OLD1',?,?,?,?,?,?,?,'pending',?,?,?)""",
                       (tenant, plan, cycle, 249900, 44982, total, method, gateway_ref, uid, int(time.time())))
        return "OLD1"

    def operator(self):
        _, ops = self.signup("ops")
        # An operator address registered while email was off has not proven its mailbox yet.
        self.assertEqual(self.client.get("/api/admin/orders", headers=ops).status_code, 403)
        self.assertTrue(self.client.get("/api/me", headers=ops).json()["operator_pending"])
        self.client.post("/api/verify-email/resend", headers=ops)
        with connection() as db:
            db.execute("UPDATE email_verifications SET token_hash=?", (identity.digest("operator-link-token-0123456789"),))
        self.client.post("/api/verify-email", json={"token": "operator-link-token-0123456789"})
        self.assertTrue(self.client.get("/api/me", headers=ops).json()["platform_admin"])
        return ops

    def test_quote_request_and_operator_confirmation(self):
        created, headers = self.signup("payer")
        tenant = created["tenant_id"]
        url = f"/api/tenants/{tenant}/billing"
        overview = self.client.get(url, headers=headers).json()
        self.assertEqual(overview["contact"], "admin@aadhi.io")
        for plan in overview["plans"].values():  # no amount reaches the customer
            self.assertEqual(set(plan), {"name", "for", "tagline", "features"})
        for method in ("gateway", "upi"):
            self.assertEqual(self.client.post(url + "/orders", json={"plan": "pro", "method": method}, headers=headers).status_code, 422)
        quote = self.client.post(url + "/orders", json={"plan": "business", "cycle": "yearly", "method": "quote", "gstin": "29ABCDE1234F1Z5",
                                                        "note": "Team size: 11–50"}, headers=headers)
        self.assertEqual((quote.status_code, quote.json()["status"]), (201, "quote_requested"))
        with connection() as db:
            mails = {r["kind"]: r["recipient"] for r in db.execute("SELECT kind,recipient FROM email_outbox")}
        self.assertEqual((mails["quote_request"], mails["quote_request_ack"]), ("admin@aadhi.io", "payer@example.test"))
        ops = self.operator()
        self.assertEqual(self.client.get("/api/admin/orders", headers=headers).status_code, 403)
        queue = self.client.get("/api/admin/orders", headers=ops).json()
        self.assertEqual((queue[0]["status"], queue[0]["note"]), ("quote_requested", "Team size: 11–50"))
        paid_url = f"/api/admin/orders/{quote.json()['id']}/paid"
        self.assertEqual(self.client.post(paid_url, json={"reference": "NEFT1"}, headers=ops).status_code, 422)  # the amount is needed
        paid = self.client.post(paid_url, json={"reference": "NEFT1", "amount": 1180000}, headers=ops).json()
        self.assertTrue(paid["invoice_no"].startswith("AADHI/"))
        sub = self.client.get(f"/api/tenants/{tenant}/subscription", headers=headers).json()
        self.assertEqual((sub["status"], sub["plan"]), ("active", "business"))
        self.assertGreaterEqual(sub["days_left"], 364)
        invoice = self.client.get(f"{url}/orders/{quote.json()['id']}/invoice", headers=headers).json()
        self.assertEqual((invoice["status"], invoice["amount"], invoice["tax"]), ("paid", 1000000, 180000))
        self.assertEqual(self.client.get(f"/api/tenants/{tenant}/ai-plan", headers=headers).json()["plan"], "pro")
        second = self.client.post(url + "/orders", json={"plan": "enterprise"}, headers=headers).json()
        self.assertEqual(self.client.post(f"{url}/orders/{second['id']}/cancel", headers=headers).status_code, 204)

    def test_open_upi_order_can_still_be_paid(self):
        created, headers = self.signup("upi")
        tenant = created["tenant_id"]
        url = f"/api/tenants/{tenant}/billing/orders/{self.legacy_order(tenant, 'upi')}"
        upi = self.client.get(url + "/upi", headers=headers).json()
        self.assertTrue(upi["uri"].startswith("upi://pay?pa=aadhi%40upi"))
        self.assertTrue(upi["qr"].startswith("data:image/svg+xml"))
        self.assertEqual(self.client.post(url + "/upi-reference", json={"reference": "412345678901"}, headers=headers).json()["status"], "verifying")
        paid = self.client.post("/api/admin/orders/OLD1/paid", json={"reference": "412345678901"}, headers=self.operator()).json()
        self.assertEqual(paid["status"], "paid")

    def test_access_requests_are_for_operators(self):
        created, headers = self.signup("nosy")
        body = {"kind": "quote", "name": "Asha", "email": "asha@example.in", "company": "Shakti <b>", "interest": "Business", "message": "Team size: 1–10"}
        self.assertEqual(self.client.post("/api/access-requests", json=body).status_code, 201)
        with connection() as db:
            mail = db.execute("SELECT recipient FROM email_outbox WHERE kind='website_quote_request'").fetchone()
        self.assertEqual(mail["recipient"], "admin@aadhi.io")
        self.assertEqual(self.client.get(f"/api/tenants/{created['tenant_id']}/access-requests", headers=headers).status_code, 403)
        ops = self.operator()
        mine = self.client.get("/api/me", headers=ops).json()["tenants"][0]["id"]
        self.assertEqual(self.client.get(f"/api/tenants/{mine}/access-requests", headers=ops).json()[0]["kind"], "quote")

    def test_gateway_return_and_webhook_signatures(self):
        created, headers = self.signup("gateway")
        tenant = created["tenant_id"]
        with patch.dict(os.environ, {"RAZORPAY_KEY_ID": "rzp_test", "RAZORPAY_KEY_SECRET": "secret", "RAZORPAY_WEBHOOK_SECRET": "hook"}):
            order = {"id": self.legacy_order(tenant, "gateway", "business", "yearly", gateway_ref="plink_1")}
            params = {"razorpay_payment_link_id": "plink_1", "razorpay_payment_link_reference_id": order["id"],
                      "razorpay_payment_link_status": "paid", "razorpay_payment_id": "pay_1"}
            bad = self.client.get("/api/billing/razorpay/return", params={**params, "razorpay_signature": "x"}, follow_redirects=False)
            self.assertIn("payment=failed", bad.headers["location"])
            signature = hmac.new(b"secret", "|".join(params.values()).encode(), hashlib.sha256).hexdigest()
            good = self.client.get("/api/billing/razorpay/return", params={**params, "razorpay_signature": signature}, follow_redirects=False)
            self.assertIn("payment=paid", good.headers["location"])
            self.assertEqual(accounts.subscription(tenant)["plan"], "business")
            body = json.dumps({"event": "payment_link.paid", "payload": {"payment_link": {"entity": {"id": "plink_1", "reference_id": order["id"]}},
                                                                         "payment": {"entity": {"id": "pay_1"}}}}).encode()
            self.assertEqual(self.client.post("/api/billing/razorpay/webhook", content=body, headers={"x-razorpay-signature": "no"}).status_code, 401)
            sig = hmac.new(b"hook", body, hashlib.sha256).hexdigest()
            replay = self.client.post("/api/billing/razorpay/webhook", content=body, headers={"x-razorpay-signature": sig}).json()
            self.assertEqual(replay["status"], "paid")
            with connection() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM billing_orders WHERE invoice_no IS NOT NULL").fetchone()["n"], 1)

    def test_domains(self):
        self.assertIn("One Aadhi.", self.client.get("/", headers={"host": "aadhi.io"}).text)
        app_root = self.client.get("/", headers={"host": "aadhi.online"}, follow_redirects=False)
        self.assertEqual((app_root.status_code, app_root.headers["location"]), (302, "/workspace"))
        self.assertIn("Aadhi Marketplace", self.client.get("/", headers={"host": "aadhi.shop"}).text)
        for page in ("/privacy", "/terms", "/data-policy", "/refunds"):
            self.assertEqual(self.client.get(page).status_code, 200)


if __name__ == "__main__":
    unittest.main()
