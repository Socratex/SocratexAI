"""Configurator: `sox configure` serves one local page that edits the `compile` section of a project's config JSON
(docs/specs/compiled-config/SPEC.md, phase 5; design notes in CONFIGURATOR.md).

The page is generated from the config schema (core/config.schema.json) and the rule library; the server only reads the
sources, previews a choice with the compiler's dry run (the same arithmetic as `sox compile --measure`), and on save writes
the project's own config file, compiles, and refreshes a CLAUDE.local.md link only when the project already has one.

Security: 127.0.0.1 only, no token (a local overlay on local files), Host and Origin checks, the config
path is derived on the server (the client never sends a path), a request body limit, and a watchdog that ends the server when
the page is closed (heartbeat), the config is saved, or nothing happens for `idle_timeout` seconds. Standard library only.

This file holds the server and its routes; the session behind them is split by job: config_catalog.py (rows), config_state.py
(reading), config_writes.py (saving). The page lives in core/page/."""

from __future__ import annotations

import hashlib
import html
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import check
import manifest  # noqa: F401  (reached as configurator.manifest, like toolver and visual)
import records
import toolver  # noqa: F401
import visual  # noqa: F401
from config_base import MAX_BODY, ApiError
from config_catalog import Catalog
from config_docs import DocsApi
from config_state import State
from config_writes import Writes

USUAL_PORT = 47615               # one address across launches keeps the browser cache of the page; busy: any free port
IDLE_TIMEOUT = 15 * 60            # seconds without any request
HEARTBEAT_TIMEOUT = 150           # seconds without a ping once the page has pinged (hidden tabs throttle timers to ~1/min)
SAVED_GRACE = 3                   # the server stops this long after a successful save (the page shows the result first)
BYE_GRACE = 3                     # a page that said bye is gone unless a new request arrives (a reload) within this time
# POST routes that write nothing: everything else is refused while a record file is broken
READ_ROUTES = {"/api/open", "/api/preview", "/api/visual/plan", "/api/options/plan", "/api/tool/check", "/api/pack/plan",
               "/api/storage/plan", "/api/preset/view", "/api/compare", "/api/docs/scan"}
DOCS_ROUTES = {"/api/docs/scan": "docs_scan", "/api/docs/save": "docs_save", "/api/docs/proposal": "docs_proposal"}
PRESET_ROUTES = {"/api/preset/view": "preset_view", "/api/compare": "compare", "/api/preset/new": "preset_new", "/api/preset/delete": "preset_delete",
                 "/api/preset/rename": "preset_rename", "/api/preset/star": "preset_star",
                 "/api/preset/from-project": "preset_from_project",
                 "/api/preset/assign": "preset_assign", "/api/preset/save": "preset_save", "/api/project/save": "project_save",
                 "/api/global/save": "global_save", "/api/global/default": "global_default"}
PAGE_DIR = Path(__file__).resolve().parent / "page"
STYLE = PAGE_DIR / "style.css"
SCRIPTS = tuple(PAGE_DIR / name for name in ("base.js", "loading.js", "layers.js", "levels.js", "summary.js", "render.js", "flow.js", "docs.js", "options.js", "rows.js", "tabs.js", "compare.js", "visual.js", "save.js"))   # one <script>: order matters


def page_files() -> list[Path]:
    return [PAGE_DIR / "page.html", STYLE, *SCRIPTS]


def page_source() -> bytes:
    """The one document the browser gets: the template with the style and the script files put in place."""
    template, style = (PAGE_DIR / "page.html").read_bytes(), STYLE.read_bytes()
    script = b"".join(p.read_bytes() for p in SCRIPTS)
    return template.replace(b"__SOX_STYLE__", style).replace(b"__SOX_SCRIPT__", script)


class Session(State, Catalog, Writes, DocsApi):
    """One open page: the project it edits and everything the routes call."""


# ---------- HTTP ----------

def page(launch: Session) -> bytes:
    """The page with the scope of its browser cache: the code version (a new shape of the state drops what was stored), the
    SocratexAI root and mode the server runs for, and the project the page was opened in."""
    code = hashlib.sha256()
    for source in [*sorted(Path(__file__).resolve().parent.glob("*.py")), *page_files()]:
        code.update(source.read_bytes())
    where = hashlib.sha256(f"{launch.base.resolve()}|{launch.defaults}|{launch.home}".encode()).hexdigest()
    return (page_source().replace(b"__SOX_CACHE__", f"{code.hexdigest()[:12]}:{where[:12]}".encode())
            .replace(b"__SOX_PROJECT__", html.escape(launch.key).encode("utf-8")))


