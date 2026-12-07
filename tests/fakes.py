"""Stand-ins for Google Photos and Immich, used by the tests and the demo."""

import base64
import hashlib

from gpia import sync


def key(name):
    return base64.urlsafe_b64encode(hashlib.sha1(name.encode()).digest()).decode().rstrip("=")


class Google:
    """One class per scenario: Google.albums_data = {title: [file names]}."""

    albums_data = {"Trip": ["a", "b"], "Profile pictures": ["c"]}
    signed_in = True

    def __init__(self, cookies_file):
        if not self.signed_in:
            raise sync.NotSignedIn("Not signed in to Google Photos: export a fresh cookies.txt")

    def albums(self):
        return [{"key": "k-" + t, "title": t, "count": len(f), "modified": 1} for t, f in self.albums_data.items()]

    def items(self, album_key):
        return [{"dedup_key": key(n)} for n in self.albums_data[album_key[2:]]]

    def save_cookies(self):
        pass


class Session:
    """Stands in for the background refresh of the Google session."""

    refreshes = 0
    broken = False

    def __init__(self, cookies_file):
        pass

    def refresh(self):
        if self.broken:
            raise OSError("HTTP Error 401: Unauthorized")
        Session.refreshes += 1
        return True

    def save_cookies(self):
        pass


class Immich:
    created = []

    def __init__(self, url, api_key):
        pass

    def albums(self):
        return {}

    def find(self, checksums):
        known = {hashlib.sha1(n.encode()).hexdigest(): n for n in "ac"}
        return {c: {"assetId": known[c]} for c in checksums if c in known}

    def create_album(self, name):
        self.created.append(name)
        return name

    def rename(self, album_id, name):
        pass

    def add(self, album_id, asset_ids):
        return len(asset_ids)

    def request(self, method, path, body=None):
        if path == "/assets/bulk-upload-check" and not body["assets"]:
            raise RuntimeError("HTTP 500 Failed to check bulk upload")  # what Immich 3.4.2 does
        return {}
