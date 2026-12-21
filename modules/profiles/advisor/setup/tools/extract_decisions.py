#!/usr/bin/python3
"""Deterministic extractor of owner decision events from Claude Code session archives.

Reads session JSONL files (projects archive, extra directories, export zips) line by line
and writes one JSON event per line to data/decisions.jsonl. No LLM is involved.
Message content is never printed to stdout: only counts. Raw output stays in the data dir (gitignored): $ADVISOR_DATA, else <profile dir>/data (see advisor_profile.py).
"""
import argparse
import collections
import datetime
import glob
import hashlib
import json
import os
import random
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from advisor_profile import data_dir  # noqa: E402

DATA = data_dir()
STATE_VERSION = 3

OWNER_CAP = 1500
ASSISTANT_CAP = 800
INTERRUPT_PREFIX = "[Request interrupted by user"

SYSTEM_REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)
CAVEAT_RE = re.compile(r"<local-command-caveat>.*?</local-command-caveat>", re.DOTALL)
SKIP_PREFIXES = (
    "<command-name>", "<command-message>", "<command-args>", "<local-command-",
    "<bash-input>", "<bash-stdout>", "<bash-stderr>", "<task-notification",
    "This session is being continued", "<artifact-content", "Caveat:", "Base directory for this skill",
)
# Markers of disagreement or redirection (Polish and English), matched on lower-cased text.
CORRECTION_MARKERS = [
    r"^nie\b", r"\bnie tak\b", r"\bnie o to\b", r"\bnie rób\b", r"\bnie chcę\b", r"\bnie chce\b",
    r"\bnie zgadzam\b", r"\bstop\b", r"\bczekaj\b", r"\bpoczekaj\b", r"\bźle\b", r"\bzle\b",
    r"\bzamiast\b", r"\ba nie\b", r"\bwróć\b", r"\bcofnij\b", r"\brevert\b", r"\bundo\b",
    r"^wait\b", r"^no[,. ]", r"^nope\b", r"\binstead\b", r"\bdon'?t\b", r"\bdo not\b",
    r"\bnot like that\b", r"\bthat'?s wrong\b", r"\bwrong\b",
]
CORRECTION_RE = [re.compile(p) for p in CORRECTION_MARKERS]
OPTION_LINE_RE = re.compile(r"^\s*(?:[-*]\s+|\d+[.)]\s+|[A-Da-d][.)]\s+|\*\*(?:opcja|option|wariant)\b)", re.IGNORECASE)


def cap(text, limit):
    text = text or ""
    return text if len(text) <= limit else text[:limit]


def tail_cap(text, limit):
    text = text or ""
    return text if len(text) <= limit else text[-limit:]


def make_id(*parts):
    h = hashlib.sha1("\x1f".join(str(p) for p in parts).encode("utf-8", "replace"))
    return h.hexdigest()[:16]


def normalize_project(raw):
    """Turn a Claude project directory name (cwd with dashes) into a short project name."""
    name = raw or "unknown"
    if "Claude-scratch" in name or "claude-scratch" in name:
        return "claude-scratch"
    for marker in ("--claude-worktrees", "--worktrees", "-worktrees-"):
        if marker in name:
            name = name.split(marker)[0]
    prefix = "-home-socratex-PhpstormProjects-"
    if name.startswith(prefix):
        name = name[len(prefix):]
    elif name.startswith("-home-socratex-"):
        name = name[len("-home-socratex-"):]
    elif name == "-home-socratex":
        name = "home"
    return name.strip("-") or "unknown"


def encode_cwd(cwd):
    return re.sub(r"[^A-Za-z0-9]", "-", cwd or "")


def owner_text_of(rec):
    """Return (text, is_interrupt) for a genuine owner message, or (None, False)."""
    if rec.get("isMeta") or rec.get("isSidechain"):
        return None, False
    if rec.get("turnOrigin") not in (None, "human"):
        return None, False
    origin = rec.get("origin")
    if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
        return None, False
    if rec.get("promptSource") == "system":
        return None, False
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None, False
        text = "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    else:
        return None, False
    text = CAVEAT_RE.sub("", SYSTEM_REMINDER_RE.sub("", text)).strip()
    if not text:
        return None, False
    if text.startswith(INTERRUPT_PREFIX):
        return text, True
    if text.startswith(SKIP_PREFIXES):
        return None, False
    return text, False


def assistant_blocks(rec):
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, list):
        return [b for b in content if isinstance(b, dict)]
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return []


def tool_result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def correction_markers(text):
    low = text.lower()
    return [rx.pattern for rx in CORRECTION_RE if rx.search(low)]


