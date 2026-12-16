#!/usr/bin/env python3
"""Read a log without dumping it: a digest that says what is in it and where, then exact raw lines on request.

Nothing is rewritten: every line printed is the original line with its line number. The digest only chooses
which lines to show (first and last occurrence of each distinct error, with the lines around it), so no
stack trace or context is cut out of a block it shows. Occurrences it does not show are listed by line number.

Usage:
    logdig.py FILE                          # digest: levels, distinct errors with line numbers, first/last raw block
    logdig.py FILE --grep REGEX [--ctx 3]   # raw records matching the regex, with context (like rg -C, record aware)
    logdig.py FILE --line N [--ctx 15]      # raw lines around line N
    logdig.py FILE --tail 40                # last lines
    (a command's output: run it into a file first, `cmd > /tmp/x.log 2>&1`, then logdig that file; .gz is read too)
Every mode caps its output (--max-chars, default 8000) and says so when it cuts.
"""

from __future__ import annotations

import argparse
import gzip
import re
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


def numbered(path: Path) -> Iterator[tuple[int, str]]:
    with open_text(path) as handle:
        for number, line in enumerate(handle, 1):
            yield number, line.rstrip("\n")


def uses_stamps(path: Path) -> bool:
    sample = [line for _, line in zip(range(300), (text for _, text in numbered(path))) if line.strip()]
    return bool(sample) and sum(1 for line in sample if STAMP.match(line)) * 2 >= len(sample)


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


def wanted_lines(path: Path, ranges: list[tuple[int, int]]) -> dict[int, str]:
    if not ranges:
        return {}
    low, high = min(a for a, _ in ranges), max(b for _, b in ranges)
    found: dict[int, str] = {}
    for number, line in numbered(path):
        if number > high:
            break
        if number >= low:
            found[number] = line
    return found


def show(out: Cap, text: dict[int, str], first: int, last: int, mark: int | None = None) -> None:
    for number in range(max(first, 1), last + 1):
        if number in text:
            line = text[number] if len(text[number]) <= LINE_CAP else text[number][:LINE_CAP] + f" [...+{len(text[number]) - LINE_CAP} chars, use --line {number}]"
            out.add(f"{'>' if number == mark else ' '}{number:>7}| {line}")


def digest(path: Path, ctx: int, max_groups: int, out: Cap) -> None:
    levels = {"ERROR": 0, "WARN": 0, "OTHER": 0}
    groups: dict[str, dict] = {}
    warn_groups: dict[str, dict] = {}
    total = 0
    for first, last, head in records(path):
        total += 1
        kind = severity(head)
        if kind == "ERROR":
            table = groups
        elif kind == "WARN":
            table = warn_groups
        else:
            levels["OTHER"] += 1
            continue
        levels[kind] += 1
        group = table.setdefault(template(head), {"count": 0, "starts": [], "spans": {}})
        group["count"] += 1
        group["starts"].append(first)
        group["spans"][first] = last
    out.add(f"logdig {path.name}: {total} records, {path.stat().st_size // 1024} KB")
    out.add(f"levels: ERROR {levels['ERROR']} ({len(groups)} distinct), WARN {levels['WARN']} ({len(warn_groups)} distinct), other {levels['OTHER']}")
    table = groups or warn_groups
    label = "ERROR" if groups else "WARN"
    if not table:
        out.add("no ERROR or WARN records found; last 30 lines:")
        out.add()
        tail = deque(numbered(path), maxlen=30)
        show(out, dict(tail), tail[0][0] if tail else 1, tail[-1][0] if tail else 0)
        return
    ordered = sorted(table.items(), key=lambda item: (-item[1]["count"], item[1]["starts"][0]))
    ranges: list[tuple[int, int]] = []
    plan: list[tuple[int, str, dict, list[int]]] = []
    for index, (text, group) in enumerate(ordered[:max_groups], 1):
        starts = group["starts"]
        shown = [starts[0]] + ([starts[-1]] if len(starts) > 1 else [])
        for start in shown:
            ranges.append((start - ctx, min(group["spans"][start], start + BLOCK_AFTER)))
        plan.append((index, text, group, shown))
    lines = wanted_lines(path, ranges)
    out.add()
    for index, text, group, shown in plan:
        starts = group["starts"]
        listing = ", ".join(map(str, starts[:8])) + (f", ... last {starts[-1]}" if len(starts) > 8 else "")
        out.add(f"[{index}] {label} x{group['count']} at lines {listing}")
        out.add(f"    pattern: {text}")
        for which, start in zip(("first", "last"), shown):
            end = min(group["spans"][start], start + BLOCK_AFTER)
            hidden = group["spans"][start] - end
            out.add(f"  -- {which} occurrence, line {start} --")
            show(out, lines, start - ctx, end, mark=start)
            if hidden > 0:
                out.add(f"  ... {hidden} more lines of this record (use --line {start} --ctx {BLOCK_AFTER + 20})")
        out.add()
    if len(ordered) > max_groups:
        out.add(f"{len(ordered) - max_groups} more distinct {label} patterns not shown (--grep to look for them).")
    out.add("Occurrences not shown differ only in what the pattern masks (numbers, ids). Raw lines: --grep REGEX or --line N.")


def grep(path: Path, pattern: str, ctx: int, max_hits: int, out: Cap) -> None:
    regex = re.compile(pattern)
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
        show(out, lines, first - ctx, min(last, first + BLOCK_AFTER), mark=first)
    if count > len(hits):
        out.add(f"... {count - len(hits)} more matches (raise --max-hits or narrow the regex)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    parser.add_argument("--grep")
    parser.add_argument("--line", type=int)
    parser.add_argument("--tail", type=int)
    parser.add_argument("--ctx", type=int)
    parser.add_argument("--max-groups", type=int, default=8)
    parser.add_argument("--max-hits", type=int, default=10)
    parser.add_argument("--max-chars", type=int, default=8000)
    args = parser.parse_args()
    if not args.file.is_file():
        print(f"logdig: no such file: {args.file}", file=sys.stderr)
        return 2
    out = Cap(args.max_chars)
    if args.line is not None:
        ctx = 15 if args.ctx is None else args.ctx
        show(out, wanted_lines(args.file, [(args.line - ctx, args.line + ctx)]), args.line - ctx, args.line + ctx, mark=args.line)
    elif args.tail is not None:
        tail = deque(numbered(args.file), maxlen=args.tail)
        show(out, dict(tail), tail[0][0] if tail else 1, tail[-1][0] if tail else 0)
    elif args.grep:
        grep(args.file, args.grep, 3 if args.ctx is None else args.ctx, args.max_hits, out)
    else:
        digest(args.file, 3 if args.ctx is None else args.ctx, args.max_groups, out)
    print(out.render())
    return 0


if __name__ == "__main__":
    sys.exit(main())
