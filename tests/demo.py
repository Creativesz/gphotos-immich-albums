"""Run the web app with fake Google Photos and Immich: python -m tests.demo (after building the frontend)."""

import hashlib
import sys
import tempfile
import time
from pathlib import Path

import uvicorn

from gpia import account, service, web
from tests import fakes

PASSWORD = "demo-password-123"  # only for this local demo, user "admin"
SETUP = "--setup" in sys.argv  # start like a fresh installation

# (album, files in Google Photos, files also in Immich)
ALBUMS = [("Birthday 2026", 48, 48), ("Garden", 23, 23), ("Holiday Norway", 212, 209),
          ("Our wedding", 340, 340), ("Profile pictures", 12, 4), ("Road trip", 96, 91)]


class Immich(fakes.Immich):
    def find(self, checksums):
        known = {hashlib.sha1(f"{title}{i}".encode()).hexdigest() for title, _, have in ALBUMS for i in range(have)}
        return {c: {"assetId": c} for c in checksums if c in known}


fakes.Google.albums_data = {title: [f"{title}{i}" for i in range(total)] for title, total, _ in ALBUMS}

data = Path(tempfile.mkdtemp(prefix="gpia-demo-"))
env = {}
if not SETUP:
    (data / "cookies.txt").write_text("# Netscape HTTP Cookie File\n")
    env = {"IMMICH_URL": "http://127.0.0.1:2283", "IMMICH_API_KEY": "demo-key", "EXCLUDE_ALBUMS": "Profile pictures"}
runner = service.Runner(data, env, fakes.Google, Immich, send=lambda *a: None, session=fakes.Session)
login = account.Account(data)
if not SETUP:
    login.create("admin", PASSWORD)
    now = time.time()  # a month of made-up runs, for the dashboard
    runner.settings.update(lambda s: s.update(cookies_uploaded=now - 3 * 86400 - 5000))
    runner.history.update(lambda h: h["runs"].extend(
        {"time": now - day * 86400 - 3600, "duration": 38 + day * 7 % 23, "ok": day not in (9, 10),
         "error": None if day not in (9, 10) else "Not signed in to Google Photos", "checked": 3 + day % 4,
         "failed": 0, "added": 0 if day in (9, 10) else day * 37 % 53, "created": int(day % 11 == 0), "renamed": 0}
        for day in range(29, 0, -1)))
app = web.create_app(runner, login, static=Path(__file__).parent.parent / "frontend" / "dist")
uvicorn.run(app, host="127.0.0.1", port=8095, log_level="warning")
