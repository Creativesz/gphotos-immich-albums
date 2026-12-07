import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from gpia import service, sync, web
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
        self.runner = service.Runner(self.data, ENV, fakes.Google, fakes.Immich,
                                     lambda smtp, subject, body: self.mails.append(subject), lambda: self.now)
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
        self.now += service.REMIND_EVERY
        self.runner.run()
        fakes.Google.signed_in = True
        self.runner.run()
        self.assertEqual(self.mails, ["Google Photos sync is not working"] * 2 + ["Google Photos sync works again"])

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


class WebTest(Case):
    def setUp(self):
        super().setUp()
        self.client = TestClient(web.create_app(self.runner, PASSWORD, worker=False))

    def sign_in(self):
        self.assertEqual(self.client.post("/api/login", json={"password": PASSWORD}, headers=HEADERS).status_code, 200)

    def test_everything_needs_a_session(self):
        for path in ("/api/status", "/api/albums", "/api/settings"):
            self.assertEqual(self.client.get(path).status_code, 401, path)
        self.assertEqual(self.client.post("/api/cookies", json={"content": "x"}, headers=HEADERS).status_code, 401)

    def test_requires_header_and_limits_guessing(self):
        self.assertEqual(self.client.post("/api/login", json={"password": PASSWORD}).status_code, 403)
        codes = [self.client.post("/api/login", json={"password": "no"}, headers=HEADERS).status_code
                 for _ in range(6)]
        self.assertEqual(codes, [401] * 5 + [429])

    def test_refuses_large_or_unsized_bodies(self):
        huge = {"password": "x" * 2_000_000}
        self.assertEqual(self.client.post("/api/login", json=huge, headers=HEADERS).status_code, 413)
        chunked = self.client.post("/api/login", content=iter([b"{}"]), headers=HEADERS)
        self.assertEqual(chunked.status_code, 411)

    def test_guessing_is_limited_across_addresses(self):
        app = web.create_app(self.runner, PASSWORD, worker=False)
        codes = [TestClient(app, client=(f"10.0.{i // 250}.{i % 250}", 1)).post(
            "/api/login", json={"password": "no"}, headers=HEADERS).status_code for i in range(web.LOGIN_TOTAL + 1)]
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
