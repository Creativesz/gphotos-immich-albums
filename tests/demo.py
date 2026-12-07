"""Run the web app with fake Google Photos and Immich: python -m tests.demo (after building the frontend)."""

import hashlib
import tempfile
from pathlib import Path

import uvicorn

from gpia import service, web
from tests import fakes

PASSWORD = "demo-password-123"  # only for this local demo

# (album, files in Google Photos, files also in Immich)
ALBUMS = [("Birthday 2026", 48, 48), ("Garden", 23, 23), ("Holiday Norway", 212, 209),
          ("Our wedding", 340, 340), ("Profile pictures", 12, 4), ("Road trip", 96, 91)]


class Immich(fakes.Immich):
    def find(self, checksums):
        known = {hashlib.sha1(f"{title}{i}".encode()).hexdigest() for title, _, have in ALBUMS for i in range(have)}
        return {c: {"assetId": c} for c in checksums if c in known}


fakes.Google.albums_data = {title: [f"{title}{i}" for i in range(total)] for title, total, _ in ALBUMS}

data = Path(tempfile.mkdtemp(prefix="gpia-demo-"))
(data / "cookies.txt").write_text("# Netscape HTTP Cookie File\n")
runner = service.Runner(data, {"IMMICH_URL": "http://127.0.0.1:2283", "IMMICH_API_KEY": "demo-key",
                               "EXCLUDE_ALBUMS": "Profile pictures"},
                        fakes.Google, Immich, send=lambda *a: None)
app = web.create_app(runner, PASSWORD, static=Path(__file__).parent.parent / "frontend" / "dist")
uvicorn.run(app, host="127.0.0.1", port=8095, log_level="warning")
