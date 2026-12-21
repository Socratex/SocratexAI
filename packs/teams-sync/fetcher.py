"""On-demand media fetch (SPEC 6b-6e): find the message in the Teams view, download from inside the page, store once.

Page scripts (navigation, scrolling, download) run through Runtime.evaluate: no synthetic input, nothing is typed into
Teams. The deep-link route and the selectors are undocumented UI details and live in the constants below only.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from cdp import Cdp, notify
from store import Store, mkdir_private, safe_name, _open_private

SCROLLER = '[data-tid="message-pane-list-viewport"]'
MESSAGE = '[data-tid="chat-pane-message"][data-mid="%s"]'
CALL_UI = '[data-tid="calling-screen"], [data-tid="call-controls"], [data-tid="calling-unified-bar"]'
ROUTE = "/v2/#/conversations/%s?ctx=chat"
CHUNK = 384 * 1024
EXT = {"image": "png", "video": "mp4", "audio": "mp3", "file": "bin", "other": "bin"}

JS_STATE = f"""(() => JSON.stringify({{href: location.href, call: !!document.querySelector({json.dumps(CALL_UI)})}}))()"""


def js_rendered(mid: str) -> str:
    sel = MESSAGE % mid
    return f"""(() => {{ const el = document.querySelector({json.dumps(sel)});
      if (!el) return false; el.scrollIntoView({{block: 'center'}}); return true; }})()"""


def js_open(conv: str) -> str:
    route = ROUTE % conv
    return f"""(() => {{ history.pushState({{}}, '', {json.dumps(route)});
      window.dispatchEvent(new PopStateEvent('popstate', {{state: {{}}}})); return location.href; }})()"""


def js_restore(href: str) -> str:
    return f"""(() => {{ history.pushState({{}}, '', {json.dumps(href)});
      window.dispatchEvent(new PopStateEvent('popstate', {{state: {{}}}})); return true; }})()"""


def js_scroll_up(mid: str) -> str:
    """One scroll step from the newest message upwards; reports whether the target is rendered or the top is reached."""
    sel = MESSAGE % mid
    return f"""(async () => {{
      const box = document.querySelector({json.dumps(SCROLLER)}); if (!box) return 'no_scroller';
      const el = document.querySelector({json.dumps(sel)});
      if (el) {{ el.scrollIntoView({{block: 'center'}}); return 'found'; }}
      const before = box.scrollTop; box.scrollTop = Math.max(0, before - box.clientHeight * 0.9);
      await new Promise(r => setTimeout(r, 700));
      return box.scrollTop === before && before === 0 ? 'top' : 'more'; }})()"""


def js_media(mid: str) -> str:
    sel = MESSAGE % mid
    return f"""(() => {{ const el = document.querySelector({json.dumps(sel)}); if (!el) return '[]';
      const out = [];
      el.querySelectorAll('img[src*="/objects/"], img[itemtype*="AMSImage"]').forEach(i => out.push({{media: 'image', name: null, url: i.currentSrc || i.src}}));
      el.querySelectorAll('[data-tid*="attachment"] a[href], [data-tid*="file-card"] a[href], [data-tid*="fileCard"] a[href]').forEach(a =>
        out.push({{media: 'file', name: (a.innerText || '').trim().split('\\n')[0] || null, url: a.href}}));
      el.querySelectorAll('video[src], audio[src]').forEach(v => out.push({{media: v.tagName.toLowerCase(), name: null, url: v.src}}));
      return JSON.stringify(out); }})()"""


def js_download(url: str) -> str:
    return f"""(async () => {{ try {{
      const r = await fetch({json.dumps(url)}, {{credentials: 'include'}});
      if (!r.ok) return JSON.stringify({{error: 'auth', status: r.status}});
      window.__sxBlob = await r.blob();
      return JSON.stringify({{size: window.__sxBlob.size, type: window.__sxBlob.type}});
    }} catch (e) {{ return JSON.stringify({{error: 'network', status: 0}}); }} }})()"""


def js_chunk(offset: int) -> str:
    return f"""(() => new Promise(res => {{ const fr = new FileReader();
      fr.onload = () => res(String(fr.result).split(',')[1] || '');
      fr.readAsDataURL(window.__sxBlob.slice({offset}, {offset + CHUNK})); }}))()"""


class Fetcher:
    def __init__(self, store: Store, cdp: Cdp, state_dir: Path, cfg: dict[str, Any]) -> None:
        self.store, self.cdp, self.state_dir, self.cfg = store, cdp, state_dir, cfg

    # ---- log
    def log(self, caller: str, target: str, result: str) -> None:
        mkdir_private(self.state_dir)
        fd = _open_private(self.state_dir / "fetch.log", os.O_WRONLY | os.O_APPEND)
        with os.fdopen(fd, "a", encoding="utf-8") as handle:
            handle.write(f"{datetime.now().astimezone().isoformat(timespec='seconds')}\t{caller}\t{target}\t{result}\n")

    # ---- locating (SPEC 6c)
    def locate(self, conv: str, mid: str) -> tuple[bool, int, str]:
        """(found, scrolls_tried, reason). Order: already rendered -> open conversation and scroll -> give up."""
        if self.cdp.evaluate(js_rendered(mid)):
            return True, 0, ""
        self.cdp.evaluate(js_open(conv))
        time.sleep(1.5)
        scrolls = 0
        for scrolls in range(1, int(self.cfg["max_scrolls"]) + 1):
            step = self.cdp.evaluate(js_scroll_up(mid), timeout=15)
            if step == "found":
                return True, scrolls, ""
            if step in ("top", "no_scroller"):
                return False, scrolls, "not_rendered"
        return False, scrolls, "not_rendered"

    # ---- one item
    def _download(self, url: str, dest: Path) -> tuple[str, dict[str, Any]]:
        retries = int(self.cfg["fetch_retries"])
        info: dict[str, Any] = {}
        for _ in range(retries + 1):
            info = json.loads(self.cdp.evaluate(js_download(url), timeout=120) or "{}")
            if "error" not in info:
                break
        if "error" in info:
            return info["error"], {"status": info.get("status")}
        limit = self.cfg.get("max_file_mb")
        if limit and info["size"] > float(limit) * 1024 * 1024:
            return "too_large", {"size": info["size"]}
        mkdir_private(dest.parent)
        tmp = dest.with_name(dest.name + ".part")
        digest, total = hashlib.sha256(), 0
        fd = _open_private(tmp, os.O_WRONLY | os.O_TRUNC)
        with os.fdopen(fd, "wb") as handle:
            for offset in range(0, info["size"], CHUNK):
                data = base64.b64decode(self.cdp.evaluate(js_chunk(offset), timeout=60) or "")
                handle.write(data)
                digest.update(data)
                total += len(data)
        self.cdp.evaluate("(() => { window.__sxBlob = null; return true; })()")
        if total != info["size"]:
            tmp.unlink(missing_ok=True)
            return "short_read", {"size": total}
        os.replace(tmp, dest)
        return "ok", {"sha256": digest.hexdigest(), "size": total}

    def run(self, conv_query: str, mid: str, indices: list[int] | None, force: bool, caller: str,
            say: Callable[[str], None] = print) -> dict[str, Any]:
        """Returns {ok, code, items:[{index,status,path|reason}]}. Never raises for expected failures."""
        matches = self.store.resolve_conv(conv_query)
        if len(matches) != 1:
            return {"ok": False, "code": "conversation_not_found" if not matches else "conversation_ambiguous",
                    "candidates": [m.folder.name for m in matches], "items": []}
        state = matches[0]
        conv = state.conv
        target = f"{state.folder.name} {mid}"
        atts = {i: e for (m, i), e in state.attachments.items() if m == mid}
        if not atts:
            return {"ok": False, "code": "no_marker", "items": []}
        wanted = sorted(atts) if indices is None else indices
        if any(i not in atts for i in wanted):
            return {"ok": False, "code": "no_such_index", "items": []}
        items: list[dict[str, Any]] = []
        todo = []
        for i in wanted:
            if atts[i].get("status") == "fetched" and (self.store.root / atts[i]["path"]).exists():
                items.append({"index": i, "status": "fetched", "path": atts[i]["path"], "cached": True})
            else:
                todo.append(i)
        if not todo:
            return {"ok": True, "code": "already_fetched", "items": items}
        if state.messages.get(mid, {}).get("deleted"):
            for i in todo:
                self.store.record_fetch(conv, mid, i, "fetch_failed", reason="deleted")
                items.append({"index": i, "status": "fetch_failed", "reason": "deleted"})
            self.store.commit()
            self.log(caller, target, "fetch_failed: deleted")
            return {"ok": False, "code": "deleted", "items": items}
        view = json.loads(self.cdp.evaluate(JS_STATE) or "{}")
        if view.get("call") and not force:
            self.log(caller, target, "busy_in_call")
            return {"ok": False, "code": "busy_in_call", "items": items}
        say(f"Teams will jump to {state.folder.name}, message {mid}")
        notify(f"Fetching media: jumping to {state.folder.name}")
        try:
            found, scrolls, reason = self.locate(conv, mid)
            if not found:
                for i in todo:
                    self.store.record_fetch(conv, mid, i, "fetch_failed", reason=f"{reason}: {scrolls} scrolls")
                    items.append({"index": i, "status": "fetch_failed", "reason": f"{reason}: {scrolls} scrolls"})
                self.store.commit()
                self.log(caller, target, f"not_rendered after {scrolls} scrolls")
                return {"ok": False, "code": "not_rendered", "scrolls": scrolls, "items": items}
            media = json.loads(self.cdp.evaluate(js_media(mid)) or "[]")
            for i in todo:
                items.append(self._one(conv, state.folder, mid, i, atts[i], media))
            self.store.commit()
        finally:
            try:
                if view.get("href"):
                    self.cdp.evaluate(js_restore(view["href"]))  # best effort: scroll position is not guaranteed
            except (RuntimeError, OSError, TimeoutError):
                pass
        ok = all(it["status"] == "fetched" for it in items)
        self.log(caller, target, "ok" if ok else "; ".join(f"{it['index']}:{it.get('reason')}" for it in items if it["status"] != "fetched"))
        return {"ok": ok, "code": "ok" if ok else "fetch_failed", "items": items}

    def _one(self, conv: str, folder: Path, mid: str, index: int, marker: dict[str, Any], media: list[dict[str, Any]]) -> dict[str, Any]:
        pick = None
        same_kind = [m for m in media if m["media"] == marker.get("media")]
        if marker.get("name"):
            pick = next((m for m in media if m.get("name") == marker["name"]), None)
        if pick is None and same_kind:
            kinds = [i for (m, i), e in sorted(self.store.convs[conv].attachments.items(), key=lambda kv: kv[0][1])
                     if m == mid and e.get("media") == marker.get("media")]
            ordinal = kinds.index(index)
            pick = same_kind[ordinal] if ordinal < len(same_kind) else None
        if pick is None:
            self.store.record_fetch(conv, mid, index, "fetch_failed", reason="media_not_found")
            return {"index": index, "status": "fetch_failed", "reason": "media_not_found"}
        fallback = f"{marker.get('media') or 'file'}.{EXT.get(marker.get('media') or 'other', 'bin')}"
        name = safe_name(marker.get("name") or pick.get("name"), fallback)
        dest = folder / "files" / f"{safe_name(mid, 'm')}-{index}-{name}"
        code, info = self._download(pick["url"], dest)
        if code == "ok":
            rel = f"{folder.name}/files/{dest.name}"
            self.store.record_fetch(conv, mid, index, "fetched", path=rel, sha256=info["sha256"], size=info["size"])
            return {"index": index, "status": "fetched", "path": rel}
        reason = f"{code} (HTTP {info.get('status')})" if code == "auth" else code
        self.store.record_fetch(conv, mid, index, "fetch_failed", reason=reason)
        return {"index": index, "status": "fetch_failed", "reason": reason}
