"""The single login of the web page. It can be created once; deleting account.json starts over."""

import hashlib
import hmac
import json
import secrets
import threading
from pathlib import Path

from . import store

MIN_PASSWORD = 12


def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


class Account:
    def __init__(self, data_dir):
        self.path = Path(data_dir) / "account.json"
        self.lock = threading.Lock()

    def exists(self):
        return self.path.exists()

    def _save(self, username, password):
        salt = secrets.token_hex(16)
        store.write_private(self.path, json.dumps(
            {"username": username, "salt": salt, "hash": digest(password, salt)}))

    def create(self, username, password):
        """False if there already is an account."""
        with self.lock:
            if self.exists():
                return False
            self._save(username, password)
            return True

    def change(self, username, password):
        with self.lock:
            self._save(username, password)

    def username(self):
        return json.loads(self.path.read_text(encoding="utf-8"))["username"]

    def verify(self, username, password):
        if not self.exists():
            return False
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        # both are always checked, so timing does not tell which one was wrong
        right_password = hmac.compare_digest(digest(password, saved["salt"]), saved["hash"])
        right_name = hmac.compare_digest(username.encode(), saved["username"].encode())
        return right_password and right_name
