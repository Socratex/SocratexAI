"""Archive storage for Teams sync: append-only JSONL events, dedup, rendered .md, live-caption transcripts.

Pure logic, stdlib only, no Teams or network access. Layout and rules: local/projects/SocratexAI/teams-sync/SPEC.md.
Archive files hold private messages: folders are created 0700, files 0600, nothing here ever logs message text.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

DIR_MODE = 0o700
FILE_MODE = 0o600


# ---------------------------------------------------------------- small helpers

def parse_ts(value: Any) -> datetime:
    """ISO string (with Z or offset) or epoch milliseconds -> aware datetime in local time."""
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
        number = float(value)
        return datetime.fromtimestamp(number / 1000 if number > 1e11 else number).astimezone()
    text = str(value).strip().replace("Z", "+00:00")
    text = re.sub(r"(\.\d{6})\d+", r"\1", text)  # Python <3.11 style fractions are not an issue on 3.12; keep it tolerant
    parsed = datetime.fromisoformat(text)
    return (parsed if parsed.tzinfo else parsed.astimezone()).astimezone()


def day_of(ts: Any) -> str:
    """Day bucket = local date of the message timestamp."""
    return parse_ts(ts).strftime("%Y-%m-%d")


def slugify(text: str, fallback: str = "chat") -> str:
    ascii_text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")[:40]
    return slug or fallback


def conv_suffix(conv: str) -> str:
    return hashlib.sha1(conv.encode()).hexdigest()[:8]


def text_hash(text: str) -> str:
    return hashlib.sha1(re.sub(r"\s+", " ", text or "").strip().encode()).hexdigest()[:16]


def safe_name(name: str | None, fallback: str) -> str:
    """File name that cannot escape the files/ folder."""
    base = os.path.basename((name or "").replace("\\", "/"))
    base = re.sub(r"[^\w.\- ]+", "_", base).strip(" .")[:100]
    return base or fallback


def _num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Reads a JSONL file; an incomplete or damaged line (torn write after a crash) is skipped."""
    events: list[dict[str, Any]] = []
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return events
    for line in raw.split("\n"):
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def _open_private(path: Path, flags: int) -> int:
    return os.open(path, flags | os.O_CREAT, FILE_MODE)


def mkdir_private(path: Path) -> None:
    path.mkdir(mode=DIR_MODE, parents=True, exist_ok=True)


def write_private(path: Path, text: str) -> None:
    """Atomic replace, 0600."""
    mkdir_private(path.parent)
    tmp = path.with_name(path.name + ".tmp")
    fd = _open_private(tmp, os.O_WRONLY | os.O_TRUNC)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


# ---------------------------------------------------------------- store

class ConvState:
    def __init__(self, conv: str, folder: Path) -> None:
        self.conv = conv
        self.folder = folder
        self.title = ""
        self.seen: set[tuple[str, str, str]] = set()  # (mid, kind, hash)
        self.messages: dict[str, dict[str, Any]] = {}  # mid -> {hash, deleted, ts}
        self.attachments: dict[tuple[str, int], dict[str, Any]] = {}  # (mid, index) -> latest event
        self.authors: set[str] = set()
        self.meta_written: dict[str, str] | None = None


