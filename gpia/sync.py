"""Mirror Google Photos album membership into Immich. Add-only: never uploads, deletes or renames.

Google has no official API for this, so it uses the undocumented web API with your browser cookies.
Request and response layout follow xob0t/google_photos_web_client (MIT).
"""

import base64
import collections
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import MozillaCookieJar
from pathlib import Path

GOOGLE = "https://photos.google.com"
ROTATE = "https://accounts.google.com/RotateCookies"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) gphotos-immich-albums"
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


class NotSignedIn(RuntimeError):
    """The cookies are missing or no longer accepted."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the API key to another address."""

    def redirect_request(self, *args):
        return None


class Session:
    """The signed-in cookies, as kept in cookies.txt."""

    def __init__(self, cookies_file):
        self.cookies_file = Path(cookies_file)
        self.jar = MozillaCookieJar(cookies_file)
        try:
            self.loaded = self.cookies_file.stat().st_mtime_ns
            self.jar.load(ignore_discard=True, ignore_expires=True)
        except OSError:
            raise NotSignedIn("No usable cookies.txt: upload your Google Photos cookies") from None
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.opener.addheaders = [("User-Agent", USER_AGENT)]

    def refresh(self):
        """Ask Google for fresh session cookies, as a signed-in browser does in the background.

        Without this Google stops accepting an exported session after a while. True if Google sent a new session
        cookie (..PSIDTS); it also sends minor ones on every call.
        """
        def current():
            return {(c.domain, c.name): c.value for c in self.jar if c.name.endswith("PSIDTS")}

        before = current()
        request = urllib.request.Request(ROTATE, b'[000,"-0000000000000000000"]',
                                         {"Content-Type": "application/json", "Origin": "https://accounts.google.com"})
        self.opener.open(request, timeout=60).close()
        return before != current()

    def save_cookies(self):
        """Keep the cookies Google rotated, so the session lasts longer."""
        if self.cookies_file.stat().st_mtime_ns != self.loaded:
            return  # newer cookies were uploaded meanwhile
        temporary = self.cookies_file.with_suffix(".tmp")
        self.jar.save(str(temporary), ignore_discard=True, ignore_expires=True)
        temporary.replace(self.cookies_file)


class GooglePhotos(Session):
    def __init__(self, cookies_file):
        super().__init__(cookies_file)
        page = self.opener.open(GOOGLE + "/", timeout=60).read().decode()
        self.tokens = {}
        for name in ("SNlM0e", "FdrFJe", "cfb2h", "Im6cmf"):
            found = re.search(rf'"{name}":("(?:[^"\\]|\\.)*")', page)
            if not found:
                raise NotSignedIn("Not signed in to Google Photos: export a fresh cookies.txt")
            self.tokens[name] = json.loads(found[1])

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
        self.opener = urllib.request.build_opener(NoRedirect)

    def request(self, method, path, body=None):
        request = urllib.request.Request(
            self.base + path,
            None if body is None else json.dumps(body).encode(),
            {"x-api-key": self.api_key, "Content-Type": "application/json", "User-Agent": USER_AGENT},
            method=method,
        )
        try:
            with self.opener.open(request, timeout=60) as response:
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

    def rename(self, album_id, name):
        self.request("PATCH", f"/albums/{album_id}", {"albumName": name})  # needs album.update

    def add(self, album_id, asset_ids):
        added = 0
        for start in range(0, len(asset_ids), 500):
            results = self.request("PUT", f"/albums/{album_id}/assets", {"ids": asset_ids[start : start + 500]})
            errors = {r.get("error") for r in results if not r["success"]} - {"duplicate"}
            if errors:
                raise RuntimeError(f"Immich refused some assets: {errors}")
            added += sum(1 for r in results if r["success"])
        return added


def renamable(key, title, existing, info):
    """The Immich album to rename after a Google rename, or None if that is not clearly right."""
    link = info[key].get("link")
    if not link or link["name"] == title or title in existing or existing.get(link["name"]) != link["id"]:
        return None  # nothing changed, the name is taken, or it was changed or deleted in Immich
    shared = any(
        other.get("title") == link["name"] or (other.get("link") or {}).get("id") == link["id"]
        for k, other in info.items() if k != key
    )
    return None if shared else link


def sync_once(google, immich, state, full, wanted, dry_run, info, follow_renames=False, stats=None):
    """Sync wanted albums that changed (all if full). Returns the number of failed albums.

    state maps album key to its last synced version. info collects what the web page shows per album.
    """
    albums = google.albums()
    if not albums:
        raise RuntimeError("Google returned no albums: the API probably changed")
    listed = {a["key"] for a in albums}
    for key in set(info) - listed:
        del info[key]
    for album in albums:
        info.setdefault(album["key"], {}).update(title=album["title"], count=album["count"])
    existing = immich.albums()
    stats = collections.Counter() if stats is None else stats
    failures = 0
    for album in albums:
        key, title = album["key"], album["title"]
        version = [title, album["modified"], album["count"]]
        if not title or not wanted(album):
            state.pop(key, None)  # so that switching it on again syncs it at once
            continue
        if not full and state.get(key) == version:
            continue
        try:
            link = renamable(key, title, existing, info) if follow_renames else None
            if link:
                log.info("%s%s: rename to %s", "[preview] " if dry_run else "", link["name"], title)
                if not dry_run:
                    immich.rename(link["id"], title)
                    stats["renamed"] += 1
                    info[key]["link"] = {"id": link["id"], "name": title}
                existing[title] = existing.pop(link["name"])
            stats["checked"] += 1
            items = google.items(key)
            if album["count"] and not items:
                raise RuntimeError("no items read: the API probably changed")
            checksums = list({sha1_hex(i["dedup_key"]) for i in items})
            found = immich.find(checksums)
            asset_ids = [r["assetId"] for r in found.values() if not r.get("isTrashed")]
            target = "existing album" if title in existing else "new album"
            if not asset_ids:
                target = "nothing to add"
            log.info("%s%s: %d of %d in Immich (%s)", "[preview] " if dry_run else "", title,
                     len(asset_ids), len(checksums), target)
            info[key].update(found=len(asset_ids), total=len(checksums), error=None)
            if dry_run:
                if asset_ids:
                    existing.setdefault(title, None)
                continue
            if asset_ids:
                if title not in existing:
                    existing[title] = immich.create_album(title)
                    stats["created"] += 1
                stats["added"] += immich.add(existing[title], asset_ids)
                info[key]["link"] = {"id": existing[title], "name": title}
            state[key] = version
        except Exception as error:  # one broken album must not block the others
            failures += 1
            state.pop(key, None)
            info[key]["error"] = str(error)[:200]
            log.error("%s: %s", title, error)
    return failures