class Guard:
    """Liveness of the page: when to stop the server."""

    def __init__(self, idle_timeout: float, heartbeat_timeout: float, bye_grace: float = BYE_GRACE) -> None:
        self.idle_timeout, self.heartbeat_timeout, self.bye_grace = idle_timeout, heartbeat_timeout, bye_grace
        now = time.monotonic()
        self.last_request = now
        self.last_ping: float | None = None
        self.bye_at: float | None = None
        self.saved_at: float | None = None

    def touch(self, ping: bool = False) -> None:
        now = time.monotonic()
        self.last_request, self.bye_at = now, None
        if ping:
            self.last_ping = now

    def bye(self) -> None:
        self.bye_at = time.monotonic()

    def saved(self) -> None:
        self.saved_at = time.monotonic()

    def reason(self, now: float | None = None) -> str | None:
        now = time.monotonic() if now is None else now
        if self.saved_at is not None and now - self.saved_at > SAVED_GRACE:
            return "saved"
        if self.bye_at is not None and now - self.bye_at > self.bye_grace:
            return "page closed"
        if self.last_ping is not None and now - self.last_ping > self.heartbeat_timeout:
            return "page stopped answering"
        if now - self.last_request > self.idle_timeout:
            return "idle"
        return None


class ConfigServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, session: Session, port: int = 0, idle_timeout: float = IDLE_TIMEOUT,
                 heartbeat_timeout: float = HEARTBEAT_TIMEOUT, bye_grace: float = BYE_GRACE) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.session = session
        self.guard = Guard(idle_timeout, heartbeat_timeout, bye_grace)
        self.stop_reason: str | None = None
        self.port = self.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def run(self, poll: float = 0.5) -> str:
        """Serve until the guard says stop; returns the reason."""
        thread = threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        thread.start()
        try:
            while True:
                reason = self.guard.reason()
                if reason:
                    self.stop_reason = reason
                    return reason
                time.sleep(poll)
        finally:
            self.shutdown()
            self.server_close()


