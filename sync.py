"""Mirror Google Photos album membership into Immich. Add-only: never uploads, deletes or renames.

Google has no official API for this, so it uses the undocumented web API with your browser cookies.
Request and response layout follow xob0t/google_photos_web_client (MIT).
"""

import base64
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import MozillaCookieJar
from pathlib import Path

GOOGLE = "https://photos.google.com"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) gphotos-immich-albums"
INTERVAL = 3600
FULL_EVERY = 24 * 3600
log = logging.getLogger("sync")


def get(data, *path):
    """data[a][b][c], or None if any step is missing."""
    for key in path:
        try:
            data = data[key]
        except (IndexError, KeyError, TypeError):
            return None
    return data


def parse_response(body):
    for line in body.split("\n"):
        if "wrb.fr" in line:
            inner = get(json.loads(line), 0, 2)
            if inner:
                return json.loads(inner)
    raise RuntimeError("Google returned no data: cookies expired or the API changed")


def parse_albums(data):
    albums = []
    for row in get(data, 0) or []:
        info = get(row, -1, "72930366")
        albums.append({"key": row[0], "title": get(info, 1), "count": get(info, 3), "modified": get(info, 2, 9)})
    return albums, get(data, 1)


def parse_items(data):
    return [{"dedup_key": get(row, 3)} for row in get(data, 1) or []], get(data, 2)


def sha1_hex(dedup_key):
    """Google's dedupKey is the URL-safe base64 SHA-1 of the original file, which is Immich's checksum."""
    raw = base64.urlsafe_b64decode(dedup_key + "=" * (-len(dedup_key) % 4))
    if len(raw) != 20:
        raise ValueError("dedupKey is not a SHA-1")
    return raw.hex()


class GooglePhotos:
    def __init__(self, cookies_file):
        self.cookies_file = Path(cookies_file)
        self.jar = MozillaCookieJar(cookies_file)
        self.jar.load(ignore_discard=True, ignore_expires=True)
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.opener.addheaders = [("User-Agent", USER_AGENT)]
        page = self.opener.open(GOOGLE + "/", timeout=60).read().decode()
        self.tokens = {}
        for name in ("SNlM0e", "FdrFJe", "cfb2h", "Im6cmf"):
            found = re.search(rf'"{name}":("(?:[^"\\]|\\.)*")', page)
            if not found:
                raise RuntimeError("Not signed in to Google Photos: export a fresh cookies.txt")
            self.tokens[name] = json.loads(found[1])

    def save_cookies(self):
        """Keep the cookies Google rotated, so the session lasts longer."""
        temporary = self.cookies_file.with_suffix(".tmp")
        self.jar.save(str(temporary), ignore_discard=True, ignore_expires=True)
        temporary.replace(self.cookies_file)

    def call(self, rpcid, args):
        query = urllib.parse.urlencode(
            {"rpcids": rpcid, "source-path": "/", "f.sid": self.tokens["FdrFJe"], "bl": self.tokens["cfb2h"], "rt": "c"}
        )
        request = [[[rpcid, json.dumps(args, separators=(",", ":")), None, "generic"]]]
        body = urllib.parse.urlencode({"f.req": json.dumps(request, separators=(",", ":")), "at": self.tokens["SNlM0e"]})
        url = f"{GOOGLE}{self.tokens['Im6cmf']}/data/batchexecute?{query}"
        return parse_response(self.opener.open(url, body.encode(), timeout=60).read().decode())

    def albums(self):
        albums, page = [], None
        while True:
            more, page = parse_albums(self.call("Z5xsfc", [page, None, None, None, 1, None, None, 100, [2], 5]))
            albums += more
            if not page:
                return albums

    def items(self, album_key):
        items, page = [], None
        while True:
            more, page = parse_items(self.call("snAcKc", [album_key, page, None, None]))
            items += more
            if not page:
                return items


