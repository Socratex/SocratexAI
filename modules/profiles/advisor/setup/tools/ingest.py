#!/usr/bin/python3
"""Batch ingest of session archives into <data dir>/decisions.jsonl, tracked by data/ingest_ledger.json.
Data dir: $ADVISOR_DATA, else <profile dir>/data.

Each run of `ingest` is one batch: only sessions not yet in the ledger or decisions.jsonl are parsed
with the extractor from extract_decisions.py. New events get split="eval_next" (predict blind first),
`promote` flips them to "train" after evaluation. Message content is never printed: only counts.
"""
import argparse
import collections
import datetime
import json
import os
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract_decisions as ex  # noqa: E402 (ex.DATA is <data dir>)

LEGACY_BATCH = "b000"
LEGACY_DEVICE = "legacy"
DEFAULT_PATHS = {"projects": "~/.claude/projects"}
SESSION_ZIP_RE = re.compile(r"(?:.*/)?[0-9a-fA-F-]{36}\.jsonl")


def ledger_path(data_dir):
    return Path(data_dir) / "ingest_ledger.json"


def decisions_path(data_dir):
    return Path(data_dir) / "decisions.jsonl"


def load_ledger(data_dir):
    p = ledger_path(data_dir)
    if p.exists():
        return json.loads(p.read_text())
    return {"batches": []}


def save_ledger(data_dir, ledger):
    ledger_path(data_dir).write_text(json.dumps(ledger, ensure_ascii=False, indent=1))


