"""Configurator: `sox configure` serves one local page that edits the `compile` section of a project's config JSON
(docs/specs/compiled-config/SPEC.md, phase 5; design notes in CONFIGURATOR.md).

The page is generated from the config schema (core/config.schema.json) and the rule library; the server only reads the
sources, previews a choice with the compiler's dry run (the same arithmetic as `sox compile --measure`), and on save writes
the project's own config file, compiles, and refreshes a CLAUDE.local.md link only when the project already has one.

Security: 127.0.0.1 only, a random token (page URL query, then an `X-Sox-Token` header), Host and Origin checks, the config
path is derived on the server (the client never sends a path), a request body limit, and a watchdog that ends the server when
the page is closed (heartbeat) or nothing happens for `idle_timeout` seconds. Standard library only."""

from __future__ import annotations

import hmac
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import actions as action_registry
import compiler
import core
import delivery
import knowledge

PAGE = Path(__file__).resolve().parent / "configurator.html"
MAX_BODY = 256 * 1024
IDLE_TIMEOUT = 15 * 60            # seconds without any request
HEARTBEAT_TIMEOUT = 150           # seconds without a ping once the page has pinged (hidden tabs throttle timers to ~1/min)
BYE_GRACE = 3                     # a page that said bye is gone unless a new request arrives (a reload) within this time
LAYER_LABELS = {"preference": "Preferences", "group": "Group", "project": "Project", "project-repo": "Project repo files",
                "global": "Global"}


