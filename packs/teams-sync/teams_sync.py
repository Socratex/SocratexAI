"""`sox pack run teams-sync ...`: read helper and control for the local Teams archive (status, show, find, fetch, run, launch).

Archive root: <SocratexAI>/local/teams (override: SOX_TEAMS_ROOT). Archive text is printed only when asked for.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cdp as cdp_mod  # noqa: E402
from store import Store, read_jsonl  # noqa: E402


def archive_root() -> Path:
    return Path(os.environ.get("SOX_TEAMS_ROOT") or HERE.parents[1] / "local" / "teams")


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- status
def cmd_status(root: Path, args: argparse.Namespace) -> int:
    try:
        status = json.loads((root / "_state" / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        status = {}
    alive = bool(status.get("pid")) and pid_alive(int(status["pid"]))
    port = cdp_mod.attach_state()
    print(f"daemon: {'running' if alive else 'not running'}")
    print(f"teams: {'attached' if alive and status.get('state') == 'attached' else status.get('state', 'waiting') if alive else port}")
    if port == "no_debug_port":
        print("Teams runs without debug port (start it with: sox pack run teams-sync launch --restart)")
    print(f"last captured: {status.get('last_capture') or 'nothing yet'}")
    counts = status.get("counts") or {}
    print(f"events this run: net={counts.get('net', 0)} dom={counts.get('dom', 0)}")
    if status.get("degraded"):
        print("parser degraded (unknown payload shapes in _state/unknown-shapes.log; DOM fallback keeps capturing)")
    for err in status.get("errors") or []:
        print(f"error: {err}")
    if status.get("retry_queue"):
        print(f"write retry queue: {status['retry_queue']}")
    return 0


# ---------------------------------------------------------------- show / find
def day_range(args: argparse.Namespace) -> list[str]:
    if args.date:
        return [args.date]
    if args.from_ or args.to:
        start = date.fromisoformat(args.from_ or args.to)
        end = date.fromisoformat(args.to or args.from_)
        return [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
    return [date.today().isoformat()]


def pick(store: Store, query: str) -> Any:
    matches = store.resolve_conv(query)
    if not matches:
        print(f"no conversation matches '{query}'", file=sys.stderr)
        return None
    if len(matches) > 1:
        print(f"'{query}' is ambiguous, candidates:", file=sys.stderr)
        for m in matches:
            print(f"  {m.folder.name}   ({m.title or 'no title'})", file=sys.stderr)
        return None
    return matches[0]


def cmd_show(root: Path, args: argparse.Namespace) -> int:
    store = Store(root)
    state = pick(store, args.who)
    if state is None:
        return 2
    shown = False
    for day in day_range(args):
        path = state.folder / f"{day}.md"
        if path.exists():
            print(path.read_text(encoding="utf-8"))
            shown = True
        for tr in sorted((state.folder / "transcripts").glob(f"{day}-*.md")):
            print(tr.read_text(encoding="utf-8"))
            shown = True
    if not shown:
        print(f"nothing archived for {state.folder.name} in the requested days", file=sys.stderr)
    return 0 if shown else 1


def cmd_find(root: Path, args: argparse.Namespace) -> int:
    store = Store(root)
    store.load_all()
    needle = args.text.lower()
    first = (date.today() - timedelta(days=args.days)).isoformat() if args.days else ""
    scope = [pick(store, args.chat)] if args.chat else list(store.convs.values())
    if args.chat and scope[0] is None:
        return 2
    hits = 0
    for state in scope:
        for path in sorted(state.folder.glob("*.jsonl")):
            if path.stem < first:
                continue
            for ev in read_jsonl(path):
                text = ev.get("text") or ev.get("name") or ""
                if ev.get("kind") in ("message", "edit", "attachment") and needle in text.lower():
                    i = text.lower().index(needle)
                    snippet = text[max(0, i - 40): i + len(needle) + 40].replace("\n", " ")
                    print(f"{state.folder.name}/{path.name}\t{ev['mid']}\t{snippet}")
                    hits += 1
    return 0 if hits else 1


# ---------------------------------------------------------------- fetch
def cmd_fetch(root: Path, args: argparse.Namespace) -> int:
    from daemon import load_config
    from fetcher import Fetcher

    store = Store(root)
    store.load_all()
    matches = store.resolve_conv(args.conversation)
    if len(matches) != 1:
        print("conversation_not_found" if not matches else "conversation_ambiguous: " + ", ".join(m.folder.name for m in matches), file=sys.stderr)
        return 2
    state = matches[0]
    marks = {i: e for (m, i), e in state.attachments.items() if m == args.message_id}
    if not marks:
        print("no_marker: no attachment marker for that message", file=sys.stderr)
        return 2
    wanted = [args.index] if args.index is not None else sorted(marks)
    if all(i in marks and marks[i].get("status") == "fetched" and (root / marks[i]["path"]).exists() for i in wanted):
        for i in wanted:
            print(f"already fetched: {root / marks[i]['path']}")
        return 0  # idempotent: does not touch Teams
    if not args.yes:
        print("consent_required: fetch moves the visible Teams window (conversation switch, scrolling). "
              "Ask the owner once per session in chat; after their yes run again with --yes", file=sys.stderr)
        return 4
    try:
        page = cdp_mod.require_attached()
    except cdp_mod.NotAttached as exc:
        print(exc.code, file=sys.stderr)
        print(f"start Teams with the debug port: {cdp_mod.default_launcher_hint()}", file=sys.stderr)
        return 3
    caller = os.environ.get("SOX_CALLER", "cli")
    request = {"op": "fetch", "conv": state.conv, "mid": args.message_id, "indices": [args.index] if args.index is not None else None,
               "force": args.force, "caller": caller}
    sock_path = root / "_state" / "daemon.sock"
    result: dict[str, Any] | None = None
    if sock_path.exists():
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(900)
                sock.connect(str(sock_path))
                sock.sendall((json.dumps(request) + "\n").encode())
                for line in sock.makefile("r", encoding="utf-8"):
                    msg = json.loads(line)
                    if "say" in msg:
                        print(msg["say"])
                    if "result" in msg:
                        result = msg["result"]
        except (OSError, ValueError):
            result = None
    if result is None:  # no daemon: run the fetch in this process over its own CDP session
        cdp = cdp_mod.Cdp.connect(page)
        try:
            result = Fetcher(store, cdp, root / "_state", load_config(root / "_state")).run(
                state.conv, args.message_id, [args.index] if args.index is not None else None, args.force, caller)
        finally:
            cdp.close()
    for item in result.get("items", []):
        where = root / item["path"] if item.get("path") else item.get("reason")
        print(f"{item['index']}: {item['status']} {where}")
    if not result.get("ok"):
        print(result.get("code", "failed"), file=sys.stderr)
    return 0 if result.get("ok") else 4


# ---------------------------------------------------------------- run / launch
def cmd_run(root: Path, args: argparse.Namespace) -> int:
    import daemon

    return daemon.main(root)


def cmd_launch(root: Path, args: argparse.Namespace) -> int:
    print(cdp_mod.launch(restart=args.restart))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="sox pack run teams-sync", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="daemon, attach state, last capture, counts")
    show = sub.add_parser("show", help="print the rendered conversation (default: today)")
    show.add_argument("who")
    show.add_argument("--today", action="store_true")
    show.add_argument("--date")
    show.add_argument("--from", dest="from_")
    show.add_argument("--to")
    find = sub.add_parser("find", help="plain text search in the archive")
    find.add_argument("text")
    find.add_argument("--chat")
    find.add_argument("--days", type=int)
    fetch = sub.add_parser("fetch", help="download media of a message on demand (moves the Teams view)")
    fetch.add_argument("conversation")
    fetch.add_argument("message_id")
    fetch.add_argument("--index", type=int)
    fetch.add_argument("--all", action="store_true")
    fetch.add_argument("--yes", action="store_true", help="the owner agreed that Teams may be moved (agent: ask once per session)")
    fetch.add_argument("--force", action="store_true", help="fetch even during a call or meeting")
    sub.add_parser("run", help="foreground daemon (what the service runs)")
    launch = sub.add_parser("launch", help="start Teams with the debug port")
    launch.add_argument("--restart", action="store_true", help="close a Teams that runs without the port first")
    return ap


COMMANDS = {"status": cmd_status, "show": cmd_show, "find": cmd_find, "fetch": cmd_fetch, "run": cmd_run, "launch": cmd_launch}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    return COMMANDS[args.cmd](archive_root(), args)


if __name__ == "__main__":
    sys.exit(main())
