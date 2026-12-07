"""JSON API and the built web app. Secrets can be written here but never read back."""

import contextlib
import secrets
import tempfile
import threading
import time
from http.cookiejar import MozillaCookieJar
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import account as accounts
from . import store

SESSION = "gpia_session"
SESSION_SECONDS = 30 * 24 * 3600
LOGIN_WINDOW, LOGIN_TRIES, LOGIN_TOTAL = 15 * 60, 5, 50
MAX_BODY = 1_000_000


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Body):
    username: str = Field(max_length=64)
    password: str = Field(max_length=200)


class NewAccount(Body):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=accounts.MIN_PASSWORD, max_length=200)


class AccountChange(Body):
    current_password: str = Field(max_length=200)
    username: str = Field(min_length=1, max_length=64)
    password: str = Field("", max_length=200)  # empty keeps the current one


class ImmichSettings(Body):
    url: str = Field(max_length=500)
    # empty keeps the stored key; printable only, so it can never end up in a header error message
    api_key: str = Field("", max_length=500, pattern=r"^[!-~]*$")


class ScheduleSettings(Body):
    interval_minutes: Literal[15, 60, 360, 720, 1440]
    include_new: bool
    follow_renames: bool = False


class SmtpSettings(Body):
    host: str = Field(max_length=200)
    port: int = Field(ge=1, le=65535)
    security: Literal["starttls", "ssl", "none"]
    username: str = Field(max_length=200)
    password: str = Field("", max_length=500)  # empty keeps the stored password
    sender: str = Field(max_length=200)
    recipient: str = Field(max_length=200)


class MailOptions(Body):
    enabled: bool
    cookies: bool
    errors: bool
    recovery: bool
    remind_hours: Literal[0, 6, 24, 72, 168]
    summary: Literal["off", "daily", "weekly"]


class AlbumChoice(Body):
    keys: list[str] = Field(max_length=5000)
    enabled: bool


class Cookies(Body):
    content: str = Field(max_length=500_000)


class Run(Body):
    kind: Literal["sync", "preview"]


def google_cookies_only(content, directory):
    """The cookies.txt text reduced to Google cookies, as a temporary file."""
    handle = tempfile.NamedTemporaryFile("w", delete=False, dir=directory, suffix=".upload", encoding="utf-8")
    with handle:
        handle.write(content)
    path = Path(handle.name)
    try:
        jar = MozillaCookieJar(str(path))
        jar.load(ignore_discard=True, ignore_expires=True)
        for cookie in list(jar):
            domain = cookie.domain.lstrip(".")
            if domain != "google.com" and not domain.endswith(".google.com"):
                jar.clear(cookie.domain, cookie.path, cookie.name)
        if not len(jar):
            raise ValueError("no Google cookies")
        jar.save(ignore_discard=True, ignore_expires=True)
    except Exception:
        path.unlink(missing_ok=True)
        raise HTTPException(400, "This is not a cookies.txt (Netscape format) with Google cookies") from None
    return path


