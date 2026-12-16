#!/usr/bin/env python3
"""Read a log without dumping it: a digest that says what is in it and where, then exact raw lines on request.

Nothing is rewritten: every line printed is the original line with its line number. The digest only chooses
which lines to show (first and last occurrence of each distinct error, with the lines around it), so no
stack trace or context is cut out of a block it shows. Occurrences it does not show are listed by line number.

Usage:
    logdig.py FILE                          # digest: levels, distinct errors with line numbers, first/last raw block
    logdig.py FILE --grep REGEX [--ctx 3]   # raw records matching the regex, with context (like rg -C, record aware)
    logdig.py FILE --trace TERM [-F]        # everything about one entry: one timeline line per match, kinds, time range
    logdig.py FILE --between A B            # what happened in a time window (e.g. '2026-02-05 14:35' '2026-02-05 14:40')
    logdig.py FILE --line N [--ctx 15]      # raw lines around line N
    logdig.py FILE --tail 40                # last lines
    Files over 300 MB: with ripgrep installed the digest and --grep scan the whole file (about 1 s per GB, only ERROR/WARN records parsed);
    without it they read the newest 200 MB only (line numbers stay true). --full forces the slow full Python parse.
    (a command's output: run it into a file first, `cmd > /tmp/x.log 2>&1`, then logdig that file; .gz is read too)
Every mode caps its output (--max-chars, default 8000) and says so when it cuts.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import shutil
import subprocess
import sys
from collections import deque
from pathlib import Path
from typing import Iterator

STAMP = re.compile(
    r"^\s*[\[\(]?(?:\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}|\d{2}:\d{2}:\d{2}|[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}"
    r"|\d{2}/[A-Za-z]{3}/\d{4}:\d{2}:\d{2}:\d{2})[^\]\s]*[\]\)]?"
)
CONTINUATION = re.compile(r"^(\s+|#\d+\s|Caused by:|Traceback|\.\.\. \d+ more|Stack trace:|File \")")
ERROR = re.compile(
    r"\b(FATAL|CRITICAL|EMERGENCY|ALERT|ERROR|SEVERE|PANIC)\b|Traceback \(most recent|\b\w*Exception\b:"
    r"|(?i:[\"']?level[\"']?\s*[:=]\s*[\"']?(?:error|fatal|critical))"
)
LEVEL_WORD = re.compile(r"\b(TRACE|DEBUG|INFO|NOTICE|WARN|WARNING|ERROR|SEVERE|FATAL|CRITICAL|ALERT|EMERGENCY|PANIC)\b")
WARN = re.compile(r"\bWARN(?:ING)?\b|(?i:[\"']?level[\"']?\s*[:=]\s*[\"']?warn)")
MASKS = [
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<uuid>"),
    (re.compile(r"0x[0-9a-fA-F]+"), "<hex>"),
    (re.compile(r"\d+"), "N"),
]
LINE_CAP = 300  # longer lines are cut in the display only, with the number of hidden characters
BLOCK_AFTER = 25  # continuation lines kept per shown record (stack traces)


def open_text(path: Path):
    opener = gzip.open if path.suffix == ".gz" else open
    return opener(path, "rt", encoding="utf-8", errors="replace")


VIEW = [0, 1]  # [byte offset, line number there]: huge files are read from a window near the end, line numbers stay true
BIG_BYTES = 300 * 1024 * 1024
WINDOW_BYTES = 200 * 1024 * 1024


def numbered(path: Path, whole: bool = False) -> Iterator[tuple[int, str]]:
    offset, first = (0, 1) if whole else VIEW
    with open_text(path) as handle:
        if offset:
            handle.seek(offset)
        for number, line in enumerate(handle, first):
            yield number, line.rstrip("\n")


def choose_window(path: Path, full: bool) -> None:
    """Files over BIG_BYTES are analysed from the last WINDOW_BYTES only (the newest part); the skipped lines are counted, not parsed."""
    size = path.stat().st_size
    VIEW[0], VIEW[1] = 0, 1
    if full or path.suffix == ".gz" or size <= BIG_BYTES:
        return
    lines, remaining = 0, size - WINDOW_BYTES
    with open(path, "rb") as handle:
        while remaining > 0:
            chunk = handle.read(min(remaining, 1 << 24))
            if not chunk:
                break
            lines += chunk.count(b"\n")
            remaining -= len(chunk)
        rest = handle.readline()
        lines += 1 if rest.endswith(b"\n") else 0
        VIEW[0], VIEW[1] = handle.tell(), lines + 1


def uses_stamps(path: Path) -> bool:
    """True when records start with a timestamp. Multi-line records (stack traces, dumped arrays) have many unstamped lines
    per stamped one, so a small share of stamped lines in a bigger sample is enough; a log without stamps has about none."""
    sample = []
    for _, line in numbered(path):
        if line.strip():
            sample.append(line)
            if len(sample) >= 2000:
                break
    stamped = sum(1 for line in sample if STAMP.match(line))
    return stamped >= 3 and stamped * 100 >= 2 * len(sample)


def is_continuation(line: str, stamps: bool) -> bool:
    if stamps:
        return not STAMP.match(line)
    return bool(CONTINUATION.match(line))


def records(path: Path) -> Iterator[tuple[int, int, str]]:
    """Yield (first line, last line, first line text) per log record; stack frames belong to the record above."""
    stamps = uses_stamps(path)
    start = 0
    head = ""
    last = 0
    for number, line in numbered(path):
        if start and is_continuation(line, stamps):
            last = number
            continue
        if start:
            yield start, last, head
        start, last, head = number, number, line
    if start:
        yield start, last, head


def severity(head: str) -> str:
    """ERROR, WARN or OTHER. An explicit level word near the start of the record decides; otherwise look at the whole line."""
    text = STAMP.sub("", head, count=1)
    word = LEVEL_WORD.search(text[:80])
    if word:
        name = word.group(1)
        if name in ("ERROR", "SEVERE", "FATAL", "CRITICAL", "ALERT", "EMERGENCY", "PANIC"):
            return "ERROR"
        return "WARN" if name in ("WARN", "WARNING") else "OTHER"
    if ERROR.search(head):
        return "ERROR"
    return "WARN" if WARN.search(head) else "OTHER"


def template(head: str) -> str:
    text = STAMP.sub("", head, count=1).strip()
    for pattern, mask in MASKS:
        text = pattern.sub(mask, text)
    return text[:160]


LEVEL_KEYS = ("level", "severity", "lvl", "levelname")
MESSAGE_KEYS = ("message", "msg", "event")
TIME_KEYS = ("timestamp_utc", "timestamp", "time", "ts", "@timestamp")
ERROR_LEVELS = {"error", "fatal", "critical", "severe", "panic", "alert", "emergency", "err"}
JSON_CAP = 1500  # the marked record of a JSON-lines log is shown as its top-level scalar fields, up to this many characters


def parse_json(head: str) -> dict | None:
    if not head.startswith("{"):
        return None
    try:
        data = json.loads(head)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def first_key(data: dict, keys: tuple[str, ...]) -> str:
    for key in keys:
        if key in data and data[key] is not None:
            return str(data[key])
    return ""


def compact(head: str) -> str:
    """One short line for a JSON-lines record: time, level, message and the top-level keys; the raw line stays in the file."""
    data = parse_json(head)
    if data is None:
        return head[:LINE_CAP]
    return f"{first_key(data, TIME_KEYS)} {first_key(data, LEVEL_KEYS)} {first_key(data, MESSAGE_KEYS)} | keys: {','.join(list(data)[:8])} | {len(head)} chars"[:LINE_CAP]


def scalars(head: str) -> str:
    """Top-level scalar fields of a JSON-lines record (nested objects shown as their size), for the marked record."""
    data = parse_json(head)
    if data is None:
        return head[:JSON_CAP]
    parts = []
    for key, value in data.items():
        shown = f"{{{len(value)} keys}}" if isinstance(value, (dict, list)) else str(value)[:80]
        parts.append(f"{key}={shown}")
    return " ".join(parts)[:JSON_CAP]


def is_json_lines(path: Path) -> bool:
    for _, line in numbered(path):
        if line.strip():
            return parse_json(line) is not None
    return False


class Cap:
    """Collects output lines and cuts at a character limit."""

    def __init__(self, limit: int) -> None:
        self.limit, self.size, self.cut, self.lines = limit, 0, False, []

    def add(self, text: str = "") -> None:
        if self.cut:
            return
        if self.size + len(text) + 1 > self.limit:
            self.cut = True
            return
        self.lines.append(text)
        self.size += len(text) + 1

    def render(self) -> str:
        tail = ["", f"[output cut at {self.limit} chars: narrow with --grep REGEX or --line N]"] if self.cut else []
        return "\n".join(self.lines + tail)


def fast_engine(path: Path, full: bool) -> bool:
    """Big plain-text files are scanned by ripgrep (about 1 GB per second) when it is installed; Python then parses only the hits."""
    return bool(shutil.which("rg")) and not full and path.suffix != ".gz" and path.stat().st_size > BIG_BYTES and not is_json_lines(path)


# Plain literals so ripgrep stays at memory speed (a \b word-boundary alternation took over 100 s on 2.5 GB); Python re-checks every hit with the strict patterns.
RG_PATTERNS = [
    "ERROR|FATAL|CRITICAL|EMERGENCY|ALERT|SEVERE|PANIC|WARN|Traceback \\(most recent|Exception:",
    """(?i)level["']?\\s*[:=]\\s*["']?(error|fatal|critical|warn)""",
]


