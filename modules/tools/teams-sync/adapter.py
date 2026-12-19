"""Parsers from Teams traffic and DOM snippets to normalized message dicts (the only place that knows Teams' shapes).

Network shapes are undocumented (SPEC risk): everything here is tolerant, and an unknown payload is reported as a
shape signature (keys only, never values) so the daemon can log it once and keep capturing through the DOM fallback.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote

SYSTEM_PREFIXES = ("ThreadActivity/", "Event/", "RichText/Media_Call")
SKIP_PREFIXES = ("Control/",)
IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "bmp", "webp", "heic"}
VIDEO_EXT = {"mp4", "mov", "mkv", "webm", "avi"}
AUDIO_EXT = {"mp3", "wav", "ogg", "m4a", "opus"}
MESSAGE_URL = re.compile(r"/(conversations|threads)/[^/?]+/messages|/messages\?|chatsvc|/api/csa/")


def url_wants_body(url: str) -> bool:
    return bool(MESSAGE_URL.search(url))


def media_of(name: str | None, mime: str | None = None) -> str:
    ext = (name or "").rsplit(".", 1)[-1].lower() if name and "." in name else ""
    if (mime or "").startswith("image/") or ext in IMAGE_EXT:
        return "image"
    if (mime or "").startswith("video/") or ext in VIDEO_EXT:
        return "video"
    if (mime or "").startswith("audio/") or ext in AUDIO_EXT:
        return "audio"
    return "file" if name else "other"


class _Html(HTMLParser):
    """Teams message HTML -> plain text with Markdown equivalents; collects images and the reply quote."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.images: list[dict[str, Any]] = []
        self.reply: dict[str, Any] | None = None
        self._quote_depth = 0
        self._quote_buf: list[str] = []
        self._href: str | None = None
        self._link_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "blockquote" and "Reply" in a.get("itemtype", ""):
            self._quote_depth = 1
            self.reply = {"mid": a.get("itemid") or None, "preview": ""}
        elif self._quote_depth and tag == "blockquote":
            self._quote_depth += 1
        elif tag == "br" or tag in ("p", "div", "li") and self.out and not self.out[-1].endswith("\n"):
            self.out.append("\n")
        elif tag == "img":
            if "AMSImage" in a.get("itemtype", "") or "/objects/" in a.get("src", ""):
                self.images.append({"media": "image", "name": a.get("alt") or None, "mime": None, "size": None})
            elif a.get("alt"):
                self._emit(a["alt"])  # emoji are images with the character in alt
        elif tag == "a":
            self._href, self._link_buf = a.get("href"), []
        elif tag in ("code", "pre"):
            self._emit("`")

    def handle_endtag(self, tag: str) -> None:
        if tag == "blockquote" and self._quote_depth:
            self._quote_depth -= 1
            if not self._quote_depth and self.reply is not None:
                self.reply["preview"] = " ".join("".join(self._quote_buf).split())[:200]
                self._quote_buf = []
        elif tag == "a" and self._href is not None:
            text = "".join(self._link_buf).strip()
            self._href_done(text)
        elif tag in ("code", "pre"):
            self._emit("`")
        elif tag in ("p", "div", "li"):
            self._emit("\n")

    def _href_done(self, text: str) -> None:
        href, self._href = self._href or "", None
        self._link_buf = []
        self.out.append(text if not href or href == text or not text else f"[{text}]({href})")

    def _emit(self, text: str) -> None:
        if self._quote_depth:
            self._quote_buf.append(text)
        elif self._href is not None:
            self._link_buf.append(text)
        else:
            self.out.append(text)

    def handle_data(self, data: str) -> None:
        self._emit(data)


def html_to_text(content: str) -> tuple[str, list[dict[str, Any]], dict[str, Any] | None]:
    parser = _Html()
    parser.feed(content or "")
    parser.close()
    text = re.sub(r"\n{3,}", "\n\n", "".join(parser.out)).strip()
    return text, parser.images, parser.reply


def _id_of(url: str | None) -> str | None:
    return unquote(url.rstrip("/").rsplit("/", 1)[-1]) if url else None


def _files(props: dict[str, Any]) -> list[dict[str, Any]]:
    raw = props.get("files")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = []
    out = []
    for item in raw or []:
        if isinstance(item, dict):
            name = item.get("fileName") or item.get("title")
            out.append({"media": media_of(name, item.get("mimeType")), "name": name, "mime": item.get("mimeType"),
                        "size": item.get("fileSize")})
    return out