def create_app(runner, account, static=None, worker=True):
    sessions = {}  # token -> expiry
    failures = {}  # client address -> times of wrong passwords
    lock = threading.Lock()

    @contextlib.asynccontextmanager
    async def lifespan(app):
        thread = threading.Thread(target=runner.loop, daemon=True)
        if worker:
            thread.start()
        yield
        runner.stop()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request, call_next):
        # Other sites cannot send this header without a CORS permission, which is never given.
        if request.method not in ("GET", "HEAD") and request.headers.get("x-gpia") != "1":
            return JSONResponse({"detail": "Missing request header"}, 403)
        # The body is read before the login check, so its size is limited here.
        if "transfer-encoding" in request.headers:
            return JSONResponse({"detail": "Content-Length required"}, 411)
        size = request.headers.get("content-length", "0")
        if not size.isdigit() or int(size) > MAX_BODY:
            return JSONResponse({"detail": "Request too large"}, 413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        return JSONResponse({"detail": "Invalid input"}, 422)  # never echo what was sent

    def has_session(request):
        return sessions.get(request.cookies.get(SESSION), 0) >= time.time()

    def signed_in(request: Request):
        if not has_session(request):
            raise HTTPException(401, "Sign in first")

    def check_password(request, username, password, message):
        """Verifies with a limit on wrong guesses."""
        client = request.client.host if request.client else "?"
        now = time.time()
        with lock:
            for address, times in list(failures.items()):
                failures[address] = [t for t in times if now - t < LOGIN_WINDOW]
                if not failures[address]:
                    del failures[address]
            recent = failures.get(client, [])
            # The total also holds when a proxy lets clients choose their own address.
            if len(recent) >= LOGIN_TRIES or sum(map(len, failures.values())) >= LOGIN_TOTAL:
                raise HTTPException(429, "Too many attempts, wait a quarter of an hour")
            if not account.verify(username, password):
                failures[client] = recent + [now]
                raise HTTPException(401 if message == "Wrong user name or password" else 400, message)
            failures.pop(client, None)

    def start_session(request, response):
        token = secrets.token_urlsafe(32)
        sessions[token] = time.time() + SESSION_SECONDS
        response.set_cookie(SESSION, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")

    @app.get("/api/session")
    def session(request: Request):
        return {"needs_setup": not account.exists(), "signed_in": has_session(request)}

    @app.post("/api/setup")
    def setup(body: NewAccount, request: Request, response: Response):
        if not account.create(body.username, body.password):
            raise HTTPException(409, "The setup has already been done, sign in instead")
        runner.settings.update(lambda s: s.update(setup_pending=True))
        start_session(request, response)
        return {}

    @app.post("/api/login")
    def login(body: Login, request: Request, response: Response):
        check_password(request, body.username, body.password, "Wrong user name or password")
        start_session(request, response)
        return {}

    api = APIRouter(prefix="/api", dependencies=[Depends(signed_in)])

    @api.post("/logout")
    def logout(request: Request, response: Response):
        sessions.pop(request.cookies.get(SESSION), None)
        response.delete_cookie(SESSION)
        return {}

    @api.post("/setup/finish")
    def finish_setup():
        runner.settings.update(lambda s: s.update(setup_pending=False))
        runner.request("sync")
        return {}

    @api.put("/account")
    def change_account(body: AccountChange, request: Request, response: Response):
        if body.password and len(body.password) < accounts.MIN_PASSWORD:
            raise HTTPException(400, f"Use at least {accounts.MIN_PASSWORD} characters")
        check_password(request, account.username(), body.current_password, "The current password is wrong")
        account.change(body.username, body.password or body.current_password)
        sessions.clear()  # everyone else has to sign in again
        start_session(request, response)
        return {}

    @api.get("/history")
    def history():
        return runner.history.get()["runs"]

    @api.get("/status")
    def status():
        state = runner.state.get()
        return {
            "configured": runner.configured(),
            "setup_pending": bool(runner.settings.get().get("setup_pending")),
            "running": runner.running,
            "last_run": state.get("last_run"),
            "next_run": runner.next_run or None,
            "messages": list(runner.messages.lines)[::-1],
            "session": {"uploaded": runner.settings.get().get("cookies_uploaded"),
                        "refresh": state.get("refresh"), "signed_out_since": state.get("signed_out_since")},
        }

    @api.post("/run")
    def run(body: Run):
        if not runner.configured():
            raise HTTPException(409, "Finish the settings first")
        runner.request(body.kind)
        return {}

    @api.get("/albums")
    def albums():
        settings = runner.settings.get()
        listed = runner.state.get().get("info", {})
        return [
            {"key": key, "title": a["title"], "count": a.get("count"), "found": a.get("found"),
             "total": a.get("total"), "error": a.get("error"),
             "enabled": settings["albums"].get(
                 key, settings["include_new"] and a["title"] not in settings["excluded_names"])}
            for key, a in listed.items() if a["title"]
        ]

    @api.put("/albums")
    def choose(body: AlbumChoice):
        listed = runner.state.get().get("info", {})
        runner.settings.update(lambda s: s["albums"].update({k: body.enabled for k in body.keys if k in listed}))
        return {}

    @api.get("/settings")
    def read_settings():
        settings = runner.settings.get()
        smtp = settings["smtp"]
        return {
            "immich_url": settings["immich_url"],
            "has_api_key": bool(settings["immich_api_key"]),
            "interval_minutes": settings["interval_minutes"],
            "include_new": settings["include_new"],
            "follow_renames": settings.get("follow_renames", False),
            "smtp": {k: v for k, v in smtp.items() if k != "password"} | {"has_password": bool(smtp["password"])},
            "mail": store.mail_options(settings),
            "has_cookies": runner.cookies_file.exists(),
            "username": account.username(),
        }

    def immich_from(body):
        url = body.url.strip().rstrip("/")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc or "@" in parts.netloc or parts.query or parts.fragment:
            raise HTTPException(400, "Use a plain address such as http://127.0.0.1:2283")
        settings = runner.settings.get()
        if not body.api_key and (url != settings["immich_url"].rstrip("/") or not settings["immich_api_key"]):
            raise HTTPException(400, "Enter the API key for this address")
        return url, body.api_key.strip() or settings["immich_api_key"]

    @api.post("/settings/immich/test")
    def test_immich(body: ImmichSettings):
        url, key = immich_from(body)
        try:
            immich = runner.immich(url, key)
            immich.albums()  # needs album.read
            immich.find(["0" * 40])  # needs asset.upload; Immich answers HTTP 500 to an empty list
        except Exception as error:
            raise HTTPException(400, str(error)[:300]) from None
        return {}

    @api.put("/settings/immich")
    def save_immich(body: ImmichSettings):
        url, key = immich_from(body)
        runner.settings.update(lambda s: s.update(immich_url=url, immich_api_key=key))
        runner.request("sync")
        return {}

    @api.put("/settings/schedule")
    def save_schedule(body: ScheduleSettings):
        runner.settings.update(lambda s: s.update(body.model_dump()))
        if body.follow_renames:
            runner.request("sync")  # record which Immich album belongs to which Google album
        runner.next_run = min(runner.next_run, time.time() + body.interval_minutes * 60)
        runner.wake.set()
        return {}

    def smtp_from(body):
        stored = runner.settings.get()["smtp"]
        smtp = body.model_dump()
        if not body.password and stored["password"]:
            if any(smtp[k] != stored[k] for k in ("host", "port", "security", "username")):
                raise HTTPException(400, "Enter the password again for this mail server")
            smtp["password"] = stored["password"]
        return smtp

    @api.put("/settings/smtp")
    def save_smtp(body: SmtpSettings):
        smtp = smtp_from(body) if body.host else dict(store.DEFAULT_SMTP)
        runner.settings.update(lambda s: s.update(smtp=smtp))
        return {}

    @api.put("/settings/mail")
    def save_mail(body: MailOptions):
        runner.settings.update(lambda s: s.update(mail=body.model_dump()))
        return {}

    @api.post("/settings/smtp/test")
    def test_smtp(body: SmtpSettings):
        smtp = smtp_from(body)
        try:
            runner.send(smtp, "Test from GPhotos Immich Albums", "Mail notifications work.")
        except Exception as error:
            raise HTTPException(400, f"Sending failed: {str(error)[:200]}") from None
        return {}

    @api.post("/cookies")
    def upload_cookies(body: Cookies):
        path = google_cookies_only(body.content, runner.data_dir)
        try:
            runner.google(str(path))  # signs in, so a dead export is refused
            path.replace(runner.cookies_file)
        except Exception as error:
            raise HTTPException(400, str(error)[:300]) from None
        finally:
            path.unlink(missing_ok=True)
        runner.settings.update(lambda s: s.update(cookies_uploaded=runner.clock()))
        runner.next_refresh = 0.0
        runner.request("sync")
        return {}

    app.include_router(api)
    if static and Path(static).is_dir():
        app.mount("/", StaticFiles(directory=static, html=True))
    return app
