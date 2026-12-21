"""Chrome DevTools Protocol access to teams-for-linux: discovery, minimal WebSocket client, method allow-list, launcher.

Ported from the old TeamZ `teamz.py`. Capture is passive: the allow-list below is the whole CDP surface this module
may use, and it contains no input-injection methods (a test asserts that). Stdlib only.
"""

from __future__ import annotations

import base64
import json
import os
import select
import socket
import struct
import subprocess
import time
import urllib.request
from collections import deque
from typing import Any
from urllib.parse import urlparse

PORT = 9222
SNAP_CMD = ["snap", "run", "teams-for-linux", f"--remote-debugging-port={PORT}"]
PAGE_HINTS = ("teams.microsoft.com", "teams.cloud.microsoft", "teams.live.com")
LAUNCH_HINT = "sox pack run teams-sync launch"

# The complete CDP surface. Navigation and scrolling in the fetch path run as page script through Runtime.evaluate.
ALLOWED_METHODS = frozenset({
    "Network.enable", "Network.disable", "Network.getResponseBody",
    "Runtime.enable", "Runtime.evaluate", "Runtime.addBinding",
    "Page.enable",
})


class NotAttached(RuntimeError):
    """Raised with code teams_not_attached or teams_no_debug_port."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def targets(port: int = PORT) -> list[dict[str, Any]] | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as reply:
            return json.load(reply)
    except (OSError, ValueError):
        return None


def teams_running() -> bool:
    out = subprocess.run(["pgrep", "-f", "/snap/teams-for-linux/"], capture_output=True, text=True)
    return bool(out.stdout.strip())


def pick_page(items: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    for item in items or []:
        if item.get("type") == "page" and any(h in item.get("url", "") for h in PAGE_HINTS):
            return item
    return None


def attach_state(port: int = PORT) -> str:
    """'attached' | 'no_debug_port' (Teams runs without the port) | 'not_running'."""
    found = targets(port)
    if found is not None:
        return "attached" if pick_page(found) else "port_no_page"
    return "no_debug_port" if teams_running() else "not_running"


def require_attached(port: int = PORT) -> dict[str, Any]:
    state = attach_state(port)
    if state == "attached":
        return pick_page(targets(port)) or {}
    raise NotAttached("teams_no_debug_port" if state == "no_debug_port" else "teams_not_attached")


def launch(restart: bool = False) -> str:
    """The one Teams launcher: start teams-for-linux with the debug port. Never kills Teams unless --restart."""
    if targets() is not None:
        return "already running with the debug port"
    if teams_running():
        if not restart:
            return "Teams runs without a debug port; run again with --restart to close it and start it with the port"
        subprocess.run(["pkill", "-f", "/snap/teams-for-linux/"])
        for _ in range(15):
            if not teams_running():
                break
            time.sleep(1)
        if teams_running():
            return "could not close Teams (quit it from the tray icon), then run again"
    subprocess.Popen(SNAP_CMD, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return "started Teams with the debug port"


class WS:
    """Minimal WebSocket client (text frames, client masking) for the CDP socket."""

    def __init__(self, url: str) -> None:
        u = urlparse(url)
        self.s = socket.create_connection((u.hostname, u.port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.s.recv(4096)
            if not chunk:
                raise RuntimeError("connection closed during handshake")
            head += chunk
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise RuntimeError("WebSocket handshake refused")
        self.buf = head.split(b"\r\n\r\n", 1)[1]

    def send(self, text: str) -> None:
        data = text.encode()
        n = len(data)
        hdr = bytes([0x81])
        if n < 126:
            hdr += bytes([0x80 | n])
        elif n < 65536:
            hdr += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            hdr += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self.s.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _need(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.s.recv(65536)
            if not chunk:
                raise RuntimeError("connection closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self) -> str:
        msg = b""
        while True:
            b0, b1 = self._need(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._need(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._need(8))[0]
            payload = self._need(n)
            op = b0 & 0x0F
            if op == 8:
                raise RuntimeError("connection closed by Teams")
            if op == 9:  # ping -> ignore (CDP does not need pongs on localhost)
                continue
            if op in (0, 1, 2):
                msg += payload
                if b0 & 0x80:
                    return msg.decode(errors="replace")


class Cdp:
    """One CDP session. `call` enforces the allow-list; events that arrive meanwhile are queued."""

    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.next_id = 0
        self.events: deque[dict[str, Any]] = deque()

    @classmethod
    def connect(cls, page: dict[str, Any]) -> "Cdp":
        return cls(WS(page["webSocketDebuggerUrl"]))

    def call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 30) -> dict[str, Any]:
        if method not in ALLOWED_METHODS:
            raise PermissionError(f"CDP method not on the allow-list: {method}")
        self.next_id += 1
        mid = self.next_id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            message = json.loads(self.ws.recv())
            if message.get("id") == mid:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error'].get('message')}")
                return message.get("result", {})
            if "method" in message:
                self.events.append(message)
        raise TimeoutError(method)

    def evaluate(self, expression: str, timeout: float = 30) -> Any:
        result = self.call("Runtime.evaluate", {"expression": expression, "awaitPromise": True, "returnByValue": True}, timeout)
        if "exceptionDetails" in result:
            raise RuntimeError("page script error")
        return result.get("result", {}).get("value")

    def readable(self, timeout: float) -> bool:
        if self.ws.buf:
            return True
        return bool(select.select([self.ws.s], [], [], timeout)[0])

    def pump(self, timeout: float = 0.5) -> list[dict[str, Any]]:
        """Reads events that are ready (blocks up to `timeout`) and returns everything queued."""
        if self.readable(timeout):
            message = json.loads(self.ws.recv())
            if "method" in message:
                self.events.append(message)
        out = list(self.events)
        self.events.clear()
        return out

    def close(self) -> None:
        try:
            self.ws.s.close()
        except OSError:
            pass


def notify(text: str) -> None:
    try:
        subprocess.run(["notify-send", "Teams sync", text], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def default_launcher_hint() -> str:
    return f"{LAUNCH_HINT}   (or: snap run teams-for-linux --remote-debugging-port={PORT})"


__all__ = ["Cdp", "WS", "ALLOWED_METHODS", "NotAttached"]