class Immich:
    def __init__(self, url, api_key):
        self.base = url.rstrip("/") + "/api"
        self.api_key = api_key

    def request(self, method, path, body=None):
        request = urllib.request.Request(
            self.base + path,
            None if body is None else json.dumps(body).encode(),
            {"x-api-key": self.api_key, "Content-Type": "application/json", "User-Agent": USER_AGENT},
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")[:200]
            raise RuntimeError(f"Immich {method} {path}: HTTP {error.code} {detail}") from None

    def albums(self):
        """Own albums by name. Immich lists newest first, so the oldest of equal names wins."""
        return {a["albumName"]: a["id"] for a in self.request("GET", "/albums?isOwned=true")}

    def find(self, checksums):
        found = {}
        for start in range(0, len(checksums), 1000):
            assets = [{"id": c, "checksum": c} for c in checksums[start : start + 1000]]
            for result in self.request("POST", "/assets/bulk-upload-check", {"assets": assets})["results"]:
                if result.get("assetId"):
                    found[result["id"]] = result
        return found

    def create_album(self, name):
        return self.request("POST", "/albums", {"albumName": name})["id"]

    def add(self, album_id, asset_ids):
        for start in range(0, len(asset_ids), 500):
            results = self.request("PUT", f"/albums/{album_id}/assets", {"ids": asset_ids[start : start + 500]})
            errors = {r.get("error") for r in results if not r["success"]} - {"duplicate"}
            if errors:
                raise RuntimeError(f"Immich refused some assets: {errors}")


def sync_once(google, immich, state, full, exclude, dry_run):
    """Sync changed albums (all if full). state maps album key to its last synced version. Returns failures."""
    albums = google.albums()
    if not albums:
        raise RuntimeError("Google returned no albums: the API probably changed")
    existing = immich.albums()
    failures = 0
    for album in albums:
        title, version = album["title"], [album["modified"], album["count"]]
        if not title or title in exclude or (not full and state.get(album["key"]) == version):
            continue
        try:
            items = google.items(album["key"])
            if album["count"] and not items:
                raise RuntimeError("no items read: the API probably changed")
            checksums = list({sha1_hex(i["dedup_key"]) for i in items})
            found = immich.find(checksums)
            asset_ids = [r["assetId"] for r in found.values() if not r.get("isTrashed")]
            target = "existing album" if title in existing else "new album"
            if not asset_ids:
                target = "nothing to add"
            log.info("%s: %d of %d in Immich (%s)", title, len(asset_ids), len(checksums), target)
            if dry_run:
                if asset_ids:
                    existing.setdefault(title, None)
                continue
            if asset_ids:
                if title not in existing:
                    existing[title] = immich.create_album(title)
                immich.add(existing[title], asset_ids)
            state[album["key"]] = version
        except Exception as error:  # one broken album must not block the others
            failures += 1
            state.pop(album["key"], None)
            log.error("%s: %s", title, error)
    return failures


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.umask(0o077)
    data = Path(os.environ.get("DATA_DIR", "/data"))
    immich = Immich(os.environ["IMMICH_URL"], os.environ["IMMICH_API_KEY"])
    exclude = {name.strip() for name in os.environ.get("EXCLUDE_ALBUMS", "").split(";") if name.strip()}
    dry_run = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")
    heartbeat = os.environ.get("HEARTBEAT_URL")
    state_file = data / "state.json"

    while True:
        ok = False
        try:
            saved = json.loads(state_file.read_text()) if state_file.exists() else {}
            state = saved.get("albums", {})
            last_full = saved.get("last_full", 0)
            started = time.time()
            full = dry_run or started - last_full >= FULL_EVERY
            google = GooglePhotos(str(data / "cookies.txt"))
            failures = sync_once(google, immich, state, full, exclude, dry_run)
            google.save_cookies()
            if not dry_run:
                temporary = state_file.with_suffix(".new")
                temporary.write_text(json.dumps({"last_full": started if full else last_full, "albums": state}))
                temporary.replace(state_file)
            ok = failures == 0
            log.info("%s run done, %d failed albums", "Full" if full else "Incremental", failures)
        except Exception as error:
            log.error("Run failed: %s", error)
        if dry_run:
            sys.exit(0 if ok else 1)
        if ok and heartbeat:
            try:
                urllib.request.urlopen(heartbeat, timeout=30).close()
            except (OSError, ValueError):
                log.warning("Heartbeat failed")  # no details: the URL holds a token
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