def marker_position(text, patterns):
    low = text.lower()
    pos = [m.start() for p in patterns for m in [re.search(p, low)] if m]
    return min(pos) if pos else None


def ends_with_proposal(text):
    """Heuristic: assistant text ends with a question or presents a list of options."""
    stripped = (text or "").strip()
    if not stripped:
        return False
    if stripped.endswith("?"):
        return True
    last_lines = [ln for ln in stripped.splitlines() if ln.strip()][-6:]
    return sum(1 for ln in last_lines if OPTION_LINE_RE.match(ln)) >= 2


def parse_ask_answers(tool_input, result_block, tur):
    """Yield (question dict, answer string, notes) for each question of an AskUserQuestion call."""
    answers = tur.get("answers") if isinstance(tur, dict) else None
    annotations = tur.get("annotations") if isinstance(tur, dict) else None
    out = []
    for q in (tool_input or {}).get("questions", []) or []:
        qtext = q.get("question", "")
        ans = None
        notes = ""
        if isinstance(answers, dict) and qtext in answers:
            ans = answers[qtext]
        if isinstance(annotations, dict) and isinstance(annotations.get(qtext), dict):
            notes = annotations[qtext].get("notes") or ""
        if ans is None:
            m = re.search(re.escape('"' + qtext + '"="') + r'(.*?)"(?:, "|\. |$)', tool_result_text(result_block), re.DOTALL)
            if m:
                ans = m.group(1)
        out.append((q, ans, notes))
    return out


def parse_plan_result(result_block):
    text = tool_result_text(result_block)
    low = text.lower()
    rejected = bool(result_block.get("is_error")) or "doesn't want to proceed" in low or "was rejected" in low
    feedback = ""
    m = re.search(r"the user said:\s*(.*)", text, re.DOTALL | re.IGNORECASE)
    if m:
        feedback = m.group(1).strip()
    elif not rejected:
        m = re.search(r"feedback[^:\n]*:\s*(.*)", text, re.DOTALL | re.IGNORECASE)
        if m:
            feedback = m.group(1).strip()
    return ("rejected" if rejected else "accepted"), feedback


def extract_events(lines, session_id, project, source):
    """Walk the records of one session and return its events (without the split field)."""
    events = []
    pending = {}  # tool_use id -> (name, input)
    last_text = ""
    last_assistant_was_text = False
    tools_since = []
    seen_assistant = False
    prev_interrupt = False
    newest_cwd = None
    cur_session = session_id

    def base(ts, kind, confidence, ctx, owner, **extra):
        ev = {
            "id": None, "session_id": cur_session, "project": project, "source": source, "ts": ts,
            "kind": kind, "confidence": confidence, "assistant_context": cap(ctx, ASSISTANT_CAP),
            "owner_text": cap(owner, OWNER_CAP), "options": None, "answer": None,
            "has_paste": "<pasted_content" in (owner or ""),
        }
        ev.update(extra)
        return ev

    for line in lines:
        if '"type":"user"' not in line and '"type":"assistant"' not in line \
                and '"type": "user"' not in line and '"type": "assistant"' not in line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        rtype = rec.get("type")
        if rtype not in ("user", "assistant") or rec.get("isSidechain"):
            continue
        if rec.get("sessionId"):
            cur_session = rec["sessionId"]
        if rec.get("cwd"):
            newest_cwd = rec["cwd"]
        ts = rec.get("timestamp")

        if rtype == "assistant":
            seen_assistant = True
            for b in assistant_blocks(rec):
                if b.get("type") == "text" and b.get("text", "").strip():
                    last_text = b["text"]
                    last_assistant_was_text = True
                elif b.get("type") == "tool_use":
                    last_assistant_was_text = False
                    name = b.get("name", "")
                    if name not in tools_since:
                        tools_since.append(name)
                    if name in ("AskUserQuestion", "ExitPlanMode"):
                        pending[b.get("id")] = (name, b.get("input") or {})
            continue

        content = (rec.get("message") or {}).get("content")
        if isinstance(content, list):
            results = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"]
            for b in results:
                call = pending.pop(b.get("tool_use_id"), None)
                if not call:
                    continue
                name, tinput = call
                tur = rec.get("toolUseResult")
                if name == "AskUserQuestion":
                    for q, ans, notes in parse_ask_answers(tinput, b, tur):
                        if ans is None:
                            continue
                        labels = [o.get("label", "") for o in q.get("options", []) or []]
                        parts = [p.strip() for p in str(ans).split(",")] if q.get("multiSelect") else [str(ans)]
                        free = any(p not in labels for p in parts)
                        owner = str(ans) + (("\n[notes] " + notes) if notes else "")
                        ev = base(ts, "question", "high", last_text, owner,
                                  options=[{"label": o.get("label"), "description": o.get("description")}
                                           for o in q.get("options", []) or []],
                                  answer=str(ans), question=q.get("question"), header=q.get("header"),
                                  multi_select=bool(q.get("multiSelect")), answer_is_free_text=free,
                                  notes=notes)
                        ev["id"] = make_id("question", ts, q.get("question"), ans)
                        events.append(ev)
                elif name == "ExitPlanMode":
                    status, feedback = parse_plan_result(b)
                    plan = tinput.get("plan", "")
                    ev = base(ts, "plan_review", "high", plan, feedback, answer=status,
                              plan_chars=len(plan))
                    ev["id"] = make_id("plan_review", ts, status, feedback, plan[:200])
                    events.append(ev)
            if results:
                continue

        text, is_interrupt = owner_text_of(rec)
        if text is None:
            continue
        ctx = last_text if seen_assistant else ""
        ev = None
        if is_interrupt:
            ev = base(ts, "correction", "high", ctx, text, tools_before=list(tools_since),
                      matched_markers=["interrupt"], interrupt=True)
        elif seen_assistant:
            markers = correction_markers(text)
            if prev_interrupt or markers:
                if prev_interrupt:
                    conf = "medium"
                else:
                    pos = marker_position(text, markers)
                    conf = "medium" if pos is not None and pos <= 60 else "low"
                ev = base(ts, "correction", conf, ctx, text, tools_before=list(tools_since),
                          matched_markers=markers or ["after_interrupt"], interrupt=False)
            elif last_assistant_was_text and ends_with_proposal(last_text) and len(text) <= 1200:
                ev = base(ts, "redirect", "low", ctx, text, tools_before=list(tools_since))
        if ev:
            ev["id"] = make_id(ev["kind"], ts, text[:300])
            events.append(ev)
        prev_interrupt = is_interrupt
        last_text = last_text  # assistant context stays until the next assistant text
        tools_since = []
        last_assistant_was_text = False
        seen_assistant = seen_assistant
    return events, cur_session, newest_cwd