def rg_hits(path: Path, patterns: list[str], fixed: bool = False) -> Iterator[tuple[int, int, str]]:
    """(line number, byte offset, line) of every line matching any pattern, over the whole file."""
    command = ["rg", "-n", "-b", "--no-heading", "--no-config", "-a"] + (["-F"] if fixed else [])
    for pattern in patterns:
        command += ["-e", pattern]
    with subprocess.Popen([*command, str(path)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace") as process:
        assert process.stdout is not None
        for row in process.stdout:
            number, _, rest = row.partition(":")
            offset, _, text = rest.partition(":")
            if number.isdigit() and offset.isdigit():
                yield int(number), int(offset), text.rstrip("\n")
    if process.returncode not in (0, 1):  # 1 = no match; anything else is a failure and must never read as "no errors"
        raise RuntimeError(f"ripgrep failed with exit code {process.returncode}")


def block_around(path: Path, offset: int, number: int, before: int, after: int) -> dict[int, str]:
    """Raw lines around the line that starts at byte `offset`, read by seeking (no scan of the file)."""
    start = max(0, offset - 16384)
    with open(path, "rb") as handle:
        handle.seek(start)
        data = handle.read(offset - start + 65536)
    head = data[: offset - start].decode("utf-8", "replace").split("\n")
    if start:
        head = head[1:]  # first line of the chunk may be cut
    head = head[:-1] if head and head[-1] == "" else head
    tail = data[offset - start :].decode("utf-8", "replace").split("\n")
    found = {number - len(head) + index: text for index, text in enumerate(head)}
    found.update({number + index: text for index, text in enumerate(tail)})
    return {n: t for n, t in found.items() if number - before <= n <= number + after}


def record_end(lines: dict[int, str], start: int, stamps: bool) -> int:
    end = start
    while end + 1 in lines and end - start < BLOCK_AFTER and is_continuation(lines[end + 1], stamps):
        end += 1
    return end


def digest_fast(path: Path, ctx: int, max_groups: int, out: Cap) -> None:
    stamps = uses_stamps(path)
    groups: dict[str, dict] = {}
    warn_groups: dict[str, dict] = {}
    offsets: dict[int, int] = {}
    levels = {"ERROR": 0, "WARN": 0}
    for number, offset, text in rg_hits(path, RG_PATTERNS):
        if stamps and not STAMP.match(text):
            continue
        kind = severity(text)
        if kind == "OTHER":
            continue
        levels[kind] += 1
        add_to(groups if kind == "ERROR" else warn_groups, template(text), number, number)
        offsets[number] = offset
    total = path.stat().st_size // 1024
    out.add(f"logdig {path.name}: {total} KB, whole file scanned with ripgrep (only ERROR/WARN records are parsed; no 'other' statistics)")
    out.add(f"levels: ERROR {levels['ERROR']} ({len(groups)} distinct), WARN {levels['WARN']} ({len(warn_groups)} distinct)")
    table = groups or warn_groups
    label = "ERROR" if groups else "WARN"
    if not table:
        out.add("no ERROR or WARN records found. Look with --grep REGEX or --tail 40.")
        return
    ordered = sorted(table.items(), key=lambda item: (-item[1]["count"], item[1]["starts"][0]))
    out.add()
    for index, (text, group) in enumerate(ordered[:max_groups], 1):
        starts = group["starts"]
        listing = ", ".join(map(str, starts)) + (f", ... last {group['last']}" if group["count"] > len(starts) else "")
        out.add(f"[{index}] {label} x{group['count']} at lines {listing}")
        out.add(f"    pattern: {text}")
        shown = [starts[0]] + ([group["last"]] if group["count"] > 1 else [])
        for which, start in zip(("first", "last"), shown):
            lines = block_around(path, offsets[start], start, ctx, BLOCK_AFTER + 1)
            end = record_end(lines, start, stamps)
            out.add(f"  -- {which} occurrence, line {start} --")
            show(out, lines, start - ctx, end, mark=start)
        out.add()
    if len(ordered) > max_groups:
        out.add(f"{len(ordered) - max_groups} more distinct {label} patterns not shown (--grep to look for them).")
    out.add("Occurrences not shown differ only in what the pattern masks (numbers, ids). Raw lines: --grep REGEX or --line N.")


def grep_fast(path: Path, pattern: str, ctx: int, max_hits: int, out: Cap) -> None:
    stamps = uses_stamps(path)
    count, shown = 0, []
    for number, offset, text in rg_hits(path, [pattern]):
        count += 1
        if len(shown) < max_hits:
            shown.append((number, offset))
    out.add(f"logdig {path.name}: {count} match(es) for /{pattern}/ in the whole file, showing {len(shown)}")
    for number, offset in shown:
        lines = block_around(path, offset, number, ctx, BLOCK_AFTER + 1)
        out.add("  --")
        show(out, lines, number - ctx, record_end(lines, number, stamps), mark=number)
    if count > len(shown):
        out.add(f"... {count - len(shown)} more matches (raise --max-hits or narrow the regex)")


def wanted_lines(path: Path, ranges: list[tuple[int, int]]) -> dict[int, str]:
    """Only the lines inside the given ranges (never everything between the first and the last range)."""
    if not ranges:
        return {}
    merged: list[list[int]] = []
    for low, high in sorted(ranges):
        if merged and low <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], high)
        else:
            merged.append([low, high])
    if path.stat().st_size > BIG_BYTES and shutil.which("sed") and path.suffix != ".gz" and merged[0][0] < VIEW[1]:
        found = {}
        for low, high in merged:  # sed is much faster than Python for a line far into a huge file
            text = subprocess.run(["sed", "-n", f"{max(low, 1)},{high}p;{high}q", str(path)], capture_output=True, text=True, errors="replace").stdout
            found.update({max(low, 1) + i: row for i, row in enumerate(text.split("\n")[:-1])})
        return found
    found = {}
    index = 0
    for number, line in numbered(path, whole=merged[0][0] < VIEW[1]):
        while index < len(merged) and number > merged[index][1]:
            index += 1
        if index == len(merged):
            break
        if number >= merged[index][0]:
            found[number] = line
    return found


