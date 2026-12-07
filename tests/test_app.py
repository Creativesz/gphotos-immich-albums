import io
import tempfile
import unittest
from http.cookiejar import Cookie
from pathlib import Path

from fastapi.testclient import TestClient

from gpia import account, service, store, sync, web
from tests import fakes

PASSWORD = "test-password-123"
HEADERS = {"X-GPIA": "1"}
ENV = {"IMMICH_URL": "http://immich.test", "IMMICH_API_KEY": "test-key", "EXCLUDE_ALBUMS": "Profile pictures"}
SMTP = {"host": "mail.test", "port": 587, "security": "starttls", "username": "u", "password": "test-smtp",
        "sender": "a@mail.test", "recipient": "b@mail.test"}
COOKIES = ("# Netscape HTTP Cookie File\n"
           ".google.com\tTRUE\t/\tTRUE\t2147483647\tSID\ttest\n"
           ".example.com\tTRUE\t/\tTRUE\t2147483647\tother\tsecret\n")


class Case(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        (self.data / "cookies.txt").write_text(COOKIES)
        self.mails, self.now = [], 1_000_000.0
        fakes.Google.signed_in, fakes.Immich.created = True, []
        fakes.Session.refreshes, fakes.Session.broken = 0, False
        self.runner = service.Runner(self.data, ENV, fakes.Google, fakes.Immich,
                                     lambda smtp, subject, body: self.mails.append(subject), lambda: self.now,
                                     fakes.Session)
        self.addCleanup(service.log.removeHandler, self.runner.messages)


class RunnerTest(Case):
    def test_upgrade_keeps_skip_list(self):
        self.runner.run()
        self.assertEqual(fakes.Immich.created, ["Trip"])
        self.assertEqual(self.runner.settings.get()["albums"], {"k-Trip": True, "k-Profile pictures": False})

    def test_reenabled_album_syncs_at_once(self):
        self.runner.run()
        self.runner.settings.update(lambda s: s["albums"].update({"k-Profile pictures": True}))
        self.runner.run()
        self.assertEqual(fakes.Immich.created, ["Trip", "Profile pictures"])

    def test_preview_changes_nothing(self):
        self.runner.run(preview=True)
        self.assertEqual(fakes.Immich.created, [])
        self.assertNotIn("last_run", self.runner.state.get())
        self.assertEqual(self.runner.state.get()["albums"], {})

    def test_mail_on_sign_out_daily_reminder_and_recovery(self):
        self.runner.settings.update(lambda s: s.update(smtp=SMTP))
        fakes.Google.signed_in = False
        self.runner.run()
        self.runner.run()
        self.now += 24 * 3600
        self.runner.run()
        fakes.Google.signed_in = True
        self.runner.run()
        self.assertEqual(self.mails, ["Google Photos sync is not working"] * 2 + ["Google Photos sync works again"])

    def options(self, **changes):
        self.runner.settings.update(lambda s: s.update(smtp=SMTP, mail={**store.DEFAULT_MAIL, **changes}))

    def failing_runs(self, hours_between, runs=3):
        fakes.Google.signed_in = False
        for _ in range(runs):
            self.runner.run()
            self.now += hours_between * 3600

    def test_mail_switched_off_sends_nothing(self):
        self.options(enabled=False, summary="daily")
        self.failing_runs(48)
        self.assertEqual(self.mails, [])

    def test_unwanted_kinds_are_not_mailed(self):
        self.options(cookies=False, recovery=False)
        self.failing_runs(48)
        self.assertEqual(self.mails, [])
        self.options(recovery=False)
        self.failing_runs(1, runs=1)
        fakes.Google.signed_in = True
        self.runner.run()
        self.assertEqual(self.mails, ["Google Photos sync is not working"])

    def test_reminder_frequency(self):
        self.options(remind_hours=0)
        self.failing_runs(48)
        self.assertEqual(len(self.mails), 1)
        self.mails.clear()
        self.options(remind_hours=6)
        self.failing_runs(3, runs=4)
        self.assertEqual(len(self.mails), 2)

    def test_summary_once_per_period(self):
        self.options(summary="daily")
        for _ in range(4):
            self.runner.run()
            self.now += 13 * 3600
        self.assertEqual(self.mails, ["Google Photos sync summary"])

    def test_broken_mail_does_not_break_the_run(self):
        self.runner.settings.update(lambda s: s.update(smtp=SMTP))
        self.runner.send = lambda *a: (_ for _ in ()).throw(OSError("down"))
        fakes.Google.signed_in = False
        self.runner.run()
        self.assertFalse(self.runner.state.get()["last_run"]["ok"])

    def test_uploaded_cookies_are_not_overwritten_by_a_running_sync(self):
        google = sync.GooglePhotos.__new__(sync.GooglePhotos)
        google.cookies_file, google.loaded = self.data / "cookies.txt", 0
        google.save_cookies()
        self.assertEqual((self.data / "cookies.txt").read_text(), COOKIES)


class SessionTest(Case):
    def test_refresh_asks_google_and_keeps_the_new_cookie(self):
        session = sync.Session(str(self.data / "cookies.txt"))
        sent = []

        class Opener:
            def open(self, request, timeout):
                sent.append((request.full_url, request.get_method(), request.data,
                             request.get_header("Content-type")))
                session.jar.set_cookie(Cookie(0, "__Secure-1PSIDTS", "fresh", None, False, ".google.com", True, True,
                                              "/", True, True, 2147483647, False, None, None, {}))
                return io.BytesIO()

        session.opener = Opener()
        self.assertTrue(session.refresh())
        session.save_cookies()
        self.assertEqual(sent, [("https://accounts.google.com/RotateCookies", "POST",
                                 b'[000,"-0000000000000000000"]', "application/json")])
        self.assertIn("__Secure-1PSIDTS	fresh", (self.data / "cookies.txt").read_text())
        self.assertFalse(session.refresh())  # Google sent the same cookie: nothing new

    def test_refreshes_every_few_minutes(self):
        for _ in range(3):
            self.runner.keep_alive()
        self.assertEqual(fakes.Session.refreshes, 1)
        self.now += service.REFRESH_EVERY
        self.runner.keep_alive()
        self.assertEqual(fakes.Session.refreshes, 2)
        self.assertEqual(self.runner.state.get()["refresh"], {"time": self.now, "ok": True, "renewed": self.now})

    def test_a_refused_refresh_is_recorded_and_survived(self):
        fakes.Session.broken = True
        self.runner.keep_alive()
        self.assertFalse(self.runner.state.get()["refresh"]["ok"])

    def test_no_refresh_for_a_dead_session(self):
        fakes.Google.signed_in = False
        self.runner.run()
        first = self.now
        self.now += 3600
        self.runner.run()
        self.runner.keep_alive()
        self.assertEqual(fakes.Session.refreshes, 0)
        self.assertEqual(self.runner.state.get()["signed_out_since"], first)
        fakes.Google.signed_in = True
        self.runner.run()
        self.assertNotIn("signed_out_since", self.runner.state.get())


class WebTest(Case):
    def setUp(self):
        super().setUp()
        self.account = account.Account(self.data)
        self.account.create("admin", PASSWORD)
        self.client = TestClient(web.create_app(self.runner, self.account, worker=False))

    def sign_in(self, password=PASSWORD):
        body = {"username": "admin", "password": password}
        self.assertEqual(self.client.post("/api/login", json=body, headers=HEADERS).status_code, 200)

    def test_everything_needs_a_session(self):
        for path in ("/api/status", "/api/albums", "/api/settings"):
            self.assertEqual(self.client.get(path).status_code, 401, path)
        self.assertEqual(self.client.post("/api/cookies", json={"content": "x"}, headers=HEADERS).status_code, 401)

    def test_requires_header_and_limits_guessing(self):
        right = {"username": "admin", "password": PASSWORD}
        self.assertEqual(self.client.post("/api/login", json=right).status_code, 403)
        wrong = {"username": "admin", "password": "no"}
        codes = [self.client.post("/api/login", json=wrong, headers=HEADERS).status_code for _ in range(6)]
        self.assertEqual(codes, [401] * 5 + [429])

    def test_refuses_large_or_unsized_bodies(self):
        huge = {"password": "x" * 2_000_000}
        self.assertEqual(self.client.post("/api/login", json=huge, headers=HEADERS).status_code, 413)
        chunked = self.client.post("/api/login", content=iter([b"{}"]), headers=HEADERS)
        self.assertEqual(chunked.status_code, 411)

    def test_guessing_is_limited_across_addresses(self):
        app = web.create_app(self.runner, self.account, worker=False)
        codes = [TestClient(app, client=(f"10.0.{i // 250}.{i % 250}", 1)).post(
            "/api/login", json={"username": "a", "password": "no"}, headers=HEADERS).status_code for i in range(web.LOGIN_TOTAL + 1)]
        self.assertEqual(codes[-2:], [401, 429])

    def test_rejects_odd_immich_input(self):
        self.sign_in()
        for body in ({"url": "http://immich.test", "api_key": "a" + chr(10) + "b"},
                     {"url": "http://user:pw@immich.test", "api_key": "k"},
                     {"url": "http://immich.test/?x=", "api_key": "k"}):
            code = self.client.put("/api/settings/immich", json=body, headers=HEADERS).status_code
            self.assertIn(code, (400, 422), body)

    def test_unchanged_address_with_slash_keeps_the_key(self):
        self.sign_in()
        self.runner.settings.update(lambda s: s.update(immich_url="http://immich.test/"))
        body = {"url": "http://immich.test/", "api_key": ""}
        self.assertEqual(self.client.put("/api/settings/immich", json=body, headers=HEADERS).status_code, 200)

    def test_security_headers(self):
        headers = self.client.get("/api/status").headers
        self.assertIn("form-action 'self'", headers["content-security-policy"])
        self.assertEqual(headers["x-content-type-options"], "nosniff")

    def test_secrets_are_write_only_and_bound_to_their_target(self):
        self.sign_in()
        self.assertNotIn("test-key", self.client.get("/api/settings").text)
        body = {"url": "http://elsewhere.test", "api_key": ""}
        self.assertEqual(self.client.put("/api/settings/immich", json=body, headers=HEADERS).status_code, 400)
        self.client.put("/api/settings/smtp", json=SMTP, headers=HEADERS)
        self.assertNotIn("test-smtp", self.client.get("/api/settings").text)
        moved = SMTP | {"host": "evil.test", "password": ""}
        self.assertEqual(self.client.put("/api/settings/smtp", json=moved, headers=HEADERS).status_code, 400)

    def test_rejects_unknown_fields_without_echoing_them(self):
        self.sign_in()
        body = {"interval_minutes": 60, "include_new": True, "albums": "sneaky"}
        response = self.client.put("/api/settings/schedule", json=body, headers=HEADERS)
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("sneaky", response.text)

    def test_cookie_upload_keeps_only_google(self):
        self.sign_in()
        response = self.client.post("/api/cookies", json={"content": COOKIES}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        saved = (self.data / "cookies.txt").read_text()
        self.assertIn("google.com", saved)
        self.assertNotIn("example.com", saved)
        fakes.Google.signed_in = False
        self.assertEqual(self.client.post("/api/cookies", json={"content": COOKIES}, headers=HEADERS).status_code, 400)
        self.assertEqual(list(self.data.glob("*.upload")), [])

    def test_setup_only_once(self):
        body = {"username": "intruder", "password": "another-password-1"}
        self.assertEqual(self.client.post("/api/setup", json=body, headers=HEADERS).status_code, 409)
        self.assertFalse(self.account.verify("intruder", "another-password-1"))

    def test_fresh_setup_creates_account_and_waits_for_finish(self):
        self.account.path.unlink()
        self.assertEqual(self.client.get("/api/session").json(), {"needs_setup": True, "signed_in": False})
        short = {"username": "me", "password": "short"}
        self.assertEqual(self.client.post("/api/setup", json=short, headers=HEADERS).status_code, 422)
        body = {"username": "me", "password": "a-long-password-1"}
        self.assertEqual(self.client.post("/api/setup", json=body, headers=HEADERS).status_code, 200)
        self.assertNotIn("a-long-password-1", self.account.path.read_text())
        self.assertFalse(self.runner.configured())
        self.client.post("/api/setup/finish", headers=HEADERS)
        self.assertTrue(self.runner.configured())

    def test_changing_the_account_needs_the_current_password(self):
        self.sign_in()
        other = TestClient(self.client.app)
        other.post("/api/login", json={"username": "admin", "password": PASSWORD}, headers=HEADERS)
        body = {"current_password": "wrong", "username": "me", "password": "new-password-123"}
        self.assertEqual(self.client.put("/api/account", json=body, headers=HEADERS).status_code, 400)
        body["current_password"] = PASSWORD
        self.assertEqual(self.client.put("/api/account", json=body, headers=HEADERS).status_code, 200)
        self.assertTrue(self.account.verify("me", "new-password-123"))
        self.assertEqual(self.client.get("/api/settings").json()["username"], "me")
        self.assertEqual(other.get("/api/settings").status_code, 401)

    def test_history_counts_changes_but_not_previews(self):
        self.sign_in()
        self.runner.run(preview=True)
        self.runner.run()
        runs = self.client.get("/api/history").json()
        self.assertEqual(len(runs), 1)
        self.assertEqual({k: runs[0][k] for k in ("ok", "checked", "added", "created", "failed")},
                         {"ok": True, "checked": 1, "added": 1, "created": 1, "failed": 0})
        self.now += service.KEEP_HISTORY + 1
        fakes.Google.signed_in = False
        self.runner.run()
        self.assertEqual([r["ok"] for r in self.client.get("/api/history").json()], [False])

    def test_connection_test_passes_against_a_working_immich(self):
        self.sign_in()
        body = {"url": "http://immich.test", "api_key": ""}
        response = self.client.post("/api/settings/immich/test", json=body, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)

    def test_mail_options(self):
        self.sign_in()
        self.assertTrue(self.client.get("/api/settings").json()["mail"]["enabled"])
        body = {"enabled": False, "cookies": True, "errors": False, "recovery": True, "remind_hours": 168,
                "summary": "weekly"}
        self.assertEqual(self.client.put("/api/settings/mail", json=body, headers=HEADERS).status_code, 200)
        self.assertEqual(self.client.get("/api/settings").json()["mail"], body)
        bad = body | {"remind_hours": 1}
        self.assertEqual(self.client.put("/api/settings/mail", json=bad, headers=HEADERS).status_code, 422)

    def test_status_tells_how_old_the_cookies_are(self):
        self.sign_in()
        status = lambda: self.client.get("/api/status").json()["session"]
        self.assertEqual(status(), {"uploaded": None, "refresh": None, "signed_out_since": None})
        response = self.client.post("/api/cookies", json={"content": COOKIES}, headers=HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(status()["uploaded"], self.now)

    def test_follow_renames_setting(self):
        self.sign_in()
        body = {"interval_minutes": 60, "include_new": True, "follow_renames": True}
        self.assertEqual(self.client.put("/api/settings/schedule", json=body, headers=HEADERS).status_code, 200)
        self.assertTrue(self.client.get("/api/settings").json()["follow_renames"])

    def test_album_switch(self):
        self.sign_in()
        self.runner.run()
        self.client.put("/api/albums", json={"keys": ["k-Trip", "nope"], "enabled": False}, headers=HEADERS)
        albums = {a["title"]: a["enabled"] for a in self.client.get("/api/albums").json()}
        self.assertEqual(albums, {"Trip": False, "Profile pictures": False})
        self.assertNotIn("nope", self.runner.settings.get()["albums"])


if __name__ == "__main__":
    unittest.main()
