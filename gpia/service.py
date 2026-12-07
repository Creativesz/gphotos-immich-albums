"""Runs the sync on a schedule in one worker thread, so two runs never overlap."""

import collections
import logging
import threading
import time
import urllib.request
from pathlib import Path

from . import notify, store, sync

FULL_EVERY = 24 * 3600
SUMMARY_EVERY = {"daily": 24 * 3600, "weekly": 7 * 24 * 3600}
KEEP_HISTORY = 90 * 24 * 3600
REFRESH_EVERY = 9 * 60  # Google refuses more than about one refresh a minute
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
                 clock=time.time, session=sync.Session):
        self.data_dir = Path(data_dir)
        self.settings = store.settings_file(self.data_dir, env)
        self.state = store.JsonFile(self.data_dir / "state.json", {})
        # shortcut: one file rewritten per run (about 1-2 MB at the shortest interval), use SQLite beyond that
        self.history = store.JsonFile(self.data_dir / "history.json", {"runs": []})
        self.google, self.immich, self.send, self.clock = google, immich, send, clock
        self.session, self.next_refresh = session, 0.0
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
                self.keep_alive()
                self.wake.wait(max(1, min(self.next_run, self.next_refresh) - self.clock()))
            else:
                self.wake.wait(30)

    def keep_alive(self):
        """Refresh the Google session between runs. Same thread as the runs, so the files do not clash."""
        if self.clock() < self.next_refresh:
            return
        self.next_refresh = self.clock() + REFRESH_EVERY
        state = self.state.get()
        if state.get("last_run", {}).get("signed_out"):
            return  # nothing left to keep alive until new cookies are uploaded
        previous = state.get("refresh", {})
        before, renewed = previous.get("ok"), previous.get("renewed")
        try:
            session = self.session(str(self.cookies_file))
            new_cookie = session.refresh()
            session.save_cookies()
            ok = True
            if new_cookie:
                renewed = self.clock()
                log.info("Google sent a new session cookie")
        except Exception as problem:  # the next run tells whether the session still works
            ok = False
            if before is not False:
                log.warning("Could not refresh the Google session: %s", problem)
        try:
            self.state.update(lambda data: data.update(
                refresh={"time": self.clock(), "ok": ok, "renewed": renewed}))
        except OSError as problem:  # the worker thread must survive a full disk
            log.warning("Could not save the state: %s", problem)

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
            if signed_out:
                state.setdefault("signed_out_since", started)
            elif error is None:
                state.pop("signed_out_since", None)
            self.record(started, error, failures, stats)
            self.report(state, settings["smtp"], store.mail_options(settings))
            self.summarise(state, settings["smtp"], store.mail_options(settings))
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

    def report(self, state, smtp, options):
        """Mail about a broken sync (repeated as chosen) and once when it works again."""
        run = state["last_run"]
        alert = state.setdefault("alert", {"failed_runs": 0, "mailed": 0})
        if run["ok"]:
            if alert["mailed"] and options["enabled"] and options["recovery"]:
                self.mail(smtp, "Google Photos sync works again", "The last run succeeded.")
            alert.update(failed_runs=0, mailed=0, kind=None)
            self.beat()
            return
        alert["failed_runs"] += 1
        kind = "cookies" if run["signed_out"] else "errors"
        # other errors are often temporary, so those wait for a second failed run
        if not (options["enabled"] and options[kind]) or (kind == "errors" and alert["failed_runs"] < 2):
            return
        repeat = options["remind_hours"] * 3600
        new_problem = not alert["mailed"] or alert.get("kind", kind) != kind
        if new_problem or (repeat and self.clock() - alert["mailed"] >= repeat):
            advice = "Upload new cookies on the Settings page." if run["signed_out"] else "See the Status page."
            if self.mail(smtp, "Google Photos sync is not working", f"{run['error']}\n\n{advice}"):
                alert.update(mailed=self.clock(), kind=kind)

    def summarise(self, state, smtp, options):
        """A daily or weekly overview, sent by the first run after the period ends."""
        period = SUMMARY_EVERY.get(options["summary"])
        if not (options["enabled"] and period):
            state.pop("summary_since", None)
            return
        since = state.setdefault("summary_since", state["last_run"]["time"])
        if self.clock() - since < period:
            return
        runs = [r for r in self.history.get()["runs"] if r["time"] >= since]
        total = {k: sum(r[k] for r in runs) for k in ("added", "created", "renamed")}
        body = (f"Runs: {len(runs)}, of which failed: {sum(not r['ok'] for r in runs)}\n"
                f"Photos added to albums: {total['added']}\n"
                f"Albums created: {total['created']}\n"
                f"Albums renamed: {total['renamed']}")
        if self.mail(smtp, "Google Photos sync summary", body):
            state["summary_since"] = self.clock()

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