def show(out: Cap, text: dict[int, str], first: int, last: int, mark: int | None = None, jsonl: bool = False, cap: int = LINE_CAP) -> None:
    for number in range(max(first, 1), last + 1):
        if number not in text:
            continue
        raw = text[number]
        if jsonl:
            line = compact(raw) if number != mark else scalars(raw) + f"  [{len(raw)} chars, raw: --line {number}]"
        else:
            line = raw if len(raw) <= cap else raw[:cap] + f" [...+{len(raw) - cap} chars, use --line {number}]"
        out.add(f"{'>' if number == mark else ' '}{number:>7}| {line}")


def classify(head: str, jsonl: bool) -> tuple[str, str, str]:
    """(ERROR|WARN|OTHER, grouping key, level name) of one record."""
    data = parse_json(head) if jsonl else None
    if data is not None:
        level = first_key(data, LEVEL_KEYS).lower()
        kind = "ERROR" if level in ERROR_LEVELS else "WARN" if level.startswith("warn") else "OTHER"
        message = first_key(data, MESSAGE_KEYS) or "(no message field)"
        key = template(message) if message else ""
        return kind, f"[{level or 'no level'}] {key}", level or "no level"
    return severity(head), template(head), ""


def add_to(table: dict, key: str, first: int, last: int, limit: int = 5000) -> None:
    """Group occurrences; only the first 8 starts, the last start and counts are kept so a huge log stays small in memory."""
    group = table.get(key)
    if group is None:
        if len(table) >= limit:
            return
        group = table[key] = {"count": 0, "starts": [], "spans": {}}
    group["count"] += 1
    if len(group["starts"]) < 8:
        group["starts"].append(first)
        group["spans"][first] = last
    group["last"], group["last_span"] = first, last


