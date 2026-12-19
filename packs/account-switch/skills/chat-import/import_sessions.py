#!/usr/bin/env python3
import argparse, glob, json, os, re, sys, uuid, zipfile
from pathlib import Path

HOME = str(Path.home())
PROJECTS = Path(HOME) / ".claude" / "projects"
STORE = Path(HOME) / ".config" / "Claude" / "claude-code-sessions"


def enc(cwd):
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


def account_dir():
    recs = sorted(STORE.glob("*/*/local_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not recs:
        sys.exit("Brak rekordów sesji w " + str(STORE))
    return recs[0].parent


def known_cli_ids(acc):
    ids = set()
    for p in acc.glob("local_*.json"):
        try:
            ids.add(json.loads(p.read_text()).get("cliSessionId"))
        except Exception:
            pass
    return ids


def load(z):
    names = z.namelist()
    meta = json.loads(z.read("metadata.json").decode().replace("<home>", HOME))
    cli = meta["cliSessionId"]
    title = meta.get("title")
    for n in names:
        if n.endswith("custom-title.json"):
            title = json.loads(z.read(n)).get("customTitle") or title
    return meta, cli, title, names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("zips", nargs="*")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    zips = a.zips or sorted(glob.glob(HOME + "/Downloads/session-export-*.zip"))
    if not zips:
        sys.exit("Brak zipów session-export-*.zip")
    acc = account_dir()
    known = known_cli_ids(acc)
    now = int(__import__("time").time() * 1000)
    print(f"Katalog konta: {acc}")
    for zp in zips:
        with zipfile.ZipFile(zp) as z:
            meta, cli, title, names = load(z)
            cwd = meta["cwd"]
            dest = PROJECTS / enc(cwd) / f"{cli}.jsonl"
            exists = cli in known
            have_file = dest.exists()
            size = z.getinfo("transcript.jsonl").file_size // 1024
            print(f"{'POMIJAM (jest)' if exists else ('REKORD (plik jest)' if have_file else 'IMPORT'):19} {title!r} cwd={cwd} {size}KB {os.path.basename(zp)}")
            if exists or a.dry_run:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not have_file:
                dest.write_bytes(z.read("transcript.jsonl").decode().replace("<home>", HOME).encode())
            for n in names:
                if n.startswith(cli + "/") and not n.endswith("/"):
                    t = dest.parent / n
                    if not t.exists():
                        t.parent.mkdir(parents=True, exist_ok=True)
                        t.write_bytes(z.read(n))
            sid = "local_" + str(uuid.uuid4())
            rec = {
                "sessionId": sid, "cliSessionId": cli, "cwd": cwd,
                "originCwd": meta.get("originCwd", cwd),
                "createdAt": meta.get("createdAt", now),
                "lastActivityAt": meta.get("lastActivityAt", now),
                "model": meta.get("model"), "isArchived": False,
                "title": title, "titleSource": "user", "previousTitles": [],
                "permissionMode": "default", "interruptedAwaitingPerson": None,
                "indexedAt": now, "steeredByRemoteClient": None,
                "alwaysAllowedReasons": [], "sessionPermissionUpdates": [],
                "adoptedFromOtherSurface": True, "fromCliTranscript": True,
            }
            (acc / f"{sid}.json").write_text(json.dumps(rec))
            print(f"   -> {sid}")


main()
