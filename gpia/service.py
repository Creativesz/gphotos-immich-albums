"""Runs the sync on a schedule in one worker thread, so two runs never overlap."""

import collections
import logging
import threading
import time
import urllib.request
from pathlib import Path

from . import notify, store, sync

FULL_EVERY = 24 * 3600
REMIND_EVERY = 24 * 3600
KEEP_HISTORY = 90 * 24 * 3600
log = logging.getLogger("sync")


class Messages(logging.Handler):
    """The most recent log lines, for the web page."""

    def __init__(self):
        super().__init__(logging.INFO)
        self.lines = collections.deque(maxlen=300)

    def emit(self, record):
        self.lines.append({"time": record.created, "level": record.levelname, "text": record.getMessage()})


class Runner:
    def __init__(self, data_dir, env, google=sync.GooglePhotos, immich=sync.Immich, send=notify.send_mail,
                 clock=time.time):
        self.data_dir = Path(data_dir)
        self.settings = store.settings_file(self.data_dir, env)
        self.state = store.JsonFile(self.data_dir / "state.json", {})
        # shortcut: one file rewritten per run (about 1-2 MB at the shortest interval), use SQLite beyond that
        self.history = store.JsonFile(self.data_dir / "history.json", {"runs": []})
        self.google, self.immich, self.send, self.clock = google, immich, send, clock
        self.heartbeat = env.get("HEARTBEAT_URL")
        self.messages = Messages()
        log.addHandler(self.messages)
        log.setLevel(logging.INFO)
        self.cookies_file = self.data_dir / "cookies.txt"
        self.running = None  # "sync" or "preview" while busy
        self.next_run = 0.0
        self.requested = set()
        self.wake = threading.Event()
        self.stopped = False

    def configured(self):
        settings = self.settings.get()
        return bool(not settings.get("setup_pending") and settings["immich_url"] and settings["immich_api_key"]
                    and self.cookies_file.exists())

    def request(self, kind):
        """Ask the worker for a "sync" (all albums) or a "preview" as soon as it is free."""
        self.requested.add(kind)
        self.wake.set()

    def stop(self):
        self.stopped = True
        self.wake.set()

    def loop(self):
        while not self.stopped:
            self.wake.clear()
            if self.configured():
                if "preview" in self.requested:
                    self.requested.discard("preview")
                    self.safely(preview=True)
                    continue
                forced = "sync" in self.requested
                if forced or self.clock() >= self.next_run:
                    self.requested.discard("sync")
                    self.safely(full=forced)
                    self.next_run = self.clock() + self.settings.get()["interval_minutes"] * 60
                    continue
                self.wake.wait(max(1, self.next_run - self.clock()))
            else:
                self.wake.wait(30)

    def safely(self, **kind):
        try:
            self.run(**kind)
        except Exception:  # the worker thread must survive, e.g. a full disk
            log.exception("Run crashed")
        finally:
            self.running = None

    def run(self, full=False, preview=False):
        self.running = "preview" if preview else "sync"
        started = self.clock()
        settings = self.settings.get()
        state = self.state.get()
        if state.get("immich_url", settings["immich_url"]) != settings["immich_url"]:
            state = {}  # another server: nothing there is synced yet
        info = state.setdefault("info", {})
        versions = state.setdefault("albums", {})
        full = full or preview or not info or started - state.get("last_full", 0) >= FULL_EVERY
        error, signed_out, failures = None, False, 0
        stats = collections.Counter()
        try:
            google = self.google(str(self.cookies_file))
            failures = sync.sync_once(google, self.immich(settings["immich_url"], settings["immich_api_key"]),
                                      dict(versions) if preview else versions, full, self.choose, preview, info,
                                      settings.get("follow_renames", False), stats)
            google.save_cookies()
            if failures:
                error = f"{failures} album(s) failed, see the messages"
            elif full and not preview:
                state["last_full"] = started
        except Exception as problem:
            error, signed_out = str(problem), isinstance(problem, sync.NotSignedIn)
            log.error("Run failed: %s", problem)
        else:
            log.info("%s done, %d failed albums", "Preview" if preview else "Full run" if full else "Run", failures)
        state["immich_url"] = settings["immich_url"]
        if not preview:
            state["last_run"] = {"time": started, "ok": error is None, "error": error, "signed_out": signed_out}
            self.record(started, error, failures, stats)
            self.report(state, settings["smtp"])
        self.state.update(lambda data: (data.clear(), data.update(state)))
        self.running = None

    def record(self, started, error, failures, stats):
        entry = {"time": started, "duration": round(self.clock() - started, 1), "ok": error is None, "error": error,
                 "failed": failures, **{k: stats[k] for k in ("checked", "added", "created", "renamed")}}
        self.history.update(lambda data: data.update(
            runs=[r for r in data["runs"] if r["time"] > started - KEEP_HISTORY] + [entry]))

    def choose(self, album):
        """Whether to sync an album; remembers the choice the first time it is seen."""
        key = album["key"]

        def remember(data):
            data["albums"].setdefault(key, data["include_new"] and album["title"] not in data["excluded_names"])

        if key not in self.settings.get()["albums"]:
            self.settings.update(remember)
        return self.settings.get()["albums"][key]

    def report(self, state, smtp):
        """Mail when syncing breaks (and daily until fixed), and once when it works again."""
        run = state["last_run"]
        alert = state.setdefault("alert", {"failed_runs": 0, "mailed": 0})
        if run["ok"]:
            if alert["mailed"]:
                self.mail(smtp, "Google Photos sync works again", "The last run succeeded.")
            alert.update(failed_runs=0, mailed=0)
            self.beat()
            return
        alert["failed_runs"] += 1
        urgent = run["signed_out"] or alert["failed_runs"] >= 2
        if urgent and self.clock() - alert["mailed"] >= REMIND_EVERY:
            advice = "Upload new cookies on the Settings page." if run["signed_out"] else "See the Status page."
            if self.mail(smtp, "Google Photos sync is not working", f"{run['error']}\n\n{advice}"):
                alert["mailed"] = self.clock()

    def mail(self, smtp, subject, body):
        if not (smtp["host"] and smtp["recipient"]):
            return False
        try:
            self.send(smtp, subject, body)
            return True
        except Exception as problem:
            log.warning("Could not send mail: %s", problem)
            return False

    def beat(self):
        if self.heartbeat:
            try:
                urllib.request.urlopen(self.heartbeat, timeout=30).close()
            except (OSError, ValueError):
                log.warning("Heartbeat failed")  # no details: the URL holds a token