def source_files(extra_root, zip_glob, projects_glob):
    """Yield (key, source, project_hint, opener, size, mtime) for every session file."""
    for path in sorted(glob.glob(projects_glob)):
        if os.sep + "subagents" + os.sep in path:
            continue
        st = os.stat(path)
        yield path, "projects", os.path.basename(os.path.dirname(path)), None, st.st_size, st.st_mtime
    if os.path.isdir(extra_root):
        for dirpath, dirnames, filenames in os.walk(extra_root):
            dirnames[:] = [d for d in dirnames if d != "subagents"]
            for fn in sorted(filenames):
                if fn.endswith(".jsonl"):
                    path = os.path.join(dirpath, fn)
                    st = os.stat(path)
                    parent = os.path.basename(dirpath)
                    hint = parent if parent.startswith("-") else None
                    yield path, "extra", hint, None, st.st_size, st.st_mtime
    for zpath in sorted(glob.glob(zip_glob)):
        try:
            zf = zipfile.ZipFile(zpath)
        except zipfile.BadZipFile:
            continue
        st = os.stat(zpath)
        for info in zf.infolist():
            if re.fullmatch(r"[0-9a-fA-F-]{36}\.jsonl", info.filename):
                yield zpath + "#" + info.filename, "zip", None, (zpath, info.filename), st.st_size, st.st_mtime


def read_lines(path, opener):
    if opener:
        with zipfile.ZipFile(opener[0]) as zf, zf.open(opener[1]) as fh:
            for raw in fh:
                yield raw.decode("utf-8", "replace")
    else:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                yield line


def parse_ts(ts):
    try:
        return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def assign_split(events, holdout_days):
    stamps = [parse_ts(e["ts"]) for e in events]
    stamps = [s for s in stamps if s]
    if not stamps:
        for e in events:
            e["split"] = "train"
        return None
    cutoff = max(stamps) - datetime.timedelta(days=holdout_days)
    for e in events:
        t = parse_ts(e["ts"])
        e["split"] = "eval" if t and t > cutoff else "train"
    return cutoff


