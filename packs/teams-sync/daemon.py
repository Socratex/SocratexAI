"""The Teams sync daemon: attaches to Teams over CDP, parses chat traffic, writes the archive, serves on-demand fetches.

Passive capture only. It never starts or kills Teams and never sends anything into it. Runs in the foreground
(`sox pack run teams-sync run`); the systemd user unit just runs that command.
"""

from __future__ import annotations

import json
import os
import select
import signal
import socket
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import adapter
import cdp as cdp_mod
from fetcher import Fetcher
from store import Store, TranscriptWriter, mkdir_private, parse_ts, slugify, write_private, _open_private

HERE = Path(__file__).resolve().parent
DEFAULT_CFG = {"max_file_mb": None, "max_scrolls": 600, "fetch_retries": 2, "reactions": False}


def load_config(state_dir: Path) -> dict[str, Any]:
    """Optional `_state/config.json` overrides (keys: max_file_mb, max_scrolls, fetch_retries)."""
    cfg = dict(DEFAULT_CFG)
    try:
        cfg.update(json.loads((state_dir / "config.json").read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError):
        pass
    return cfg


class Daemon:
    def __init__(self, root: Path, port: int = cdp_mod.PORT) -> None:
        self.root, self.port = Path(root), port
        self.state_dir = self.root / "_state"
        self.store = Store(self.root)
        self.cfg = load_config(self.state_dir)
        self.cdp: cdp_mod.Cdp | None = None
        self.pending_bodies: dict[str, str] = {}
        self.retry: list[dict[str, Any]] = []
        self.shapes_seen: set[str] = set()
        self.transcripts: dict[tuple[str, str, str], TranscriptWriter] = {}
        self.errors: list[str] = []
        self.degraded = False
        self.state = "waiting"
        self.backoff = 2.0
        self.running = True
        self.srv: socket.socket | None = None

    # ---- files
    def _log(self, name: str, line: str) -> None:
        try:  # logging must never take the daemon down (disk full)
            mkdir_private(self.state_dir)
            fd = _open_private(self.state_dir / name, os.O_WRONLY | os.O_APPEND)
            with os.fdopen(fd, "a", encoding="utf-8") as handle:
                handle.write(f"{datetime.now().astimezone().isoformat(timespec='seconds')} {line}\n")
        except OSError:
            pass

    def write_status(self) -> None:
        data = {"pid": os.getpid(), "state": self.state, "last_capture": self.store.last_message_ts,
                "counts": self.store.counts, "degraded": self.degraded, "errors": self.errors[-5:],
                "retry_queue": len(self.retry), "updated": datetime.now().astimezone().isoformat(timespec="seconds")}
        try:
            write_private(self.state_dir / "status.json", json.dumps(data))
        except OSError as exc:
            self.errors.append(f"status write: {exc}")

    # ---- ingest
    def handle_messages(self, msgs: list[dict[str, Any]]) -> None:
        for msg in msgs:
            try:
                self.store.ingest(msg)
            except OSError as exc:  # disk full etc.: keep running, retry; nothing is acknowledged before the flush
                self.errors = (self.errors + [f"write: {exc}"])[-20:]
                self._log("daemon.log", f"write error: {exc}")
                self.retry = (self.retry + [msg])[-5000:]
        try:
            self.store.commit()
        except OSError as exc:
            self.errors = (self.errors + [f"render: {exc}"])[-20:]

    def retry_failed(self) -> None:
        if self.retry:
            batch, self.retry = self.retry, []
            try:
                self.handle_messages(batch)
            except OSError:
                self.retry = (batch + self.retry)[-5000:]

    def note_shape(self, shape: str | None) -> None:
        if shape and shape not in self.shapes_seen:
            self.shapes_seen.add(shape)
            self.degraded = True
            self._log("unknown-shapes.log", shape)  # keys only, no message bodies

    def handle_caption(self, payload: dict[str, Any]) -> None:
        title = payload.get("title") or ""
        conv = self.store.resolve_title(title) or "dom-" + slugify(title, "meeting")
        state = self.store.conv_state(conv, title if conv.startswith("dom-") else "")
        when = parse_ts(payload.get("at") or datetime.now().astimezone().isoformat())
        key = (conv, when.strftime("%Y-%m-%d"), slugify(title, "meeting"))
        writer = self.transcripts.get(key)
        if writer is None:
            writer = self.transcripts[key] = TranscriptWriter(state.folder / "transcripts" / f"{key[1]}-{key[2]}.md", title)
        writer.add(payload.get("author") or "", payload.get("text") or "", when.strftime("%H:%M"))

    def handle_event(self, event: dict[str, Any]) -> None:
        method, params = event.get("method"), event.get("params", {})
        c = self.cdp
        assert c is not None
        if method == "Network.responseReceived":
            response = params.get("response", {})
            if adapter.url_wants_body(response.get("url", "")) and "json" in (response.get("mimeType") or ""):
                self.pending_bodies[params["requestId"]] = response["url"]
        elif method == "Network.loadingFinished" and params.get("requestId") in self.pending_bodies:
            url = self.pending_bodies.pop(params["requestId"])
            try:
                body = c.call("Network.getResponseBody", {"requestId": params["requestId"]})
            except (RuntimeError, TimeoutError):
                return  # body already evicted by Chrome
            text = body.get("body", "")
            if body.get("base64Encoded"):
                import base64
                text = base64.b64decode(text).decode("utf-8", "replace")
            msgs, shape = adapter.parse_rest(url, text)
            self.note_shape(shape)
            self.handle_messages(msgs)
        elif method == "Network.webSocketFrameReceived":
            msgs, shape = adapter.parse_ws_frame(params.get("response", {}).get("payloadData", ""))
            self.note_shape(shape)
            self.handle_messages(msgs)
        elif method == "Runtime.bindingCalled" and params.get("name") == "__sxEmit":
            try:
                data = json.loads(params["payload"])
            except (ValueError, KeyError):
                return
            if data.get("kind") == "message":
                msg = adapter.parse_dom_message(data["payload"])
                if msg:
                    self.handle_messages([msg])
            elif data.get("kind") == "caption":
                self.handle_caption(data["payload"])
        elif method in ("Runtime.executionContextsCleared", "Page.loadEventFired"):
            self.inject()

    # ---- attach
    def inject(self) -> None:
        assert self.cdp is not None
        self.cdp.evaluate((HERE / "inject.js").read_text(encoding="utf-8"))

    def attach(self) -> bool:
        found = cdp_mod.targets(self.port)
        if found is None:
            self.state = "no_debug_port" if cdp_mod.teams_running() else "waiting"
            return False
        page = cdp_mod.pick_page(found)
        if page is None:
            self.state = "waiting"
            return False
        self.cdp = cdp_mod.Cdp.connect(page)
        for method in ("Network.enable", "Page.enable", "Runtime.enable"):
            self.cdp.call(method)
        self.cdp.call("Runtime.addBinding", {"name": "__sxEmit"})
        self.inject()
        self.state = "attached"
        self.backoff = 2.0
        self._log("daemon.log", "attached")
        return True

    def detach(self, why: str) -> None:
        if self.cdp:
            self.cdp.close()
        self.cdp = None
        self.pending_bodies.clear()
        self.state = "waiting"
        self._log("daemon.log", f"detached: {why}")

    # ---- fetch socket
    def open_socket(self) -> None:
        path = self.state_dir / "daemon.sock"
        path.unlink(missing_ok=True)
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(str(path))
        os.chmod(path, 0o600)
        self.srv.listen(4)

    def serve_request(self) -> None:
        assert self.srv is not None
        conn, _ = self.srv.accept()
        conn.settimeout(5)  # a silent client must not stall capture
        try:
            req = json.loads(conn.makefile("r", encoding="utf-8").readline() or "{}")
            conn.settimeout(600)
            send = lambda obj: conn.sendall((json.dumps(obj) + "\n").encode())
            if req.get("op") != "fetch":
                send({"result": {"ok": False, "code": "bad_request", "items": []}})
            elif self.cdp is None:
                send({"result": {"ok": False, "code": "teams_no_debug_port" if self.state == "no_debug_port" else "teams_not_attached", "items": []}})
            else:
                fetcher = Fetcher(self.store, self.cdp, self.state_dir, self.cfg)
                result = fetcher.run(req["conv"], req["mid"], req.get("indices"), bool(req.get("force")), req.get("caller", "cli"),
                                     say=lambda text: send({"say": text}))
                send({"result": result})
        except (OSError, ValueError, KeyError, RuntimeError, TimeoutError) as exc:
            try:
                conn.sendall((json.dumps({"result": {"ok": False, "code": "daemon_error", "reason": type(exc).__name__, "items": []}}) + "\n").encode())
            except OSError:
                pass
        finally:
            conn.close()

    # ---- main loop
    def run(self) -> int:
        mkdir_private(self.state_dir)
        import fcntl
        self.lock = open(self.state_dir / "daemon.lock", "w")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("another teams-sync daemon is already running", file=sys.stderr)
            return 1
        pid_file = self.state_dir / "daemon.pid"
        write_private(pid_file, str(os.getpid()))
        self.store.load_all()
        self.open_socket()
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, "running", False))
        last_status = 0.0
        next_attach = 0.0
        while self.running:
            now = time.time()
            if self.cdp is None and now >= next_attach:
                try:
                    if not self.attach():
                        next_attach = now + self.backoff
                        self.backoff = min(self.backoff * 1.5, 30.0)
                except (OSError, RuntimeError, TimeoutError) as exc:
                    self.detach(f"attach failed: {type(exc).__name__}")
                    next_attach = now + self.backoff
            watch: list[Any] = [self.srv]
            if self.cdp is not None:
                watch.append(self.cdp.ws.s)
            ready = [] if (self.cdp and self.cdp.ws.buf) else select.select(watch, [], [], 0.5)[0]
            if self.srv in ready:
                self.serve_request()
            if self.cdp is not None:
                try:
                    for event in self.cdp.pump(0 if (self.cdp.ws.s in ready or self.cdp.ws.buf or self.cdp.events) else 0.0):
                        self.handle_event(event)
                except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
                    self.detach(f"connection lost: {type(exc).__name__}")  # Teams closed or page reloaded: reattach later
            self.retry_failed()
            if now - last_status > 5:
                self.write_status()
                last_status = now
        self.write_status()
        pid_file.unlink(missing_ok=True)
        return 0


def main(root: Path) -> int:
    return Daemon(root).run()


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
