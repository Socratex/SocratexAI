#!/usr/bin/env python3
"""Local Jira mirror: pull what IS, edit what SHOULD BE, diff, push.

Layout of one scope (default root: local/tickets/jira-sync/<scope>/):
    scope.json            {"jql": "..."}
    actual/<KEY>.json     what Jira says (written only by pull)
    base/<KEY>.json       Jira state at the last sync (3-way merge base, written by pull/push)
    desired/<KEY>.json    what it should be (edit this one by hand)
    desired/NEW-*.json    new issue to create on push (needs project, issuetype, summary)

Workflow:  pull -> edit desired/ -> diff -> push (dry run) -> push --apply

Usage (same through `sox pack run jira-sync ...` from any folder):
    jira_sync.py init                      once per device: asks for email + API token, writes the credentials file (mode 600)
    jira_sync.py pull SCOPE [--jql JQL]    first call needs --jql, it is saved in scope.json
    jira_sync.py diff SCOPE [--json]       desired vs actual (+ conflicts where Jira changed too)
    jira_sync.py push SCOPE [--apply]      dry run unless --apply; only fields YOU changed are written
    --root DIR (before the command)        where scopes live; default env JIRA_SYNC_ROOT or local/tickets/jira-sync

Credentials (never in git): env JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN, or the file
~/.config/jira-sync/credentials.json {"base_url": "...", "email": "...", "token": "..."} (mode 600).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Protocol

DEFAULT_BASE_URL = ""        # no built-in site: set JIRA_BASE_URL or run `init`
CRED_FILE = Path.home() / ".config" / "jira-sync" / "credentials.json"
# Mirror root: --root, else env JIRA_SYNC_ROOT, else <SocratexAI>/local/tickets/jira-sync (this file sits 2 levels below it).
DEFAULT_ROOT = Path(__file__).resolve().parents[2] / "local" / "tickets" / "jira-sync"
FETCH_FIELDS = "summary,description,status,assignee,labels,issuetype,parent,project"
# Fields a push may write. Everything else in the files is context only.
SYNCED = ("summary", "description", "status", "assignee", "labels")
PAGE = 100


class Client(Protocol):
    def search(self, jql: str) -> list[dict[str, Any]]: ...
    def get_issue(self, key: str) -> dict[str, Any]: ...
    def update_fields(self, key: str, fields: dict[str, Any]) -> None: ...
    def transition_to(self, key: str, status: str) -> None: ...
    def create_issue(self, fields: dict[str, Any]) -> str: ...


# ---------- normalisation (pure) ----------

def normalise(raw: dict[str, Any]) -> dict[str, Any]:
    """Jira REST issue -> the flat record kept on disk."""
    f = raw.get("fields", {})
    who = f.get("assignee")
    parent = f.get("parent")
    return {
        "key": raw["key"],
        "issuetype": (f.get("issuetype") or {}).get("name"),
        "parent": parent["key"] if parent else None,
        "summary": f.get("summary") or "",
        "description": f.get("description") or "",
        "status": (f.get("status") or {}).get("name"),
        "assignee": {"accountId": who["accountId"], "name": who.get("displayName", "")} if who else None,
        "labels": sorted(f.get("labels") or []),
    }


def _canon(field: str, value: Any) -> Any:
    if field == "assignee":
        return value["accountId"] if value else None
    if field == "labels":
        return sorted(value or [])
    if field == "description":
        return (value or "").replace("\r\n", "\n").rstrip()
    return value


def changed_fields(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    return [f for f in SYNCED if _canon(f, a.get(f)) != _canon(f, b.get(f))]


def plan_issue(base: dict[str, Any], desired: dict[str, Any], live: dict[str, Any]) -> dict[str, Any]:
    """3-way compare. `mine` = I changed vs base; `theirs` = Jira changed vs base."""
    mine = changed_fields(base, desired)
    theirs = set(changed_fields(base, live))
    conflicts = [f for f in mine if f in theirs and _canon(f, desired.get(f)) != _canon(f, live.get(f))]
    todo = [f for f in mine if f not in conflicts and _canon(f, desired.get(f)) != _canon(f, live.get(f))]
    return {"mine": mine, "conflicts": conflicts, "todo": todo, "remote_only": sorted(theirs - set(mine))}


# ---------- disk ----------

def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def records(directory: Path) -> dict[str, dict[str, Any]]:
    if not directory.is_dir():
        return {}
    return {p.stem: read_json(p) for p in sorted(directory.glob("*.json"))}


# ---------- pull ----------

def pull(client: Client, scope_dir: Path, jql: str | None) -> dict[str, list[str]]:
    scope_file = scope_dir / "scope.json"
    if jql:
        write_json(scope_file, {"jql": jql})
    elif scope_file.exists():
        jql = read_json(scope_file)["jql"]
    else:
        raise SystemExit("first pull of a scope needs --jql")
    issues = {r["key"]: r for r in (normalise(i) for i in client.search(jql))}
    base, desired = records(scope_dir / "base"), records(scope_dir / "desired")
    report: dict[str, list[str]] = {"new": [], "refreshed": [], "kept_local_edits": [], "gone_from_scope": []}
    for key, rec in issues.items():
        write_json(scope_dir / "actual" / f"{key}.json", rec)
        if key not in desired:
            write_json(scope_dir / "desired" / f"{key}.json", rec)
            write_json(scope_dir / "base" / f"{key}.json", rec)
            report["new"].append(key)
            continue
        merged, local = dict(desired[key]), []
        for f in SYNCED:
            if _canon(f, desired[key].get(f)) == _canon(f, base.get(key, {}).get(f)):
                merged[f] = rec.get(f)  # untouched locally: follow Jira
            else:
                local.append(f)
        for f in ("issuetype", "parent", "key"):
            merged[f] = rec.get(f)
        write_json(scope_dir / "desired" / f"{key}.json", merged)
        write_json(scope_dir / "base" / f"{key}.json", rec)
        (report["kept_local_edits"] if local else report["refreshed"]).append(key)
    for stale in sorted(set(records(scope_dir / "actual")) - set(issues)):
        report["gone_from_scope"].append(stale)  # kept on disk, never deleted automatically
    return report


# ---------- diff ----------

def compute_diff(scope_dir: Path) -> dict[str, Any]:
    base, desired, actual = (records(scope_dir / d) for d in ("base", "desired", "actual"))
    out: dict[str, Any] = {"changes": {}, "conflicts": {}, "remote_only": {}, "new": [], "missing_in_desired": []}
    for key, want in desired.items():
        if key.startswith("NEW-"):
            out["new"].append(key)
            continue
        if key not in actual:
            continue
        plan = plan_issue(base.get(key, actual[key]), want, actual[key])
        if plan["todo"]:
            out["changes"][key] = {f: {"from": actual[key].get(f), "to": want.get(f)} for f in plan["todo"]}
        if plan["conflicts"]:
            out["conflicts"][key] = plan["conflicts"]
        if plan["remote_only"]:
            out["remote_only"][key] = plan["remote_only"]
    out["missing_in_desired"] = sorted(set(actual) - set(desired))
    return out


def show_diff(diff: dict[str, Any]) -> str:
    lines: list[str] = []
    for key, fields in diff["changes"].items():
        lines.append(f"~ {key}")
        for f, ch in fields.items():
            lines.append(f"    {f}: {_short(ch['from'])}  ->  {_short(ch['to'])}")
    lines += [f"+ {k} (new issue)" for k in diff["new"]]
    lines += [f"! {k} CONFLICT (Jira changed too): {', '.join(v)}" for k, v in diff["conflicts"].items()]
    lines += [f"  {k} changed in Jira only: {', '.join(v)} (pull to see)" for k, v in diff["remote_only"].items()]
    return "\n".join(lines) or "no differences"


def _short(v: Any) -> str:
    s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
    s = s.replace("\n", "\\n")
    return s if len(s) <= 70 else s[:67] + "..."


# ---------- push ----------

def to_payload(field: str, value: Any) -> Any:
    if field == "assignee":
        return {"accountId": value["accountId"]} if value else None
    return value


def push(client: Client, scope_dir: Path, apply: bool) -> list[str]:
    log: list[str] = []
    base, desired = records(scope_dir / "base"), records(scope_dir / "desired")
    for key, want in desired.items():
        if key.startswith("NEW-"):
            need = [f for f in ("project", "issuetype", "summary") if not want.get(f)]
            if need:
                log.append(f"SKIP {key}: missing {', '.join(need)}")
                continue
            if not apply:
                log.append(f"WOULD CREATE {key}: {want['summary']}")
                continue
            new_key = client.create_issue(_create_fields(want))
            log.append(f"CREATED {new_key} from {key}")
            live = normalise(client.get_issue(new_key))
            write_json(scope_dir / "desired" / f"{new_key}.json", live)
            write_json(scope_dir / "base" / f"{new_key}.json", live)
            write_json(scope_dir / "actual" / f"{new_key}.json", live)
            (scope_dir / "desired" / f"{key}.json").unlink()
            continue
        if key not in base:
            continue
        live = normalise(client.get_issue(key))  # never trust the last pull: check Jira now
        plan = plan_issue(base[key], want, live)
        for f in plan["conflicts"]:
            log.append(f"CONFLICT {key}.{f}: Jira changed it since last pull, skipped (pull, then redo)")
        if not plan["todo"]:
            continue
        field_edits = {f: to_payload(f, want.get(f)) for f in plan["todo"] if f != "status"}
        if not apply:
            log.append(f"WOULD UPDATE {key}: {', '.join(plan['todo'])}")
            continue
        if field_edits:
            client.update_fields(key, field_edits)
        if "status" in plan["todo"]:
            client.transition_to(key, want["status"])
        log.append(f"UPDATED {key}: {', '.join(plan['todo'])}")
        fresh = normalise(client.get_issue(key))
        write_json(scope_dir / "actual" / f"{key}.json", fresh)
        write_json(scope_dir / "base" / f"{key}.json", fresh)
    return log or ["nothing to push"]


def _create_fields(want: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "project": {"key": want["project"]},
        "issuetype": {"name": want["issuetype"]},
        "summary": want["summary"],
        "description": want.get("description") or "",
        "labels": want.get("labels") or [],
    }
    if want.get("parent"):
        fields["parent"] = {"key": want["parent"]}
    if want.get("assignee"):
        fields["assignee"] = {"accountId": want["assignee"]["accountId"]}
    return fields


# ---------- REST client ----------

class RestClient:
    def __init__(self, base_url: str, email: str, token: str) -> None:
        self.base = base_url.rstrip("/")
        raw = base64.b64encode(f"{email}:{token}".encode()).decode()
        self.headers = {"Authorization": f"Basic {raw}", "Accept": "application/json", "Content-Type": "application/json"}

    def _call(self, method: str, path: str, body: Any = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, headers=self.headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                text = resp.read().decode()
        except urllib.error.HTTPError as err:
            raise SystemExit(f"Jira {method} {path.split('?')[0]} -> HTTP {err.code}: {err.read().decode()[:300]}") from None
        return json.loads(text) if text else None

    def search(self, jql: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        token = ""
        while True:
            q = {"jql": jql, "fields": FETCH_FIELDS, "maxResults": PAGE}
            if token:
                q["nextPageToken"] = token
            page = self._call("GET", "/rest/api/2/search/jql?" + urllib.parse.urlencode(q))
            found += page.get("issues", [])
            token = page.get("nextPageToken") or ""
            if not token:
                return found

    def get_issue(self, key: str) -> dict[str, Any]:
        return self._call("GET", f"/rest/api/2/issue/{key}?fields={FETCH_FIELDS}")

    def update_fields(self, key: str, fields: dict[str, Any]) -> None:
        self._call("PUT", f"/rest/api/2/issue/{key}", {"fields": fields})

    def transition_to(self, key: str, status: str) -> None:
        options = self._call("GET", f"/rest/api/2/issue/{key}/transitions")["transitions"]
        match = [t for t in options if t["to"]["name"].lower() == status.lower()]
        if not match:
            names = ", ".join(sorted({t["to"]["name"] for t in options}))
            raise SystemExit(f"{key}: no transition to '{status}' (available: {names})")
        self._call("POST", f"/rest/api/2/issue/{key}/transitions", {"transition": {"id": match[0]["id"]}})

    def create_issue(self, fields: dict[str, Any]) -> str:
        return self._call("POST", "/rest/api/2/issue", {"fields": fields})["key"]


def load_client() -> RestClient:
    cred: dict[str, str] = {}
    if CRED_FILE.exists():
        if os.name != "nt" and CRED_FILE.stat().st_mode & 0o077:
            raise SystemExit(f"{CRED_FILE} must be mode 600 (chmod 600)")
        cred = json.loads(CRED_FILE.read_text())
    base = os.environ.get("JIRA_BASE_URL") or cred.get("base_url") or DEFAULT_BASE_URL
    if not base:
        raise SystemExit("no Jira site: set JIRA_BASE_URL or run `init` (for example https://your-site.atlassian.net)")
    email = os.environ.get("JIRA_EMAIL") or cred.get("email")
    token = os.environ.get("JIRA_API_TOKEN") or cred.get("token")
    if not email or not token:
        raise SystemExit(f"no credentials: set JIRA_EMAIL + JIRA_API_TOKEN or create {CRED_FILE} (chmod 600)")
    return RestClient(base, email, token)


def init_credentials() -> None:
    import getpass

    base = input("Jira base URL (for example https://your-site.atlassian.net): ").strip()
    email = input("Atlassian account email: ").strip()
    token = getpass.getpass("API token (id.atlassian.com/manage-profile/security/api-tokens, input hidden): ").strip()
    if not base or not email or not token:
        raise SystemExit("base URL, email and token are required")
    CRED_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(CRED_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"base_url": base, "email": email, "token": token}, fh, indent=2)
    print(f"saved {CRED_FILE}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help="directory that holds the scopes")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    p = sub.add_parser("pull")
    p.add_argument("scope")
    p.add_argument("--jql")
    d = sub.add_parser("diff")
    d.add_argument("scope")
    d.add_argument("--json", action="store_true")
    s = sub.add_parser("push")
    s.add_argument("scope")
    s.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "init":
        init_credentials()
        return 0
    root = Path(args.root or os.environ.get("JIRA_SYNC_ROOT") or DEFAULT_ROOT)
    scope_dir = root / args.scope
    if args.cmd == "pull":
        report = pull(load_client(), scope_dir, args.jql)
        for name, keys in report.items():
            if keys:
                print(f"{name}: {', '.join(keys)}")
    elif args.cmd == "diff":
        diff = compute_diff(scope_dir)
        print(json.dumps(diff, indent=2, ensure_ascii=False) if args.json else show_diff(diff))
    else:
        print("\n".join(push(load_client(), scope_dir, args.apply)))
        if not args.apply:
            print("(dry run, add --apply to write)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