def digest(path: Path, ctx: int, max_groups: int, out: Cap) -> None:
    jsonl = is_json_lines(path)
    levels = {"ERROR": 0, "WARN": 0, "OTHER": 0}
    names: dict[str, int] = {}
    groups: dict[str, dict] = {}
    warn_groups: dict[str, dict] = {}
    other_groups: dict[str, dict] = {}
    total = 0
    for first, last, head in records(path):
        total += 1
        kind, key, name = classify(head, jsonl)
        levels[kind] += 1
        if name:
            names[name] = names.get(name, 0) + 1
        add_to({"ERROR": groups, "WARN": warn_groups, "OTHER": other_groups}[kind], key, first, last)
    out.add(f"logdig {path.name}: {total} records, {path.stat().st_size // 1024} KB" + (", JSON lines (shown compact, raw via --line N)" if jsonl else ""))
    if VIEW[0]:
        out.add(f"big file: analysed only the newest {WINDOW_BYTES // 1024 // 1024} MB (from line {VIEW[1]}); line numbers are true; --full reads everything (slow)")
    summary = f"levels: ERROR {levels['ERROR']} ({len(groups)} distinct), WARN {levels['WARN']} ({len(warn_groups)} distinct), other {levels['OTHER']}"
    if names:
        summary += " | level field: " + ", ".join(f"{name} {count}" for name, count in sorted(names.items(), key=lambda item: -item[1])[:6])
    out.add(summary)
    noise = sorted(other_groups.items(), key=lambda item: -item[1]["count"])[:3]
    if noise and noise[0][1]["count"] >= 20:
        out.add("most frequent other records: " + "; ".join(f"x{group['count']} {text[:70]}" for text, group in noise))
    table = groups or warn_groups
    label = "ERROR" if groups else "WARN"
    if not table:
        out.add(f"no ERROR or WARN records found; last {30 if not jsonl else 10} lines:")
        out.add()
        tail = deque(numbered(path), maxlen=30 if not jsonl else 10)
        show(out, dict(tail), tail[0][0] if tail else 1, tail[-1][0] if tail else 0, jsonl=jsonl)
        return
    ordered = sorted(table.items(), key=lambda item: (-item[1]["count"], item[1]["starts"][0]))
    ranges: list[tuple[int, int]] = []
    plan: list[tuple[int, str, dict, list[tuple[int, int]]]] = []
    for index, (text, group) in enumerate(ordered[:max_groups], 1):
        shown = [(group["starts"][0], group["spans"][group["starts"][0]])]
        if group["count"] > 1:
            shown.append((group["last"], group["last_span"]))
        for start, end in shown:
            ranges.append((start - ctx, min(end, start + BLOCK_AFTER)))
        plan.append((index, text, group, shown))
    lines = wanted_lines(path, ranges)
    out.add()
    for index, text, group, shown in plan:
        starts = group["starts"]
        listing = ", ".join(map(str, starts)) + (f", ... last {group['last']}" if group["count"] > len(starts) else "")
        out.add(f"[{index}] {label} x{group['count']} at lines {listing}")
        out.add(f"    pattern: {text}")
        for which, (start, end_all) in zip(("first", "last"), shown):
            end = min(end_all, start + BLOCK_AFTER)
            out.add(f"  -- {which} occurrence, line {start} --")
            show(out, lines, start - ctx, end, mark=start, jsonl=jsonl)
            if end_all > end:
                out.add(f"  ... {end_all - end} more lines of this record (use --line {start} --ctx {BLOCK_AFTER + 20})")
        out.add()
    if len(ordered) > max_groups:
        out.add(f"{len(ordered) - max_groups} more distinct {label} patterns not shown (--grep to look for them).")
    out.add("Occurrences not shown differ only in what the pattern masks (numbers, ids). Raw lines: --grep REGEX or --line N.")