def normalize_resource(res: dict[str, Any], conv_hint: str | None = None) -> dict[str, Any] | None:
    """One Teams message resource (REST item or websocket eventMessage resource) -> normalized message, or None."""
    mid = res.get("id") or res.get("messageId")
    mtype = res.get("messagetype") or res.get("messageType") or ""
    if not mid or any(mtype.startswith(p) for p in SKIP_PREFIXES):
        return None
    conv = res.get("conversationid") or _id_of(res.get("conversationLink")) or conv_hint
    when = res.get("originalarrivaltime") or res.get("composetime") or res.get("createdTime")
    if not conv or not when:
        return None
    props = res.get("properties") or {}
    html = res.get("content") or ""
    text, images, reply = html_to_text(html) if "<" in html else (html.strip(), [], None)
    deleted = str(props.get("deletetime") or "") not in ("", "0")
    edited = str(props.get("edittime") or "") not in ("", "0")
    attachments = images + _files(props)
    for i, att in enumerate(attachments):
        att["index"] = i
    return {
        "src": "net", "conv": conv, "mid": str(mid), "ts": when,
        "author": {"name": res.get("imdisplayname") or res.get("displayName"), "id": _id_of(res.get("from"))},
        "text": text, "html": html, "title": props.get("topic") or res.get("threadtopic") or "",
        "mkind": "system" if any(mtype.startswith(p) for p in SYSTEM_PREFIXES) else "user",
        "reply": reply, "thread": props.get("rootMessageId") or None,
        "deleted": deleted, "edited": edited, "edited_at": props.get("edittime") if edited else None,
        "attachments": attachments,
    }


def shape_of(obj: Any) -> str:
    """Keys only (two levels), never values: safe to log."""
    if isinstance(obj, dict):
        return "{" + ",".join(f"{k}:{shape_of(v) if isinstance(v, (dict, list)) else type(v).__name__}"
                              for k, v in sorted(obj.items())[:12]) + "}"
    if isinstance(obj, list):
        return "[" + (shape_of(obj[0]) if obj else "") + "]"
    return type(obj).__name__


def parse_rest(url: str, body: str) -> tuple[list[dict[str, Any]], str | None]:
    """A chat REST response -> (messages, unknown_shape). unknown_shape is set when nothing recognizable was found."""
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, TypeError):
        return [], None  # not JSON: not ours
    hint_match = re.search(r"/conversations/([^/?]+)/messages", url)
    hint = unquote(hint_match.group(1)) if hint_match else None
    items = data.get("messages") if isinstance(data, dict) else data if isinstance(data, list) else None
    if not isinstance(items, list):
        return [], shape_of(data) if isinstance(data, (dict, list)) and url_wants_body(url) else None
    found = [m for m in (normalize_resource(i, hint) for i in items if isinstance(i, dict)) if m]
    return found, None if found or not items else shape_of(items[0])


def parse_ws_frame(payload: str) -> tuple[list[dict[str, Any]], str | None]:
    """A websocket push frame (trouble-router / socket.io style) -> (messages, unknown_shape)."""
    text = re.sub(r"^\d+:{1,3}(\d+\+)?", "", payload.strip())
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return [], None
    body = data.get("body") if isinstance(data, dict) else None
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except json.JSONDecodeError:
            body = None
    root = body if isinstance(body, dict) else data
    events = root.get("eventMessages") if isinstance(root, dict) else None
    if events is None and isinstance(root, dict) and "resource" in root:
        events = [root]
    if not isinstance(events, list):
        return [], None  # presence, typing, heartbeat: not ours
    out, unknown = [], None
    for event in events:
        res = event.get("resource") if isinstance(event, dict) else None
        if not isinstance(res, dict):
            continue
        if "messagetype" not in res and "content" not in res:
            continue  # not a chat message resource (read receipts, thread updates, ...)
        msg = normalize_resource(res)
        if msg:
            out.append(msg)
        else:
            unknown = unknown or shape_of(res)
    return out, unknown


def parse_dom_message(item: dict[str, Any]) -> dict[str, Any] | None:
    """Payload of inject.js (one rendered message) -> normalized message without a conversation id."""
    mid, when = item.get("mid"), item.get("ts")
    if not mid or not when:
        return None
    atts = [{"media": a.get("media") or media_of(a.get("name")), "name": a.get("name") or None, "mime": None,
             "size": None, "index": i} for i, a in enumerate(item.get("attachments") or [])]
    quote = item.get("quote")
    return {"src": "dom", "conv": None, "mid": str(mid), "ts": when,
            "author": {"name": item.get("author") or None, "id": None}, "text": item.get("text") or "", "html": "",
            "title": item.get("title") or "", "mkind": "user", "reply": {"mid": None, "preview": quote} if quote else None,
            "thread": None, "deleted": False, "edited": False, "attachments": atts}