def load_events(data_dir):
    p = decisions_path(data_dir)
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def write_events(data_dir, events):
    p = decisions_path(data_dir)
    tmp = p.with_suffix(".jsonl.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        for e in events:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    os.replace(tmp, p)


def migrate_legacy(events, ledger):
    """Mark events without a batch as legacy (b000). Returns True when anything changed."""
    old = [e for e in events if "batch" not in e]
    if not old:
        return False
    for e in old:
        e["batch"] = LEGACY_BATCH
        e["device"] = LEGACY_DEVICE
    if not any(b["batch_id"] == LEGACY_BATCH for b in ledger["batches"]):
        stamps = sorted(e["ts"][:10] for e in old if e.get("ts"))
        ledger["batches"].insert(0, {
            "batch_id": LEGACY_BATCH, "source": "legacy", "device": LEGACY_DEVICE,
            "ingested_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "date_min": stamps[0] if stamps else None, "date_max": stamps[-1] if stamps else None,
            "sessions_added": len({e["session_id"] for e in old}),
            "events_added": dict(collections.Counter(e["kind"] for e in old)),
            "session_ids": sorted({e["session_id"] for e in old}), "state": "promoted",
        })
    return True


def next_batch_id(ledger):
    nums = [int(b["batch_id"][1:]) for b in ledger["batches"]]
    return "b%03d" % (max(nums) + 1 if nums else 1)


def iter_sessions(path):
    """Yield (session_id, hint, lines_iterable_factory) for every session file under a dir or zip."""
    path = os.path.expanduser(str(path))
    if os.path.isdir(path):
        for dirpath, dirnames, filenames in os.walk(path):
            dirnames[:] = sorted(d for d in dirnames if d != "subagents")
            for fn in sorted(filenames):
                if fn.endswith(".jsonl"):
                    full = os.path.join(dirpath, fn)
                    parent = os.path.basename(dirpath)
                    yield fn[:-6], (parent if parent.startswith("-") else None), (lambda f=full: ex.read_lines(f, None))
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            names = [i.filename for i in zf.infolist() if SESSION_ZIP_RE.fullmatch(i.filename)]
        for name in sorted(names):
            stem = os.path.basename(name)[:-6]
            yield stem, None, (lambda z=path, n=name: ex.read_lines(z, (z, n)))
    else:
        raise SystemExit("path is neither a directory nor a zip: " + path)


def collect_new(path, source, known, since):
    """Parse sessions not in `known`; return (events, session_ids, skipped_known, skipped_old)."""
    events, sessions, skipped_known, skipped_old = [], [], 0, 0
    seen_ids = set()
    for stem, hint, lines in iter_sessions(path):
        if stem in known:
            skipped_known += 1
            continue
        evs, _sid, cwd = ex.extract_events(lines(), stem, ex.normalize_project(hint), source)
        if hint is None:
            proj = ex.normalize_project(ex.encode_cwd(cwd)) if cwd else "unknown"
            for e in evs:
                e["project"] = proj
        if not evs:
            continue
        if since and max((e["ts"] or "")[:10] for e in evs) < since:
            skipped_old += 1
            continue
        if stem in seen_ids:
            continue
        seen_ids.add(stem)
        sessions.append(stem)
        events.extend(evs)
    return events, sessions, skipped_known, skipped_old


def run_ingest(data_dir, source, device, path, since, dry_run):
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    ledger = load_ledger(data_dir)
    events = load_events(data_dir)
    migrated = migrate_legacy(events, ledger)
    known = {e["session_id"] for e in events}
    for b in ledger["batches"]:
        known.update(b.get("session_ids", []))
    existing_ids = {e["id"] for e in events}

    new_events, sessions, skipped_known, skipped_old = collect_new(path, source, known, since)
    unique = {}
    for e in new_events:
        if e["id"] not in existing_ids:
            unique.setdefault(e["id"], e)
    new_events = sorted(unique.values(), key=lambda e: (e["ts"] or "", e["id"]))
    kinds = dict(collections.Counter(e["kind"] for e in new_events))
    stamps = sorted(e["ts"][:10] for e in new_events if e.get("ts"))
    summary = {
        "sessions_added": len(sessions), "events_added": kinds,
        "date_min": stamps[0] if stamps else None, "date_max": stamps[-1] if stamps else None,
        "skipped_known": skipped_known, "skipped_old": skipped_old,
    }
    if dry_run:
        return None, summary
    if not new_events:
        if migrated:
            write_events(data_dir, events)
            save_ledger(data_dir, ledger)
        return None, summary
    batch_id = next_batch_id(ledger)
    for e in new_events:
        e["split"] = "eval_next"
        e["batch"] = batch_id
        e["device"] = device
    if migrated:
        write_events(data_dir, events)
    with open(decisions_path(data_dir), "a", encoding="utf-8") as fh:
        for e in new_events:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    ledger["batches"].append({
        "batch_id": batch_id, "source": source, "device": device,
        "ingested_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "date_min": summary["date_min"], "date_max": summary["date_max"],
        "sessions_added": len(sessions), "events_added": kinds,
        "session_ids": sorted(sessions), "state": "pending-eval",
    })
    save_ledger(data_dir, ledger)
    return batch_id, summary


def run_promote(data_dir, batch_id):
    data_dir = Path(data_dir)
    ledger = load_ledger(data_dir)
    entry = next((b for b in ledger["batches"] if b["batch_id"] == batch_id), None)
    if entry is None:
        raise SystemExit("unknown batch: " + batch_id)
    events = load_events(data_dir)
    flipped = 0
    for e in events:
        if e.get("batch") == batch_id and e.get("split") == "eval_next":
            e["split"] = "train"
            flipped += 1
    write_events(data_dir, events)
    entry["state"] = "promoted"
    entry["promoted_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    save_ledger(data_dir, ledger)
    return flipped


def format_status(ledger):
    rows = [("batch", "device", "source", "dates", "events", "state")]
    for b in ledger["batches"]:
        dates = "%s..%s" % (b.get("date_min") or "-", b.get("date_max") or "-")
        rows.append((b["batch_id"], b["device"], b["source"], dates, str(sum(b["events_added"].values())), b["state"]))
    widths = [max(len(r[i]) for r in rows) for i in range(6)]
    return "\n".join("  ".join(c.ljust(widths[i]) for i, c in enumerate(r)).rstrip() for r in rows)


def main(argv=None, data_dir=None):
    data_dir = data_dir or ex.DATA
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("status", "promote"):
        ap = argparse.ArgumentParser(prog="ingest.py " + argv[0])
        if argv[0] == "promote":
            ap.add_argument("--batch", required=True)
        args = ap.parse_args(argv[1:])
        if argv[0] == "status":
            print(format_status(load_ledger(data_dir)))
        else:
            print("promoted %s: %d events now split=train" % (args.batch, run_promote(data_dir, args.batch)))
        return 0
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", required=True)
    ap.add_argument("--device", required=True, help="free label, e.g. laptop, account2")
    ap.add_argument("--path", help="directory or zip (default for source=projects: ~/.claude/projects)")
    ap.add_argument("--since", help="YYYY-MM-DD: skip sessions whose last event is older")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    path = args.path or DEFAULT_PATHS.get(args.source)
    if not path:
        ap.error("--path is required for source " + args.source)
    if args.since:
        datetime.date.fromisoformat(args.since)
    batch_id, s = run_ingest(data_dir, args.source, args.device, path, args.since, args.dry_run)
    tag = "dry-run" if args.dry_run else (batch_id or "no new sessions")
    print("%s: sessions=%d events=%d (%s) dates=%s..%s skipped_known=%d skipped_old=%d" % (
        tag, s["sessions_added"], sum(s["events_added"].values()),
        ", ".join("%s=%d" % kv for kv in s["events_added"].items()) or "-",
        s["date_min"] or "-", s["date_max"] or "-", s["skipped_known"], s["skipped_old"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