def grep(path: Path, pattern: str, ctx: int, max_hits: int, out: Cap) -> None:
    regex = re.compile(pattern)
    jsonl = is_json_lines(path)
    hits: list[tuple[int, int]] = []
    count = 0
    for first, last, head in records(path):
        if regex.search(head):
            count += 1
            if len(hits) < max_hits:
                hits.append((first, last))
    # nothing matched a record head: the text may sit in a continuation line (stack frame), so match raw lines
    if not hits:
        for number, line in numbered(path):
            if regex.search(line):
                count += 1
                if len(hits) < max_hits:
                    hits.append((number, number))
    ranges = [(a - ctx, min(b, a + BLOCK_AFTER)) for a, b in hits]
    lines = wanted_lines(path, ranges)
    out.add(f"logdig {path.name}: {count} match(es) for /{pattern}/, showing {len(hits)}")
    for first, last in hits:
        out.add("  --")
        show(out, lines, first - ctx, min(last, first + BLOCK_AFTER), mark=first, jsonl=jsonl)
    if count > len(hits):
        out.add(f"... {count - len(hits)} more matches (raise --max-hits or narrow the regex)")


STAMP_KEY = re.compile(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})|(?<!\d)(\d{2}:\d{2}:\d{2})")
KIND_LIMIT = 2000


