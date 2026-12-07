"""JSON files in the data directory. They hold secrets, so only the owner may read them."""

import copy
import json
import os
import threading
from pathlib import Path

DEFAULT_SMTP = {"host": "", "port": 587, "security": "starttls", "username": "", "password": "",
                "sender": "", "recipient": ""}

# remind_hours 0: mail a problem once
DEFAULT_MAIL = {"enabled": True, "cookies": True, "errors": True, "recovery": True, "remind_hours": 24,
                "summary": "off"}


def mail_options(settings):
    return {**DEFAULT_MAIL, **settings.get("mail", {})}


def write_private(path, text):
    temporary = path.with_name(path.name + ".new")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)
    temporary.replace(path)


class JsonFile:
    def __init__(self, path, initial):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.data = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else initial

    def get(self):
        with self.lock:
            return copy.deepcopy(self.data)

    def update(self, change):
        """change(data) edits in place; the result is saved."""
        with self.lock:
            data = copy.deepcopy(self.data)
            change(data)
            write_private(self.path, json.dumps(data))
            self.data = data


def settings_file(data_dir, env):
    """Settings; on first start taken over from the environment of the command-line version."""
    names = [n.strip() for n in env.get("EXCLUDE_ALBUMS", "").split(";") if n.strip()]
    settings = JsonFile(Path(data_dir) / "settings.json", {
        "immich_url": env.get("IMMICH_URL", ""),
        "immich_api_key": env.get("IMMICH_API_KEY", ""),
        "interval_minutes": 60,
        "include_new": True,
        "follow_renames": False,
        "albums": {},  # Google album key -> sync it or not
        "excluded_names": names,  # applied when an album is seen for the first time
        "smtp": dict(DEFAULT_SMTP),
    })
    settings.update(lambda data: None)
    return settings
