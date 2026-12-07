import base64
import hashlib
import json
import unittest

from gpia import sync


def key(name):
    return base64.urlsafe_b64encode(hashlib.sha1(name.encode()).digest()).decode().rstrip("=")


def sha(name):
    return hashlib.sha1(name.encode()).hexdigest()


class FakeGoogle:
    def __init__(self, albums, contents):
        self._albums, self.contents, self.read = albums, contents, []

    def albums(self):
        return self._albums

    def items(self, album_key):
        self.read.append(album_key)
        value = self.contents[album_key]
        if isinstance(value, Exception):
            raise value
        return [{"dedup_key": key(name)} for name in value]


class FakeImmich:
    def __init__(self, files, albums=None, trashed=()):
        self.files, self._albums, self.trashed = files, dict(albums or {}), trashed
        self.created, self.added, self.renamed = [], {}, []

    def albums(self):
        return dict(self._albums)

    def find(self, checksums):
        known = {sha(n): n for n in self.files}
        return {c: {"assetId": known[c], "isTrashed": known[c] in self.trashed} for c in checksums if c in known}

    def create_album(self, name):
        self.created.append(name)
        self._albums[name] = "id-" + name
        return "id-" + name

    def rename(self, album_id, name):
        self.renamed.append((album_id, name))
        self._albums = {(name if i == album_id else n): i for n, i in self._albums.items()}

    def add(self, album_id, asset_ids):
        self.added.setdefault(album_id, []).extend(asset_ids)
        return len(asset_ids)


def album(album_key, title, count, modified=1):
    return {"key": album_key, "title": title, "count": count, "modified": modified}


def run(google, immich, state=None, full=False, exclude=(), dry_run=False):
    return sync.sync_once(google, immich, {} if state is None else state, full,
                          lambda a: a["title"] not in exclude, dry_run, {})


class SyncTest(unittest.TestCase):
    def test_creates_album_and_adds_only_known_assets(self):
        immich = FakeImmich(["a"])
        self.assertEqual(run(FakeGoogle([album("k", "Trip", 2)], {"k": ["a", "b"]}), immich), 0)
        self.assertEqual((immich.created, immich.added), (["Trip"], {"id-Trip": ["a"]}))

    def test_reuses_existing_and_merges_equal_names(self):
        immich = FakeImmich(["a", "b"], {"Trip": "old"})
        run(FakeGoogle([album("1", "Trip", 1), album("2", "Trip", 1)], {"1": ["a"], "2": ["b"]}), immich)
        self.assertEqual((immich.created, immich.added), ([], {"old": ["a", "b"]}))

    def test_no_empty_album_and_trashed_not_added(self):
        immich = FakeImmich(["a"], trashed=["a"])
        run(FakeGoogle([album("k", "Trip", 2)], {"k": ["a", "b"]}), immich)
        self.assertEqual((immich.created, immich.added), ([], {}))

    def test_skips_excluded_and_untitled(self):
        google = FakeGoogle([album("1", "Skip", 1), album("2", None, 1)], {})
        run(google, FakeImmich([]), exclude=["Skip"])
        self.assertEqual(google.read, [])

    def test_only_changed_albums_unless_full(self):
        google = FakeGoogle([album("k", "Trip", 1)], {"k": ["a"]})
        state = {}
        for full in (False, False, True):
            run(google, FakeImmich(["a"]), state, full)
        self.assertEqual(google.read, ["k", "k"])

    def test_dry_run_writes_nothing(self):
        immich, state = FakeImmich(["a"]), {}
        run(FakeGoogle([album("k", "Trip", 1)], {"k": ["a"]}), immich, state, dry_run=True)
        self.assertEqual((immich.created, immich.added, state), ([], {}, {}))

    def test_failed_album_does_not_stop_others_and_is_retried(self):
        google = FakeGoogle([album("1", "Bad", 1), album("2", "Good", 1)], {"1": OSError("boom"), "2": ["a"]})
        immich, state = FakeImmich(["a"]), {}
        self.assertEqual(run(google, immich, state), 1)
        self.assertEqual((immich.created, list(state)), (["Good"], ["2"]))

    def test_unreadable_google_data_is_an_error(self):
        self.assertEqual(run(FakeGoogle([album("k", "Trip", 5)], {"k": []}), FakeImmich([])), 1)
        with self.assertRaises(RuntimeError):
            run(FakeGoogle([], {}), FakeImmich([]))


class RenameTest(unittest.TestCase):
    def setUp(self):
        self.immich, self.state, self.info = FakeImmich(["a", "b"]), {}, {}

    def sync(self, titles, follow=True, dry_run=False):
        albums = [album(k, t, 1) for k, t in titles.items()]
        google = FakeGoogle(albums, {"1": ["a"], "2": ["b"]})
        return sync.sync_once(google, self.immich, self.state, False, lambda a: True, dry_run, self.info, follow)

    def test_renames_the_linked_album(self):
        self.sync({"1": "Old"})
        self.sync({"1": "New"})
        self.assertEqual((self.immich.renamed, self.immich.created), ([("id-Old", "New")], ["Old"]))
        self.sync({"1": "Newer"})
        self.assertEqual(self.immich.renamed[-1], ("id-Old", "Newer"))

    def test_off_creates_a_new_album(self):
        self.sync({"1": "Old"}, follow=False)
        self.sync({"1": "New"}, follow=False)
        self.assertEqual((self.immich.renamed, self.immich.created), ([], ["Old", "New"]))

    def test_never_renames_a_shared_or_taken_name(self):
        self.sync({"1": "Same", "2": "Same"})
        self.sync({"1": "Other", "2": "Same"})  # "2" still uses it
        self.sync({"1": "Other", "2": "Other"})  # the new name is already taken
        self.assertEqual(self.immich.renamed, [])

    def test_leaves_an_album_renamed_in_immich(self):
        self.sync({"1": "Old"})
        self.immich.rename("id-Old", "Mine")
        self.immich.renamed.clear()
        self.sync({"1": "New"})
        self.assertEqual((self.immich.renamed, self.immich.created), ([], ["Old", "New"]))

    def test_preview_does_not_rename(self):
        self.sync({"1": "Old"})
        self.sync({"1": "New"}, dry_run=True)
        self.assertEqual((self.immich.renamed, self.info["1"]["link"]["name"]), ([], "Old"))

    def test_refused_rename_is_retried_without_creating_a_copy(self):
        self.sync({"1": "Old"})
        rename, self.immich.rename = self.immich.rename, lambda *a: (_ for _ in ()).throw(RuntimeError("403"))
        self.assertEqual(self.sync({"1": "New"}), 1)
        self.immich.rename = rename
        self.sync({"1": "New"})
        self.assertEqual((self.immich.renamed, self.immich.created), ([("id-Old", "New")], ["Old"]))


class ParseTest(unittest.TestCase):
    def test_parsers(self):
        row = ["k", None, {"72930366": [None, "Trip", [0, 0, 0, 0, 0, 0, 0, 0, 0, 7], 2]}]
        self.assertEqual(sync.parse_albums([[row], "next"]), ([album("k", "Trip", 2, 7)], "next"))
        self.assertEqual(sync.parse_items([None, [["m", [], 1, key("a")]], None]), ([{"dedup_key": key("a")}], None))
        self.assertEqual(sync.sha1_hex(key("a")), sha("a"))
        line = json.dumps([["wrb.fr", "x", json.dumps([1])]])
        self.assertEqual(sync.parse_response(")]}'\n\n12\n" + line), [1])


if __name__ == "__main__":
    unittest.main()
