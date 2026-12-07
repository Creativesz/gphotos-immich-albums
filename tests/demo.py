"""Run the web app with fake Google Photos and Immich: python -m tests.demo (after building the frontend)."""

import tempfile
from pathlib import Path

import uvicorn

from gpia import service, web
from tests import fakes

PASSWORD = "demo-password-123"  # only for this local demo

data = Path(tempfile.mkdtemp(prefix="gpia-demo-"))
(data / "cookies.txt").write_text("# Netscape HTTP Cookie File\n")
runner = service.Runner(data, {"IMMICH_URL": "http://immich.test", "IMMICH_API_KEY": "demo-key",
                               "EXCLUDE_ALBUMS": "Profile pictures"},
                        fakes.Google, fakes.Immich, send=lambda *a: None)
app = web.create_app(runner, PASSWORD, static=Path(__file__).parent.parent / "frontend" / "dist")
uvicorn.run(app, host="127.0.0.1", port=8095, log_level="warning")