def stamp_key(line: str) -> str | None:
    """'YYYY-MM-DD HH:MM:SS' (or 'HH:MM:SS' for logs without dates) of a stamped line, else None."""
    if not STAMP.match(line):
        return None
    found = STAMP_KEY.search(line[:48])
    if not found:
        return None
    return f"{found.group(1)} {found.group(2)}" if found.group(1) else found.group(3)


def matching_lines(path: Path, pattern: str, fixed: bool) -> Iterator[tuple[int, str]]:
    """(line number, text) of every line matching: ripgrep over the whole file when installed, else Python over the readable part."""
    if shutil.which("rg") and path.suffix != ".gz":
        for number, _, text in rg_hits(path, [pattern], fixed):
            yield number, text
        return
    regex = re.compile(re.escape(pattern) if fixed else pattern)
    for number, line in numbered(path):
        if regex.search(line):
            yield number, line


def trace(path: Path, pattern: str, fixed: bool, max_lines: int, out: Cap) -> None:
    """Everything one entry did: a one-line-per-match timeline (first and last matches), the kinds of events and the time range."""
    jsonl = is_json_lines(path)
    first_rows: list[tuple[int, str]] = []
    last_rows: deque[tuple[int, str]] = deque(maxlen=max_lines // 2)
    kinds: dict[str, int] = {}
    count, low, high, first_line, last_line = 0, None, None, 0, 0
    for number, text in matching_lines(path, pattern, fixed):
        count += 1
        key = stamp_key(text)
        if key:
            low = low or key
            high = key
        first_line = first_line or number
        last_line = number
        if len(first_rows) < max_lines // 2:
            first_rows.append((number, text))
        else:
            last_rows.append((number, text))
        kind = template(text)
        if kind in kinds or len(kinds) < KIND_LIMIT:
            kinds[kind] = kinds.get(kind, 0) + 1
    where = f"lines {first_line}..{last_line}" + (f", {low} .. {high}" if low else "")
    out.add(f"logdig {path.name}: {count} line(s) match /{pattern}/ ({where})" + (f"; window: newest {WINDOW_BYTES // 1024 // 1024} MB only" if VIEW[0] and not shutil.which("rg") else ""))
    if not count:
        out.add("no match. Check the spelling, try a shorter part of the id, or --grep with a looser regex.")
        return
    top = sorted(kinds.items(), key=lambda item: -item[1])[:5]
    out.add("event kinds: " + "; ".join(f"x{n} {kind[:90]}" for kind, n in top))
    omitted = count - len(first_rows) - len(last_rows)
    out.add()
    for number, text in first_rows:
        out.add(f"{number:>10}| " + (compact(text) if jsonl else text[:220]))
    if omitted > 0:
        out.add(f"           ... {omitted} more matches omitted (narrow with --between A B, or a longer term) ...")
    for number, text in last_rows:
        out.add(f"{number:>10}| " + (compact(text) if jsonl else text[:220]))
    out.add()
    out.add("Next: --line N --ctx K for raw context; take an id from these lines (request id, session) and --trace it too; --between A B to see everything in a time window.")


def bound_text(text: str, end: bool) -> str:
    """A user time bound as 'YYYY-MM-DD HH:MM:SS' (or 'HH:MM:SS'); a bare date means the start or the end of that day."""
    value = text.strip().replace("T", " ")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return value + (" 23:59:59" if end else " 00:00:00")
    if re.fullmatch(r"(\d{4}-\d{2}-\d{2} )?\d{2}:\d{2}", value):
        return value + (":59" if end else ":00")
    if re.fullmatch(r"(\d{4}-\d{2}-\d{2} )?\d{2}:\d{2}:\d{2}", value):
        return value
    raise ValueError(f"cannot read time '{text}': use 'YYYY-MM-DD HH:MM[:SS]' or 'HH:MM[:SS]'")


def start_of_window(path: Path, bound: str) -> tuple[int, int]:
    """(byte offset, line number) from which to read to find the first stamped line >= bound: bisection on the stamps (logs are in time order)."""
    size = path.stat().st_size
    low, high = 0, size
    with open(path, "rb") as handle:
        while high - low > 1 << 16:
            middle = (low + high) // 2
            handle.seek(middle)
            handle.readline()
            key = None
            for _ in range(2000):
                raw = handle.readline()
                if not raw:
                    break
                key = stamp_key(raw.decode("utf-8", "replace"))
                if key:
                    break
            if key is None or key >= bound:
                high = middle
            else:
                low = middle
        lines = 0
        handle.seek(0)
        remaining = low
        while remaining > 0:
            chunk = handle.read(min(remaining, 1 << 24))
            if not chunk:
                break
            lines += chunk.count(b"\n")
            remaining -= len(chunk)
        if low:
            handle.seek(low)
            if handle.readline().endswith(b"\n"):
                lines += 1
            return handle.tell(), lines + 1
    return 0, 1


def between(path: Path, start: str, end: str, max_lines: int, out: Cap) -> None:
    """What happened in a time window: counts, every ERROR/WARN record (capped), and the first and last records of the window."""
    low, high = bound_text(start, False), bound_text(end, True)
    if low > high:
        out.add(f"the window is empty: {low} is after {high}")
        return
    jsonl = is_json_lines(path)
    offset, first = (0, 1) if path.suffix == ".gz" else start_of_window(path, low)
    levels = {"ERROR": 0, "WARN": 0, "OTHER": 0}
    problems: list[tuple[int, str]] = []
    head_rows: list[tuple[int, str]] = []
    tail_rows: deque[tuple[int, str]] = deque(maxlen=max_lines // 2)
    total, seen_dates = 0, None
    with open_text(path) as handle:
        if offset:
            handle.seek(offset)
        for number, line in enumerate(handle, first):
            line = line.rstrip("\n")
            key = stamp_key(line)
            if key is None:
                continue
            seen_dates = seen_dates if seen_dates is not None else (" " in key)
            if (" " in key) != (" " in low):
                out.add(f"this log {'has' if ' ' in key else 'has no'} dates in its stamps: give the bounds {'with' if ' ' in key else 'without'} a date")
                return
            if key < low:
                continue
            if key > high:
                break
            total += 1
            kind = classify(line, jsonl)[0]
            levels[kind] += 1
            if kind != "OTHER" and len(problems) < 30:
                problems.append((number, line))
            if len(head_rows) < max_lines // 4:
                head_rows.append((number, line))
            else:
                tail_rows.append((number, line))
    out.add(f"logdig {path.name}: window {low} .. {high}: {total} records (ERROR {levels['ERROR']}, WARN {levels['WARN']}, other {levels['OTHER']})")
    if not total:
        out.add("nothing in this window (the log may not cover it; check with --tail 3 and the first line via --line 1)")
        return
    show_row = lambda number, text: f"{number:>10}| " + (compact(text) if jsonl else text[:220])
    if problems:
        out.add(f"-- ERROR/WARN records in the window (first {len(problems)}) --")
        for number, text in problems:
            out.add(show_row(number, text))
    out.add("-- first records --")
    for number, text in head_rows:
        out.add(show_row(number, text))
    if tail_rows:
        if total - len(head_rows) - len(tail_rows) > 0:
            out.add(f"           ... {total - len(head_rows) - len(tail_rows)} more records omitted ...")
        for number, text in tail_rows:
            out.add(show_row(number, text))
    out.add("Next: --line N --ctx K for raw context, --trace ID for one entry, a narrower --between.")


def run_mode(args, out: Cap, fast_call, slow_call) -> None:
    """Use the ripgrep engine for a big file; if it fails, say so and fall back to the Python reader (newest 200 MB)."""
    if fast_engine(args.file, args.full):
        try:
            fast_call()
            return
        except RuntimeError as problem:
            out.lines.clear()
            out.size, out.cut = 0, False
            out.add(f"note: {problem}; fell back to the Python reader (newest {WINDOW_BYTES // 1024 // 1024} MB only)")
    slow_call()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    parser.add_argument("--grep")
    parser.add_argument("--line", type=int)
    parser.add_argument("--tail", type=int)
    parser.add_argument("--trace", metavar="TERM")
    parser.add_argument("--between", nargs=2, metavar=("FROM", "TO"))
    parser.add_argument("-F", "--fixed", action="store_true", help="--trace TERM is a plain string, not a regex")
    parser.add_argument("--max-lines", type=int, default=40)
    parser.add_argument("--ctx", type=int)
    parser.add_argument("--max-groups", type=int, default=8)
    parser.add_argument("--max-hits", type=int, default=10)
    parser.add_argument("--max-chars", type=int, default=8000)
    parser.add_argument("--full", action="store_true", help="read huge files completely instead of the newest 200 MB")
    args = parser.parse_args()
    if not args.file.is_file():
        print(f"logdig: no such file: {args.file}", file=sys.stderr)
        return 2
    out = Cap(args.max_chars)
    choose_window(args.file, args.full)
    if args.line is not None:
        ctx = 15 if args.ctx is None else args.ctx
        show(out, wanted_lines(args.file, [(args.line - ctx, args.line + ctx)]), args.line - ctx, args.line + ctx, mark=args.line, cap=4000)
    elif args.trace is not None:
        trace(args.file, args.trace, args.fixed, args.max_lines, out)
    elif args.between:
        try:
            between(args.file, args.between[0], args.between[1], args.max_lines, out)
        except ValueError as problem:
            out.add(str(problem))
    elif args.tail is not None:
        tail = deque(numbered(args.file), maxlen=args.tail)
        show(out, dict(tail), tail[0][0] if tail else 1, tail[-1][0] if tail else 0, jsonl=is_json_lines(args.file))
    elif args.grep:
        ctx = 3 if args.ctx is None else args.ctx
        run_mode(args, out, lambda: grep_fast(args.file, args.grep, ctx, args.max_hits, out), lambda: grep(args.file, args.grep, ctx, args.max_hits, out))
    else:
        ctx = 3 if args.ctx is None else args.ctx
        run_mode(args, out, lambda: digest_fast(args.file, ctx, args.max_groups, out), lambda: digest(args.file, ctx, args.max_groups, out))
    print(out.render())
    return 0


if __name__ == "__main__":
    sys.exit(main())