def build(args, data_dir=None, projects_glob=None, zip_glob=None):
    data_dir = Path(data_dir or DATA)
    data_dir.mkdir(parents=True, exist_ok=True)
    projects_glob = projects_glob or os.path.expanduser("~/.claude/projects/*/*.jsonl")
    zip_glob = zip_glob or os.path.expanduser("~/Downloads/session-export-*.zip")
    state_path = data_dir / "extract_state.json"
    state = {"version": STATE_VERSION, "files": {}}
    if not args.rebuild and state_path.exists():
        try:
            loaded = json.loads(state_path.read_text())
            if loaded.get("version") == STATE_VERSION:
                state = loaded
        except ValueError:
            pass
    new_files = {}
    skipped = parsed = 0
    for key, source, hint, opener, size, mtime in source_files(str(data_dir / "sources"), zip_glob, projects_glob):
        cached = state["files"].get(key)
        if cached and cached["size"] == size and cached["mtime"] == mtime:
            new_files[key] = cached
            skipped += 1
            continue
        stem = os.path.basename(key.split("#")[-1])[:-6]
        events, sid, cwd = extract_events(read_lines(key, opener), stem, normalize_project(hint), source)
        if hint is None:
            proj = normalize_project(encode_cwd(cwd)) if cwd else normalize_project(os.path.basename(os.path.dirname(key)))
            for e in events:
                e["project"] = proj
        new_files[key] = {"size": size, "mtime": mtime, "session_id": stem, "source": source, "events": events}
        parsed += 1
    state["files"] = new_files
    state_path.write_text(json.dumps(state, ensure_ascii=False))

    unique = {}
    sessions = set()
    for entry in new_files.values():
        sessions.add(entry["session_id"])
        for e in entry["events"]:
            unique.setdefault(e["id"], dict(e))
    events = sorted(unique.values(), key=lambda e: (e["ts"] or "", e["id"]))
    assign_split(events, args.holdout_days)
    with open(data_dir / "decisions.jsonl", "w", encoding="utf-8") as fh:
        for e in events:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    return events, sessions, parsed, skipped


def write_sample(events, n, path, seed=7):
    rng = random.Random(seed)
    by_kind = collections.defaultdict(list)
    for e in events:
        by_kind[e["kind"]].append(e)
    for k in by_kind:
        rng.shuffle(by_kind[k])
    picked = []
    kinds = sorted(by_kind)
    while len(picked) < n and any(by_kind[k] for k in kinds):
        for k in kinds:
            if by_kind[k] and len(picked) < n:
                picked.append(by_kind[k].pop())
    out = ["# Decision sample (private, do not commit)\n"]
    for i, e in enumerate(picked, 1):
        out.append(f"## {i}. {e['kind']} ({e['confidence']}) - {e['project']} - {e['ts']} - {e['split']}")
        out.append(f"session `{e['session_id']}` source `{e['source']}` paste `{e['has_paste']}`\n")
        if e.get("tools_before"):
            out.append(f"Tools before: {', '.join(e['tools_before'])}\n")
        out.append("**Assistant context:**\n\n> " + (e["assistant_context"] or "").replace("\n", "\n> ") + "\n")
        if e.get("options"):
            out.append("**Question:** " + str(e.get("question")) + "\n")
            for o in e["options"]:
                out.append(f"- {o['label']}: {o.get('description')}")
            out.append("")
        out.append("**Owner:**\n\n> " + (e["owner_text"] or "").replace("\n", "\n> ") + "\n")
    Path(path).write_text("\n".join(out), encoding="utf-8")


def print_stats(events, sessions, parsed, skipped):
    print(f"events: {len(events)}  sessions: {len(sessions)}  files parsed: {parsed}  cached: {skipped}")
    for title, key in (("per kind", "kind"), ("per source", "source"), ("per split", "split")):
        print(title + ": " + ", ".join(f"{k}={v}" for k, v in collections.Counter(e[key] for e in events).most_common()))
    print("per project (top 15):")
    for k, v in collections.Counter(e["project"] for e in events).most_common(15):
        print(f"  {k}: {v}")
    stamps = sorted(e["ts"] for e in events if e["ts"])
    if stamps:
        print(f"date range: {stamps[0][:10]} .. {stamps[-1][:10]}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sample", type=int, default=0, help="write N random events to data/sample.md")
    ap.add_argument("--holdout-days", type=int, default=14)
    ap.add_argument("--rebuild", action="store_true", help="ignore the incremental cache")
    ap.add_argument("--force", action="store_true", help="overwrite decisions.jsonl even when an ingest ledger exists (drops batch/device fields)")
    args = ap.parse_args(argv)
    if (DATA / "ingest_ledger.json").exists() and not args.force:
        raise SystemExit("data/ingest_ledger.json exists: use tools/ingest.py. Pass --force to overwrite decisions.jsonl (drops batch, device and promoted splits).")
    events, sessions, parsed, skipped = build(args)
    if args.sample:
        write_sample(events, args.sample, DATA / "sample.md")
    print_stats(events, sessions, parsed, skipped)
    return 0


if __name__ == "__main__":
    sys.exit(main())
