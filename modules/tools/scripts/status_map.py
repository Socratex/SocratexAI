#!/usr/bin/env python3
"""Build or refresh a STATUS-MAP.html: one self-contained file, no Markdown twin.

The file holds its data as JSON in <script id="map-data">. The agent edits that JSON
(Edit tool); this script validates it and re-wraps it in the current viewer template
(packs/status-map/skills/status-map/template.html), so viewer fixes reach old maps.

Usage:
    status_map.py FILE.html            validate the JSON in FILE and refresh the viewer part
    status_map.py FILE.html --new "Title"   create a stub map (fails if FILE exists)

Data shape: {"title", "updated", "root": {"emoji","name","desc"}, "nodes": [node]}
node: {"s": done|doing|todo|blocked|risk|unknown, "e": topic emoji, "name", "desc",
       "ready": true (doable now, yellow frame), "block": {"decision": "Who", "what": "..."}
       or {"node": "Other node name", "what": "..."}, "kids": [node]}
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[3] / "packs" / "status-map" / "skills" / "status-map" / "template.html"
STATUSES = {"done", "doing", "todo", "blocked", "risk", "unknown"}
BLOCK_RE = re.compile(r'(<script type="application/json" id="map-data">\s*)(.*?)(\s*</script>)', re.S)


def validate(node: dict, path: str, errors: list[str]) -> None:
    if node.get("s") not in STATUSES:
        errors.append(f"{path}: bad status {node.get('s')!r}")
    if not node.get("name"):
        errors.append(f"{path}: missing name")
    if node.get("s") == "blocked" and not node.get("block"):
        errors.append(f"{path}: blocked node needs a block")
    if node.get("ready") and node.get("s") in ("done", "blocked"):
        errors.append(f"{path}: ready node cannot be done or blocked")
    for k in node.get("kids", []):
        validate(k, f"{path}/{k.get('name', '?')}", errors)


def names(node: dict) -> list[str]:
    return [node.get("name", "")] + [x for k in node.get("kids", []) for x in names(k)]


def block_refs(node: dict) -> list[str]:
    own = [node["block"]["node"]] if node.get("block", {}).get("node") else []
    return own + [x for k in node.get("kids", []) for x in block_refs(k)]


def render(data: dict) -> str:
    errors: list[str] = []
    for n in data.get("nodes", []):
        validate(n, n.get("name", "?"), errors)
    all_names = [x for n in data.get("nodes", []) for x in names(n)]
    for n in data.get("nodes", []):
        for ref in block_refs(n):
            if all_names.count(ref) != 1:
                errors.append(f"block node {ref!r} must match exactly one node name (found {all_names.count(ref)})")
    if errors:
        sys.exit("invalid map:\n  " + "\n  ".join(errors))
    body = json.dumps(data, ensure_ascii=False, indent=1).replace("</", "<\\/")
    tpl = TEMPLATE.read_text(encoding="utf-8")
    return tpl.replace("__TITLE__", data.get("title", "Status map")).replace("__DATA__", body)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--new")
    a = ap.parse_args()
    f = Path(a.file)
    if a.new:
        if f.exists():
            sys.exit(f"{f} exists")
        data = {"title": a.new, "updated": date.today().isoformat(),
                "root": {"emoji": "🌳", "name": a.new, "desc": "scope in one line"}, "nodes": []}
    else:
        m = BLOCK_RE.search(f.read_text(encoding="utf-8"))
        if not m:
            sys.exit("no map-data block in the file")
        data = json.loads(m.group(2).replace("<\\/", "</"))
    f.write_text(render(data), encoding="utf-8")
    print(f"wrote {f}")


if __name__ == "__main__":
    main()