class Store:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.convs: dict[str, ConvState] = {}
        self.mid_index: dict[str, str] = {}  # message id -> conversation id (all loaded conversations)
        self.dirty: set[tuple[str, str]] = set()
        self.counts: dict[str, int] = {"net": 0, "dom": 0}
        self.last_message_ts: str | None = None

    # ---- conversations
    def _folders(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        return sorted(p for p in self.root.iterdir() if p.is_dir() and not p.name.startswith("_"))

    def load_all(self) -> None:
        for folder in self._folders():
            meta = self._meta(folder)
            if meta.get("conv"):
                self._load(meta["conv"], folder)

    @staticmethod
    def _meta(folder: Path) -> dict[str, Any]:
        try:
            return json.loads((folder / "_meta.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _find_folder(self, conv: str) -> Path | None:
        suffix = "-" + conv_suffix(conv)
        for folder in self._folders():
            if folder.name.endswith(suffix):
                return folder
        return None

    def _load(self, conv: str, folder: Path) -> ConvState:
        """Rebuilds the dedup index from the JSONL files (the files are the source of truth)."""
        state = ConvState(conv, folder)
        state.title = self._meta(folder).get("title", "")
        for path in sorted(folder.glob("*.jsonl")):
            for event in read_jsonl(path):
                self._absorb(state, event)
        self.convs[conv] = state
        for mid in state.messages:
            self.mid_index[mid] = conv
        return state

    @staticmethod
    def _event_hash(event: dict[str, Any]) -> str:
        kind = event.get("kind")
        if kind == "message":
            return text_hash(event.get("text", ""))
        if kind == "edit":
            return f"{text_hash(event.get('text', ''))}|{event.get('edited_at')}"
        if kind == "attachment":
            return f"{event.get('index')}|{event.get('status')}|{event.get('name')}"
        return ""

    def _absorb(self, state: ConvState, event: dict[str, Any]) -> None:
        mid, kind = event.get("mid"), event.get("kind")
        if not mid or not kind:
            return
        state.seen.add((mid, kind, self._event_hash(event)))
        info = state.messages.setdefault(mid, {"hash": None, "deleted": False, "ts": event.get("ts"), "hashes": set(),
                                               "edited_at": 0.0, "src": event.get("src")})
        name = (event.get("author") or {}).get("name")
        if name:
            state.authors.add(name)
        if kind in ("message", "edit"):
            info["hash"] = text_hash(event.get("text", ""))
            info["hashes"].add(info["hash"])
            if kind == "message":
                info["ts"], info["src"] = event.get("ts", info["ts"]), event.get("src")
            info["edited_at"] = max(info["edited_at"], _num(event.get("edited_at")))
        elif kind == "delete":
            info["deleted"] = True
        elif kind == "attachment":
            state.attachments[(mid, int(event.get("index") or 0))] = event
        if event.get("title"):
            state.title = event["title"]

    def conv_state(self, conv: str, title: str = "") -> ConvState:
        state = self.convs.get(conv)
        if state is None:
            folder = self._find_folder(conv)
            if folder is not None:
                state = self._load(conv, folder)
            else:
                folder = self.root / f"{slugify(title)}-{conv_suffix(conv)}"
                mkdir_private(folder)
                state = ConvState(conv, folder)
                self.convs[conv] = state
        if title and title != state.title:
            state.title = title
            for path in state.folder.glob("*.jsonl"):
                self.dirty.add((conv, path.stem))  # header shows the new name; the folder is never renamed
        meta = {"conv": conv, "title": state.title}
        if state.meta_written != meta:
            write_private(state.folder / "_meta.json", json.dumps(meta, ensure_ascii=False))
            state.meta_written = meta
        return state

    def resolve_title(self, title: str) -> str | None:
        """DOM events carry only the chat title: map it to a known conversation id when that is unambiguous."""
        hits = [c for c, s in self.convs.items() if title and (s.title == title or (not s.title and title in s.authors))]
        return hits[0] if len(hits) == 1 else None

    # ---- writing
    def _append(self, state: ConvState, day: str, event: dict[str, Any]) -> None:
        path = state.folder / f"{day}.jsonl"
        line = json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n"
        needs_break = False
        if path.exists() and path.stat().st_size:
            with open(path, "rb") as handle:
                handle.seek(-1, os.SEEK_END)
                needs_break = handle.read(1) != b"\n"  # torn last line after a crash: start on a fresh line
        fd = _open_private(path, os.O_WRONLY | os.O_APPEND)
        with os.fdopen(fd, "ab") as handle:
            handle.write((b"\n" if needs_break else b"") + line.encode("utf-8"))
            self._absorb(state, event)  # the line is in the file from here on: a retry after a failed fsync must not repeat it
            self.mid_index[event["mid"]] = state.conv
            self.dirty.add((state.conv, day))
            handle.flush()
            os.fsync(handle.fileno())

    def ingest(self, msg: dict[str, Any], capture_ts: str | None = None) -> list[dict[str, Any]]:
        """Writes the events one normalized message produces. Returns the events actually written (empty on replay)."""
        src = msg.get("src", "net")
        mid = msg["mid"]
        conv = msg.get("conv")
        if not conv:  # DOM source: only for messages the network side has not seen, in a chat it can name
            if mid in self.mid_index:
                return []
            conv = self.resolve_title(msg.get("title", "")) or "dom-" + slugify(msg.get("title", ""), "unknown")
        elif src == "dom" and mid in self.mid_index:
            return []
        state = self.conv_state(conv, msg.get("title", ""))
        known = state.messages.get(mid)
        if known and known.get("ts"):
            msg = dict(msg, ts=known["ts"])  # edits and deletes stay in the day file of the original message
        cap = capture_ts or datetime.now().astimezone().isoformat(timespec="seconds")
        ts = parse_ts(msg["ts"]).isoformat(timespec="milliseconds")
        day = day_of(ts)
        base = {"conv": conv, "mid": mid, "ts": ts, "cap": cap, "src": src, "author": msg.get("author") or {"name": None, "id": None}}
        written: list[dict[str, Any]] = []

        def put(event: dict[str, Any]) -> None:
            key = (mid, event["kind"], self._event_hash(event))
            if key in state.seen:
                return
            self._append(state, day, event)
            written.append(event)

        info = state.messages.get(mid)
        if msg.get("deleted"):
            if not (info and info["deleted"]):
                put({"kind": "delete", **base})
        else:
            digest = text_hash(msg.get("text", ""))
            common = {"text": msg.get("text", ""), "html": msg.get("html", ""), "title": msg.get("title", ""),
                      "mkind": msg.get("mkind", "user"), "reply": msg.get("reply"), "thread": msg.get("thread")}
            if info is None or info["hash"] is None:
                put({"kind": "message", **base, **common})
            elif (src == "net" and msg.get("edited") and info.get("src") != "dom" and not info["deleted"]
                  and digest not in info["hashes"] and (_num(msg.get("edited_at")) == 0 or _num(msg.get("edited_at")) > info["edited_at"])):
                put({"kind": "edit", **base, **common, "edited_at": msg.get("edited_at")})  # replays of old copies are dropped
        for position, att in enumerate(msg.get("attachments", [])):
            index = att.get("index", position)
            if (mid, index) in state.attachments:
                continue
            put({"kind": "attachment", **base, "media": att.get("media", "other"), "name": att.get("name"),
                 "mime": att.get("mime"), "size": att.get("size"), "index": index, "status": "marker", "path": None})
        for event in written:
            self.counts[src] = self.counts.get(src, 0) + 1
        if written:
            self.last_message_ts = cap
        return written

    def record_fetch(self, conv: str, mid: str, index: int, status: str, **extra: Any) -> dict[str, Any]:
        """Appends the result of an on-demand fetch (`fetched` with path/sha256/size, or `fetch_failed` with reason)."""
        state = self.convs[conv]
        previous = state.attachments[(mid, index)]
        event = {k: previous.get(k) for k in ("conv", "mid", "ts", "author", "media", "name", "mime", "size", "index")}
        event.update({"kind": "attachment", "cap": datetime.now().astimezone().isoformat(timespec="seconds"),
                      "src": "fetch", "status": status, "path": extra.pop("path", None)})
        event.update(extra)
        self._append(state, day_of(event["ts"]), event)
        return event

    # ---- queries
    def resolve_conv(self, query: str) -> list[ConvState]:
        """Conversations whose id, slug or title matches (case-insensitive substring); exact id/slug wins."""
        self.load_all()
        needle = query.lower()
        exact = [s for s in self.convs.values() if needle in (s.conv.lower(), s.folder.name.lower())]
        if exact:
            return exact
        return [s for s in self.convs.values() if needle in s.folder.name.lower() or needle in s.title.lower()
                or needle in s.conv.lower() or (not s.title and any(needle in a.lower() for a in s.authors))]

    def conv_days(self, state: ConvState) -> list[str]:
        return sorted(p.stem for p in state.folder.glob("*.jsonl"))

    # ---- rendering
    def commit(self) -> None:
        """Regenerates the .md of every day touched since the last commit (untouched days are never rewritten)."""
        for conv, day in sorted(self.dirty):
            state = self.convs.get(conv)
            if state is not None:
                write_private(state.folder / f"{day}.md", render_day(state, day))
        self.dirty.clear()


def render_day(state: ConvState, day: str) -> str:
    events = read_jsonl(state.folder / f"{day}.jsonl")
    msgs: dict[str, dict[str, Any]] = {}
    for ev in events:
        mid, kind = ev.get("mid"), ev.get("kind")
        if not mid:
            continue
        m = msgs.setdefault(mid, {"ts": ev.get("ts"), "author": ev.get("author") or {}, "texts": [], "deleted": False,
                                  "atts": {}, "reply": None, "mkind": "user"})
        if kind in ("message", "edit"):
            m["texts"].append(ev.get("text", ""))
            m["reply"] = ev.get("reply") or m["reply"]
            m["mkind"] = ev.get("mkind", m["mkind"])
            m["ts"] = ev.get("ts", m["ts"])
            m["author"] = ev.get("author") or m["author"]
        elif kind == "delete":
            m["deleted"] = True
        elif kind == "attachment":
            m["atts"][int(ev.get("index") or 0)] = ev  # the latest event per index wins
    lines = [f"# {state.title or state.folder.name} - {day}", "",
             f"<!-- generated from {day}.jsonl, never edit by hand; conversation: {state.folder.name} -->", ""]
    for mid, m in sorted(msgs.items(), key=lambda kv: (kv[1]["ts"] or "", kv[0])):
        clock = parse_ts(m["ts"]).strftime("%H:%M") if m["ts"] else "??:??"
        who = (m["author"] or {}).get("name") or "?"
        flags = (" [edited]" if len(m["texts"]) > 1 else "") + (" [deleted]" if m["deleted"] else "")
        prefix = "system: " if m["mkind"] == "system" else ""
        lines.append(f"**{clock} {who}**{flags} `{mid}`")
        if m["reply"]:
            lines.append(f"> re: {(m['reply'].get('preview') or '')[:120]}")
        if m["texts"]:
            lines.extend(f"{prefix}{t}" if i == 0 else t for i, t in enumerate(m["texts"][-1].split("\n")))
        for earlier in reversed(m["texts"][:-1]):
            lines.append(f"> earlier: {earlier}".replace("\n", "\n> "))
        for index in sorted(m["atts"]):
            lines.append(marker_text(m["atts"][index]))
        lines.append("")
    return "\n".join(lines)


def marker_text(att: dict[str, Any]) -> str:
    media, name = att.get("media") or "other", att.get("name")
    label = f"<{media} {name}>" if name else f"<{media}>"
    if media in ("file", "other") and not name:
        label = f"<{media}>"
    if att.get("status") == "fetched" and att.get("path"):
        rel = os.path.relpath(att["path"], start=att["path"].split("/")[0]) if "/" in att["path"] else att["path"]
        return f"{label} -> {rel}"
    if att.get("status") == "fetch_failed":
        return f"{label} (fetch failed: {att.get('reason')})"
    return label


# ---------------------------------------------------------------- live captions

class TranscriptWriter:
    """One meeting transcript file. A speaker turn is one line; a revised caption replaces the open (last) line,
    a finished line (speaker changed) is never rewritten."""

    def __init__(self, path: Path, title: str = "") -> None:
        self.path = path
        self.turn: dict[str, Any] | None = None
        self.offset = 0
        mkdir_private(path.parent)
        if not path.exists():
            write_private(path, f"# Transcript {title or path.stem}\n\n")

    @staticmethod
    def _norm(text: str) -> str:
        return re.sub(r"[\W_]+", "", text.lower())

    def _is_revision(self, a: str, b: str) -> bool:
        x, y = self._norm(a), self._norm(b)
        return bool(x) and bool(y) and (x.startswith(y) or y.startswith(x))

    def add(self, speaker: str, text: str, clock: str) -> None:
        text = text.strip()
        if not text:
            return
        turn = self.turn
        if turn and turn["speaker"] == speaker:
            segs = turn["segments"]
            for i in range(len(segs) - 1, -1, -1):
                if self._is_revision(segs[i], text):
                    if len(self._norm(text)) > len(self._norm(segs[i])):
                        segs[i] = text  # grew or was corrected; never shorten
                        self._write_open()
                    return  # same or older copy of a caption already in this turn: nothing to write
            segs.append(text)
            self._write_open()
            return
        self.turn = {"speaker": speaker, "clock": clock, "segments": [text]}
        self.offset = self.path.stat().st_size
        self._write_open()

    def _write_open(self) -> None:
        assert self.turn is not None
        line = f"[{self.turn['clock']}] {self.turn['speaker'] or '?'}: {' '.join(self.turn['segments'])}\n"
        fd = _open_private(self.path, os.O_WRONLY)
        with os.fdopen(fd, "r+b") as handle:
            handle.truncate(self.offset)
            handle.seek(self.offset)
            handle.write(line.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())

    def close_turn(self) -> None:
        self.turn = None


def iter_text_events(folder: Path, days: Iterable[str]) -> Iterable[tuple[str, dict[str, Any]]]:
    for day in days:
        for ev in read_jsonl(folder / f"{day}.jsonl"):
            yield day, ev