class _Handler(BaseHTTPRequestHandler):
    server: ConfigServer
    server_version = "sox-configure"

    def log_message(self, *_args: object) -> None:       # quiet: the terminal shows only what `sox configure` prints
        return

    # ----- checks -----

    def _allowed_hosts(self) -> set[str]:
        return {f"127.0.0.1:{self.server.port}", f"localhost:{self.server.port}"}

    def _check_origin(self) -> None:
        if self.headers.get("Host", "") not in self._allowed_hosts():
            raise ApiError(403, "unexpected Host header")
        origin = self.headers.get("Origin")
        if origin is not None and origin not in {f"http://{h}" for h in self._allowed_hosts()}:
            raise ApiError(403, "unexpected Origin")

    # ----- replies -----

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                                    "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: object) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, exc: ApiError) -> None:
        self._json(exc.status, {"error": exc.message, "details": exc.details})

    # ----- routes -----

    def do_GET(self) -> None:
        try:
            self._check_origin()
            url = urlsplit(self.path)
            if url.path == "/":
                self.server.guard.touch()
                self._send(200, page(self.server.session), "text/html; charset=utf-8")
            elif url.path == "/api/state":
                self.server.guard.touch()
                self._json(200, self._state_or_problems())
            elif url.path == "/api/details":
                self.server.guard.touch()
                self._json(200, self._session().details())
            else:
                raise ApiError(404, "not found")
        except ApiError as exc:
            self._error(exc)

    def _state_or_problems(self) -> dict:
        session = self._session()
        try:
            return session.state()
        except Exception as exc:                      # noqa: BLE001 - a broken file can fail anywhere: name it
            found = check.problems(session.root)
            if not found:
                raise
            raise ApiError(500, "a record or settings file is broken: fix it, then reload the page", found) from exc

    def _session(self) -> Session:
        """The session of the project the page shows (header X-Project: a registered key, nothing else)."""
        launch, key = self.server.session, unquote(self.headers.get("X-Project", ""))
        return launch if launch.defaults or not key else launch.sibling(key)

    def do_POST(self) -> None:
        raw = self._read_body()                           # before any reply, also a refusal
        try:
            self._check_origin()
            url = urlsplit(self.path)
            if url.path == "/api/bye":
                self.server.guard.bye()
                self._json(200, {"ok": True})
                return
            body = self._body(raw)
            self.server.guard.touch(ping=url.path == "/api/ping")
            if url.path == "/api/ping":
                self._json(200, {"ok": True})
            else:
                self._post(url.path, body)
        except ApiError as exc:
            self._error(exc)

    def _post(self, path: str, body: object) -> None:
        if path not in READ_ROUTES:                        # a broken record hides its thing: saving now could drop its setting
            broken = records.collect(self.server.session.root)[1]
            if broken:
                raise ApiError(409, "a record file is broken: fix it before anything is saved", broken)
        session = self._session()
        if path == "/api/open":
            self._json(200, session.open_row(body))
        elif path == "/api/comment" and not session.defaults:
            self._json(200, session.comment(body))
        elif path == "/api/task" and not session.defaults:
            self._json(200, session.save_task())
        elif path == "/api/override" and not session.defaults:
            self._json(200, session.override(body))
        elif path == "/api/storage/plan" and not session.defaults:
            self._json(200, session.storage_plan(body))
        elif path == "/api/storage/apply" and not session.defaults:
            self._json(200, session.storage_apply(body))
        elif path in DOCS_ROUTES and not session.defaults:
            self._json(200, getattr(session, DOCS_ROUTES[path])(body))
        elif path in PRESET_ROUTES and not session.defaults:
            self._json(200, getattr(session, PRESET_ROUTES[path])(body))
        elif path == "/api/preview":
            self._json(200, session.preview(body))
        elif path == "/api/visual/plan":
            self._json(200, session.visual_plan(body))
        elif path == "/api/visual/apply":
            self._json(200, session.visual_apply(body))
        elif path == "/api/options/plan":
            self._json(200, session.options_plan(body))
        elif path == "/api/options/apply":
            self._json(200, session.options_apply(body))
        elif path == "/api/tool/check":
            self._json(200, session.tool_check(body))
        elif path == "/api/tool/update":
            self._json(200, session.tool_update(body))
        elif path == "/api/pack/plan":
            self._json(200, session.pack_plan(body))
        elif path == "/api/pack/apply":
            self._json(200, session.pack_apply(body))
        elif path == "/api/defaults/apply":
            self._json(200, session.defaults_apply(body))
        elif path == "/api/save":
            self._json(200, session.save(body))
            self.server.guard.saved()                    # the server stops a moment after a successful save
        else:
            raise ApiError(404, "not found")

    def _length(self) -> int | None:
        try:
            return int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None

    def _read_body(self) -> bytes:
        """The bytes of the request, read away even when they are refused: Windows resets a connection closed with unread
        bytes and the client loses the reply. A body over MAX_BODY is dropped."""
        length = self._length() or 0
        left = min(max(length, 0), 16 * MAX_BODY)
        chunks = []
        while left and (chunk := self.rfile.read(min(left, 65536))):
            left -= len(chunk)
            if length <= MAX_BODY:
                chunks.append(chunk)
        return b"".join(chunks)

    def _body(self, raw: bytes) -> object:
        if "application/json" not in self.headers.get("Content-Type", ""):
            raise ApiError(415, "Content-Type must be application/json")
        length = self._length()
        if length is None:
            raise ApiError(400, "bad Content-Length")
        if length < 0 or length > MAX_BODY:
            raise ApiError(413, "request body too large")
        try:
            return json.loads(raw or b"{}")
        except ValueError as exc:
            raise ApiError(400, f"body is not valid JSON: {exc}") from exc


def serve(session: Session, port: int = 0, **options: float) -> ConfigServer:
    """The server on the asked port; without one on the usual port, else on a free one."""
    if not port:
        try:
            return ConfigServer(session, USUAL_PORT, **options)
        except OSError:
            pass
    return ConfigServer(session, port, **options)


def open_browser(url: str) -> bool:
    import webbrowser
    try:
        return bool(webbrowser.open(url))
    except webbrowser.Error:
        return False