class ApiError(Exception):
    def __init__(self, status: int, message: str, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.status, self.message, self.details = status, message, details or []


class Session:
    """What the configurator knows about one project. Pure of HTTP, so tests call it directly."""

    def __init__(self, repo: Path | str, root: Path | None = None) -> None:
        self.repo = Path(repo).expanduser().resolve()
        if not self.repo.is_dir():
            raise ApiError(400, f"{repo} is not a project folder")
        self.root = Path(root) if root else None
        self.base = self.root or knowledge.ROOT
        try:
            self.key = knowledge.project_key(self.repo, self.root) or self.repo.name
        except core.ConfigError as exc:
            raise ApiError(400, str(exc)) from exc

    # ----- locations -----

    @property
    def project_json(self) -> Path:
        return knowledge.projects_dir(self.root) / self.key / "project.json"

    @property
    def config_path(self) -> Path:
        """The project's own config layer (storage local: local/projects/<key>/config.json, storage repo: <repo>/.socratex-ai)."""
        return knowledge.data_dir_quiet(self.key, self.root, self.repo) / "config.json"

    def _argument(self) -> str:
        return str(self.repo)

    # ----- state -----

    def _items(self) -> list[dict]:
        wide = compiler.global_sources(self.root)
        _key, mine = compiler.project_sources(self._argument(), self.root)
        out = []
        for scope, items in (("global", wide), ("project", mine)):
            for item in items:
                if item["text"] is None or item["source"] == "(config) actions":
                    continue
                chars = len(item["text"])
                row = {"scope": scope, "layer": item.get("layer", "global"), "source": _label(item["source"], self.base),
                       "chars": chars, "tokens": compiler.tokens(chars), "inline": bool(item.get("inline", True))}
                if "rule" in item:
                    atom = item["atom"]
                    row.update({"kind": "rule", "id": item["rule"], "group": item["group"], "title": atom["title"],
                                "required": item["required"], "shared": item["shared"],
                                "requires": atom["requires"], "conflicts": atom["conflicts"]})
                else:
                    row.update({"kind": "file", "id": item["file"], "title": item["why"]})
                out.append(row)
        return out

    def _actions(self) -> dict:
        try:
            index = action_registry.build(self.root)
            values = compiler.config_values(self._argument(), self.root)
            enabled = action_registry.enabled_ids(values, index)
        except (action_registry.ActionsError, compiler.CompileError) as exc:
            return {"error": str(exc), "all": [], "enabled": [], "explicit": False}
        section = ((values.get("compile") or {}).get("actions")) or {}
        rows = []
        for ident, entry in index["actions"].items():
            lines = action_registry.trigger_lines([ident], index)
            line = lines[1] if len(lines) > 1 else ""
            rows.append({"id": ident, "summary": entry["summary"], "source": entry["source"], "default": entry["default"],
                         "trigger": entry["trigger"], "chars": len(line) + 1 if line else 0,
                         "tokens": compiler.tokens(len(line) + 1) if line else 0})
        header = len(action_registry.trigger_lines(list(index["actions"])[:1], index)[0]) if index["actions"] else 0
        return {"all": rows, "enabled": enabled, "explicit": "enabled" in section, "header_chars": header}

    def state(self) -> dict:
        try:
            values = compiler.config_values(self._argument(), self.root)
            items = self._items()
        except compiler.CompileError as exc:
            raise ApiError(500, f"cannot read the project sources: {exc}") from exc
        schema = core._schema()["properties"]["compile"]
        choice = compiler.choice_from_values(values)
        link = self.repo / delivery.LINK_NAME
        project = {"key": self.key, "repo": str(self.repo), "config_path": str(self.config_path),
                   "registered": self.project_json.is_file(), "storage": knowledge.storage_mode(
                       knowledge._quiet_project(self.project_json) or {}) or "local",
                   "link": "linked" if delivery._ours(link, compiler.compiled_dir(self.root)) else
                   ("foreign file" if link.exists() or link.is_symlink() else "none")}
        acts = self._actions()
        return {"project": project, "schema": schema, "choice": choice, "items": items, "actions": acts,
                "limit": compiler.LIMIT, "chars_per_token": compiler.CHARS_PER_TOKEN, "layer_labels": LAYER_LABELS,
                "preview": self.preview({"rules": choice, "actions": acts["enabled"]})}

    # ----- preview and save -----

    def _read_payload(self, body: object) -> tuple[dict, list[str] | None]:
        if not isinstance(body, dict) or not isinstance(body.get("rules"), dict):
            raise ApiError(400, "body must be {rules: {mode, groups, ids}, actions: [...]}")
        rules = body["rules"]
        stray = sorted(set(rules) - {"mode", "groups", "ids"})
        if stray:
            raise ApiError(422, "the choice does not match the config schema", [f"unknown key 'compile.rules.{k}'" for k in stray])
        choice = {"mode": rules.get("mode", "all"), "groups": rules.get("groups", []), "ids": rules.get("ids", [])}
        acts = body.get("actions")
        if acts is not None and not (isinstance(acts, list) and all(isinstance(a, str) for a in acts)):
            raise ApiError(400, "actions must be a list of action names")
        fragment = {"schema_version": core.SUPPORTED_VERSION, "compile": {"rules": choice}}
        if acts is not None:
            fragment["compile"]["actions"] = {"enabled": acts}
        problems = core.validate(fragment, core._schema(), "$")
        if problems:
            raise ApiError(422, "the choice does not match the config schema", problems)
        return choice, acts

    def preview(self, body: object) -> dict:
        """Sizes of the compiled result for a choice that is not saved. Errors are returned, not raised (the page shows them)."""
        choice, acts = self._read_payload(body)
        try:
            result = compiler.compile_project(self._argument(), self.root, choice=choice, dry_run=True, actions=acts)
        except compiler.CompileError as exc:
            return {"ok": False, "errors": [str(exc)]}
        glob = result["global_chars"]
        return {"ok": True, "errors": [], "project_chars": result["chars"], "global_chars": glob, "total_chars": glob + result["chars"],
                "project_tokens": compiler.tokens(result["chars"]), "global_tokens": compiler.tokens(glob),
                "total_tokens": compiler.tokens(glob + result["chars"]), "fits": result["fits"], "rules": result["rules"]}

    def save(self, body: object) -> dict:
        choice, acts = self._read_payload(body)
        if not self.project_json.is_file():
            raise ApiError(409, f"project '{self.key}' has no local/projects/{self.key}/project.json; run `sox project init` first")
        check = self.preview(body)
        if not check["ok"]:
            raise ApiError(422, "the choice cannot be compiled; nothing was saved", check["errors"])
        path = self.config_path
        old_text = path.read_text(encoding="utf-8") if path.is_file() else None
        try:
            data = json.loads(old_text) if old_text else {"schema_version": core.SUPPORTED_VERSION}
        except ValueError as exc:
            raise ApiError(409, f"{path} is not valid JSON ({exc}); fix it by hand first") from exc
        if not isinstance(data, dict):
            raise ApiError(409, f"{path}: top level must be an object")
        section = data.get("compile", {})
        if not isinstance(section, dict) or core._directive(section):
            raise ApiError(409, f"{path}: key 'compile' is not a plain object; edit it by hand")
        data["compile"] = section
        data["compile"]["rules"] = choice
        if acts is not None:
            data["compile"]["actions"] = {"enabled": list(dict.fromkeys(acts))}
        text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        compiler._atomic_write(path, text)
        try:
            core.load_layer_file(path)
            result = compiler.compile_project(self._argument(), self.root)
        except (core.ConfigError, compiler.CompileError) as exc:
            self._restore(path, old_text)
            raise ApiError(422, "the saved config did not compile; the old file was restored", [str(exc)]) from exc
        link = None
        target = self.repo / delivery.LINK_NAME
        if delivery._ours(target, compiler.compiled_dir(self.root)):
            link = delivery.link(self.repo, Path(result["file"]), compiler.compiled_dir(self.root))
        return {"saved": str(path), "compiled": {"changed": result["changed"], "chars": result["chars"], "file": result["file"],
                                                  "fits": result["fits"]},
                "link": link, "preview": check, "message": "Saved and compiled. The change applies from the next session."}

    @staticmethod
    def _restore(path: Path, old_text: str | None) -> None:
        if old_text is None:
            path.unlink(missing_ok=True)
        else:
            compiler._atomic_write(path, old_text)


def _label(source: str, base: Path) -> str:
    if source.startswith("("):
        return source
    try:
        return Path(source).relative_to(base).as_posix()
    except ValueError:
        return source


# ---------- HTTP ----------

class Guard:
    """Liveness of the page: when to stop the server."""

    def __init__(self, idle_timeout: float, heartbeat_timeout: float, bye_grace: float = BYE_GRACE) -> None:
        self.idle_timeout, self.heartbeat_timeout, self.bye_grace = idle_timeout, heartbeat_timeout, bye_grace
        now = time.monotonic()
        self.last_request = now
        self.last_ping: float | None = None
        self.bye_at: float | None = None

    def touch(self, ping: bool = False) -> None:
        now = time.monotonic()
        self.last_request, self.bye_at = now, None
        if ping:
            self.last_ping = now

    def bye(self) -> None:
        self.bye_at = time.monotonic()

    def reason(self, now: float | None = None) -> str | None:
        now = time.monotonic() if now is None else now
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

    def __init__(self, session: Session, port: int = 0, token: str | None = None, idle_timeout: float = IDLE_TIMEOUT,
                 heartbeat_timeout: float = HEARTBEAT_TIMEOUT, bye_grace: float = BYE_GRACE) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.session = session
        self.token = token or secrets.token_urlsafe(24)
        self.guard = Guard(idle_timeout, heartbeat_timeout, bye_grace)
        self.stop_reason: str | None = None
        self.port = self.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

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

    def _check_token(self, given: str | None) -> None:
        if not given or not hmac.compare_digest(given, self.server.token):
            raise ApiError(403, "bad or missing session token")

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
            query = parse_qs(url.query)
            if url.path == "/":
                self._check_token((query.get("t") or [""])[0])
                self.server.guard.touch()
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/api/state":
                self._check_token(self.headers.get("X-Sox-Token"))
                self.server.guard.touch()
                self._json(200, self.server.session.state())
            else:
                raise ApiError(404, "not found")
        except ApiError as exc:
            self._error(exc)

    def do_POST(self) -> None:
        try:
            self._check_origin()
            url = urlsplit(self.path)
            token = self.headers.get("X-Sox-Token") or (parse_qs(url.query).get("t") or [""])[0]
            self._check_token(token)
            if url.path == "/api/bye":                       # sendBeacon cannot set headers, so the token may come in the query
                self.server.guard.bye()
                self._json(200, {"ok": True})
                return
            body = self._body()
            self.server.guard.touch(ping=url.path == "/api/ping")
            if url.path == "/api/ping":
                self._json(200, {"ok": True})
            elif url.path == "/api/preview":
                self._json(200, self.server.session.preview(body))
            elif url.path == "/api/save":
                self._json(200, self.server.session.save(body))
            else:
                raise ApiError(404, "not found")
        except ApiError as exc:
            self._error(exc)

    def _body(self) -> object:
        if "application/json" not in self.headers.get("Content-Type", ""):
            raise ApiError(415, "Content-Type must be application/json")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ApiError(400, "bad Content-Length") from None
        if length < 0 or length > MAX_BODY:
            raise ApiError(413, "request body too large")
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except ValueError as exc:
            raise ApiError(400, f"body is not valid JSON: {exc}") from exc


def open_browser(url: str) -> bool:
    import webbrowser
    try:
        return bool(webbrowser.open(url))
    except webbrowser.Error:
        return False
