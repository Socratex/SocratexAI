"""Offline tests for Teams sync: parsing, dedup, edit/delete, bucketing, rendering, markers, fetch paths, CDP allow-list.

All fixtures are synthetic (no real Teams data). Run: python3 -m unittest discover modules/tools/teams-sync/tests
"""

from __future__ import annotations

import io
import json
import os
import re
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

MODULE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE))

import adapter  # noqa: E402
import cdp  # noqa: E402
import fetcher  # noqa: E402
import store as store_mod  # noqa: E402
import teams_sync  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
CONV = "19:aaa111@thread.v2"


def rest() -> list[dict]:
    msgs, shape = adapter.parse_rest("https://x.invalid/v1/users/ME/conversations/19%3Aaaa111%40thread.v2/messages",
                                     (FIX / "rest_messages.json").read_text())
    assert shape is None
    return msgs


def msg(mid: str = "m1", text: str = "hello", ts: str = "2026-12-19T09:00:00+00:00", **extra) -> dict:
    base = {"src": "net", "conv": CONV, "mid": mid, "ts": ts, "author": {"name": "Anna", "id": "a1"}, "text": text,
            "html": "", "title": "Alpha", "mkind": "user", "deleted": False, "attachments": []}
    base.update(extra)
    return base


class Tmp(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name) / "teams"
        self.store = store_mod.Store(self.root)

    def lines(self, store: store_mod.Store | None = None) -> list[dict]:
        out = []
        for p in sorted(self.root.glob("*/*.jsonl")):
            out += store_mod.read_jsonl(p)
        return out


class ParseTests(unittest.TestCase):
    def test_rest_parse_text_links_reply_attachments_system(self) -> None:
        msgs = {m["mid"]: m for m in rest()}
        self.assertEqual(set(msgs), {"1000000000001", "1000000000002", "1000000000003"})  # control message skipped
        first = msgs["1000000000001"]
        self.assertEqual(first["text"], "Hello team, see [the doc](https://example.invalid/x)")
        self.assertEqual(first["author"], {"name": "Anna Test", "id": "8:orgid:1111-2222"})
        second = msgs["1000000000002"]
        self.assertEqual(second["text"], "Got it")
        self.assertEqual(second["reply"]["mid"], "1000000000001")
        self.assertEqual([(a["media"], a["name"], a["index"]) for a in second["attachments"]], [("image", None, 0), ("file", "report.pdf", 1)])
        self.assertEqual(msgs["1000000000003"]["mkind"], "system")

    def test_ws_frame_parse_and_presence_ignored(self) -> None:
        frame = (FIX / "ws_frame.json").read_text()
        for payload in (frame, "3:::" + frame):
            msgs, shape = adapter.parse_ws_frame(payload)
            self.assertEqual(len(msgs), 1)
            self.assertEqual(msgs[0]["conv"], "19:bbb222@unq.gbl.spaces")
            self.assertEqual(msgs[0]["text"], "Pushed while the chat is closed")
        self.assertEqual(adapter.parse_ws_frame("not json"), ([], None))

    def test_unknown_shape_reports_keys_only(self) -> None:
        body = json.dumps({"surprise": {"secret_text": "do not log me"}})
        msgs, shape = adapter.parse_rest("https://x.invalid/api/chatsvc/foo", body)
        self.assertEqual(msgs, [])
        self.assertIn("surprise", shape)
        self.assertNotIn("do not log me", shape)

    def test_edit_and_delete_flags(self) -> None:
        res = {"id": "9", "messagetype": "Text", "conversationid": CONV, "originalarrivaltime": "2026-12-19T09:00:00Z",
               "content": "x", "properties": {"edittime": "1766135000000", "deletetime": "1766136000000"}}
        out = adapter.normalize_resource(res)
        self.assertTrue(out["edited"] and out["deleted"])

    def test_dom_message(self) -> None:
        out = adapter.parse_dom_message({"mid": "5", "ts": "2026-12-19T10:00:00Z", "author": "Z", "text": "t", "title": "Alpha",
                                         "attachments": [{"name": "a.png"}, {"media": "image"}], "quote": "q"})
        self.assertEqual([a["media"] for a in out["attachments"]], ["image", "image"])
        self.assertIsNone(adapter.parse_dom_message({"mid": "5"}))


class StoreTests(Tmp):
    def test_dedup_replay_reload_restart_and_lost_state(self) -> None:
        for m in rest():
            self.store.ingest(m)
        count = len(self.lines())
        self.assertGreater(count, 0)
        for m in rest():  # replay of the same traffic
            self.assertEqual(self.store.ingest(m), [])
        restarted = store_mod.Store(self.root)  # daemon restart: index rebuilt from the files
        restarted.load_all()
        for m in rest():
            self.assertEqual(restarted.ingest(m), [])
        shutil_state = self.root / "_state"
        self.assertFalse(shutil_state.exists())  # nothing but the JSONL is needed as source of truth
        self.assertEqual(len(self.lines()), count)

    def test_edit_then_delete_events_and_md(self) -> None:
        self.store.ingest(msg(text="first version"))
        self.store.ingest(msg(text="second version", edited=True, edited_at="123"))
        self.store.ingest(msg(text="second version"))  # replay
        self.store.ingest(msg(deleted=True))
        self.store.ingest(msg(deleted=True))
        kinds = [e["kind"] for e in self.lines()]
        self.assertEqual(kinds, ["message", "edit", "delete"])
        self.store.commit()
        md = next(self.root.glob("*/*.md")).read_text()
        self.assertIn("second version", md)
        self.assertIn("[edited]", md)
        self.assertIn("[deleted]", md)
        self.assertIn("> earlier: first version", md)

    def test_day_bucketing_uses_local_time_and_late_edit_stays_on_original_day(self) -> None:
        with mock.patch.dict(os.environ, {"TZ": "Pacific/Auckland"}):  # UTC+13 in December
            import time
            time.tzset()
            try:
                self.store.ingest(msg("a", ts="2026-12-19T22:59:59+00:00"))  # 11:59 next day locally
                self.store.ingest(msg("a", text="edited later", ts="2026-12-19T22:59:59+00:00", edited=True, edited_at="1"))
                days = sorted(p.stem for p in self.root.glob("*/*.jsonl"))
                self.assertEqual(days, ["2026-12-20"])
                self.assertEqual(len(self.lines()), 2)
            finally:
                os.environ.pop("TZ", None)
                time.tzset()

    def test_out_of_order_messages_render_in_message_time_order(self) -> None:
        self.store.ingest(msg("late", "second", ts="2026-12-19T10:00:00+00:00"))
        self.store.ingest(msg("early", "first", ts="2026-12-19T08:00:00+00:00"))
        self.store.commit()
        md = next(self.root.glob("*/*.md")).read_text()
        self.assertLess(md.index("first"), md.index("second"))

    def test_untouched_days_are_not_rewritten(self) -> None:
        self.store.ingest(msg("a", ts="2026-12-18T10:00:00+00:00"))
        self.store.commit()
        md_a = next(self.root.glob("*/2026-12-18.md"))
        before = md_a.stat().st_mtime_ns
        self.store.ingest(msg("b", ts="2026-12-19T10:00:00+00:00"))
        self.store.commit()
        self.assertEqual(md_a.stat().st_mtime_ns, before)

    def test_attachment_markers_only_and_md_format(self) -> None:
        atts = [{"media": "image", "name": None, "index": 0}, {"media": "file", "name": "report.pdf", "index": 1},
                {"media": "video", "name": None, "index": 2}]
        self.store.ingest(msg(attachments=atts))
        self.store.ingest(msg(attachments=atts))  # replay: no new markers
        events = [e for e in self.lines() if e["kind"] == "attachment"]
        self.assertEqual(len(events), 3)
        for e in events:
            self.assertEqual((e["status"], e["path"]), ("marker", None))
            self.assertEqual(set(e) >= {"kind", "conv", "mid", "ts", "author", "media", "name", "mime", "size", "index", "status", "path"}, True)
        self.assertFalse(list(self.root.glob("*/files")))  # nothing downloaded
        self.store.commit()
        md = next(self.root.glob("*/*.md")).read_text()
        self.assertTrue(md.index("<image>") < md.index("<file report.pdf>") < md.index("<video>"))

    def test_fetched_and_failed_markers_in_md(self) -> None:
        self.store.ingest(msg(attachments=[{"media": "image", "name": None, "index": 0}, {"media": "file", "name": "r.pdf", "index": 1}]))
        folder = self.store.convs[CONV].folder.name
        self.store.record_fetch(CONV, "m1", 0, "fetched", path=f"{folder}/files/m1-0-image.png", sha256="ab", size=3)
        self.store.record_fetch(CONV, "m1", 1, "fetch_failed", reason="auth (HTTP 403)")
        self.store.commit()
        md = next(self.root.glob("*/*.md")).read_text()
        self.assertIn("<image> -> files/m1-0-image.png", md)
        self.assertIn("<file r.pdf> (fetch failed: auth (HTTP 403))", md)

    def test_torn_last_line_ignored_and_writer_starts_fresh_line(self) -> None:
        self.store.ingest(msg("a"))
        path = next(self.root.glob("*/*.jsonl"))
        with open(path, "ab") as h:
            h.write(b'{"kind":"message","mid":"torn","te')  # crash mid-write
        fresh = store_mod.Store(self.root)
        fresh.load_all()
        fresh.ingest(msg("b"))
        events = store_mod.read_jsonl(path)
        self.assertEqual([e["mid"] for e in events], ["a", "b"])

    def test_privacy_modes(self) -> None:
        self.store.ingest(msg())
        self.store.commit()
        for p in self.root.rglob("*"):
            mode = stat.S_IMODE(p.stat().st_mode)
            self.assertEqual(mode, 0o700 if p.is_dir() else 0o600, p)

    def test_rename_keeps_folder_and_updates_header(self) -> None:
        self.store.ingest(msg("a", title="Alpha"))
        folder = self.store.convs[CONV].folder
        self.store.ingest(msg("b", title="Alpha Renamed", ts="2026-12-19T09:30:00+00:00"))
        self.store.commit()
        self.assertEqual(self.store.convs[CONV].folder, folder)
        self.assertEqual(len(list(self.root.glob("*/"))), 1)
        self.assertIn("# Alpha Renamed", next(folder.glob("*.md")).read_text())

    def test_same_display_name_two_chats_get_separate_folders(self) -> None:
        self.store.ingest(msg("a", conv="19:one@thread.v2", title="Team"))
        self.store.ingest(msg("a", conv="19:two@thread.v2", title="Team"))
        self.assertEqual(len(list(self.root.glob("team-*"))), 2)

    def test_dom_source_only_for_messages_network_has_not_seen(self) -> None:
        self.store.ingest(msg("n1", text="from net"))
        dom = {"src": "dom", "conv": None, "mid": "n1", "ts": "2026-12-19T09:00:00+00:00", "author": {"name": "Anna", "id": None},
               "text": "from net (dom rendering differs)", "title": "Alpha", "attachments": []}
        self.assertEqual(self.store.ingest(dom), [])
        self.assertEqual(len(self.lines()), 1)  # no false edit either
        dom2 = dict(dom, mid="only-dom")
        written = self.store.ingest(dom2)
        self.assertEqual(written[0]["src"], "dom")
        self.assertEqual(self.store.convs[CONV].folder, next(self.root.glob("*")))  # title resolved to the known conversation

    def test_resolve_and_ambiguity(self) -> None:
        self.store.ingest(msg("a", conv="19:one@thread.v2", title="Team Anna"))
        self.store.ingest(msg("a", conv="19:two@thread.v2", title="Team Anna"))
        self.store.ingest(msg("a", conv="19:three@thread.v2", title="Bob"))
        fresh = store_mod.Store(self.root)
        self.assertEqual(len(fresh.resolve_conv("anna")), 2)
        self.assertEqual(len(fresh.resolve_conv("bob")), 1)

    def test_disk_error_is_not_acknowledged(self) -> None:
        self.store.ingest(msg("a"))
        with mock.patch.object(store_mod.os, "fsync", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.store.ingest(msg("b"))
        # the line may be on disk but a retry must not duplicate it
        self.store.ingest(msg("b"))
        ids = [e["mid"] for e in self.lines()]
        self.assertEqual(ids.count("b"), 1)


class TranscriptTests(Tmp):
    def test_revisions_replace_open_line_and_finished_turns_stay(self) -> None:
        w = store_mod.TranscriptWriter(self.root / "c" / "transcripts" / "2026-12-19-meet.md", "Meet")
        w.add("Anna", "Yep I", "10:00")
        w.add("Anna", "Yep, I can hear you.", "10:00")  # revision of the same caption
        w.add("Anna", "Yep, I can hear", "10:00")  # shorter re-render never shortens
        w.add("Bob", "Great", "10:01")
        w.add("Bob", "Great, let us start", "10:01")
        w.add("Anna", "Okay", "10:02")
        body = w.path.read_text().splitlines()[2:]
        self.assertEqual(body, ["[10:00] Anna: Yep, I can hear you.", "[10:01] Bob: Great, let us start", "[10:02] Anna: Okay"])


class CdpSafetyTests(unittest.TestCase):
    def test_allow_list_has_no_input_or_navigation_methods(self) -> None:
        for method in cdp.ALLOWED_METHODS:
            self.assertRegex(method, r"^(Network\.|Runtime\.(evaluate|addBinding|enable)$|Page\.enable$)")
        fake = cdp.Cdp(mock.Mock())
        for bad in ("Input.dispatchMouseEvent", "Input.insertText", "Page.navigate", "Emulation.setDeviceMetricsOverride"):
            with self.assertRaises(PermissionError):
                fake.call(bad)
        fake.ws.send.assert_not_called()

    def test_sources_have_no_input_injection_or_unsafe_dom(self) -> None:
        pattern = re.compile(r"Input\.|innerHTML|insertAdjacentHTML|<style|KeyboardEvent|MouseEvent|execCommand|\.click\(|contenteditable|compose(?!time)",
                             re.IGNORECASE)
        for path in list(MODULE.glob("*.py")) + [MODULE / "inject.js"]:
            for number, line in enumerate(path.read_text().splitlines(), 1):
                self.assertIsNone(pattern.search(line), f"{path.name}:{number}: {line.strip()}")


class FakePage:
    """Stands in for the Teams page: dispatches on the page script the fetcher sends."""

    def __init__(self, rendered: bool = True, call: bool = False, scroll_found_at: int | None = None, status: int = 200,
                 payload: bytes = b"PNGDATA") -> None:
        self.rendered, self.call, self.scroll_found_at, self.status, self.payload = rendered, call, scroll_found_at, status, payload
        self.scrolls = 0
        self.opened: list[str] = []
        self.events: list = []

    def evaluate(self, expr: str, timeout: float = 30):
        if "location.href, call" in expr:
            return json.dumps({"href": "https://t.invalid/v2/#/conversations/other", "call": self.call})
        if "scrollIntoView({block: 'center'}); return true" in expr:
            return self.rendered
        if "pushState" in expr:
            self.opened.append(expr)
            return "ok"
        if "box.clientHeight" in expr:
            self.scrolls += 1
            if self.scroll_found_at and self.scrolls >= self.scroll_found_at:
                self.rendered = True
                return "found"
            return "more"
        if "out.push" in expr:
            return json.dumps([{"media": "image", "name": None, "url": "https://x.invalid/img"}])
        if "credentials" in expr:
            if self.status != 200:
                return json.dumps({"error": "auth", "status": self.status})
            return json.dumps({"size": len(self.payload), "type": "image/png"})
        if "__sxBlob = null" in expr:
            return True
        if "FileReader" in expr:
            import base64
            return base64.b64encode(self.payload).decode()
        raise AssertionError("unexpected page script: " + expr[:60])


class FetchTests(Tmp):
    def setUp(self) -> None:
        super().setUp()
        self.store.ingest(msg("m1", attachments=[{"media": "image", "name": None, "index": 0}]))
        self.state_dir = self.root / "_state"
        self.cfg = {"max_file_mb": None, "max_scrolls": 5, "fetch_retries": 1}
        self.say: list[str] = []
        self.patch = mock.patch.object(fetcher, "notify")
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def run_fetch(self, page: FakePage, force: bool = False, cfg: dict | None = None) -> dict:
        f = fetcher.Fetcher(self.store, page, self.state_dir, cfg or self.cfg)  # type: ignore[arg-type]
        return f.run("alpha", "m1", None, force, "test", say=self.say.append)

    def test_fetch_rendered_message_saves_file_event_and_md_link_then_noop(self) -> None:
        page = FakePage()
        result = self.run_fetch(page)
        self.assertTrue(result["ok"], result)
        item = result["items"][0]
        saved = self.root / item["path"]
        self.assertEqual(saved.read_bytes(), b"PNGDATA")
        self.assertEqual(stat.S_IMODE(saved.stat().st_mode), 0o600)
        event = [e for e in self.lines() if e["kind"] == "attachment"][-1]
        self.assertEqual((event["status"], event["size"]), ("fetched", 7))
        self.assertEqual(event["sha256"], __import__("hashlib").sha256(b"PNGDATA").hexdigest())
        self.assertIn("-> files/m1-0-image.png", next(self.root.glob("*/*.md")).read_text())
        self.assertTrue(any("Teams will jump" in s for s in self.say))
        self.assertIn("alpha", (self.state_dir / "fetch.log").read_text())
        self.assertEqual(page.opened[-1].count("other"), 1)  # previous conversation restored
        # second run: no-op, Teams untouched
        quiet = FakePage()
        again = fetcher.Fetcher(self.store, quiet, self.state_dir, self.cfg).run("alpha", "m1", None, False, "test")  # type: ignore[arg-type]
        self.assertEqual((again["ok"], again["code"]), (True, "already_fetched"))
        self.assertEqual(quiet.opened, [])

    def test_not_rendered_scrolls_then_gives_up_with_count_and_marker_stays_usable(self) -> None:
        page = FakePage(rendered=False)
        result = self.run_fetch(page)
        self.assertEqual((result["ok"], result["code"], result["scrolls"]), (False, "not_rendered", 5))
        self.store.commit()
        self.assertIn("(fetch failed: not_rendered: 5 scrolls)", next(self.root.glob("*/*.md")).read_text())
        retry = self.run_fetch(FakePage(rendered=False, scroll_found_at=2))  # marker still fetchable later
        self.assertTrue(retry["ok"])

    def test_scroll_finds_message(self) -> None:
        page = FakePage(rendered=False, scroll_found_at=3)
        self.assertTrue(self.run_fetch(page)["ok"])
        self.assertEqual(page.scrolls, 3)

    def test_busy_in_call_refuses_unless_forced(self) -> None:
        refused = self.run_fetch(FakePage(call=True))
        self.assertEqual(refused["code"], "busy_in_call")
        self.assertEqual(self.say, [])  # Teams not touched
        self.assertTrue(self.run_fetch(FakePage(call=True), force=True)["ok"])

    def test_auth_failure_is_reported_with_status(self) -> None:
        result = self.run_fetch(FakePage(status=403))
        self.assertFalse(result["ok"])
        self.assertEqual(result["items"][0]["reason"], "auth (HTTP 403)")

    def test_too_large(self) -> None:
        result = self.run_fetch(FakePage(payload=b"x" * 2048), cfg=dict(self.cfg, max_file_mb=0.001))
        self.assertEqual(result["items"][0]["reason"], "too_large")
        self.assertFalse(list(self.root.glob("*/files/*")))

    def test_deleted_message_marks_marker_deleted_without_touching_teams(self) -> None:
        self.store.ingest(msg("m1", deleted=True))
        page = FakePage()
        result = self.run_fetch(page)
        self.assertEqual(result["code"], "deleted")
        self.assertEqual(page.opened, [])

    def test_unknown_marker_and_conversation(self) -> None:
        f = fetcher.Fetcher(self.store, FakePage(), self.state_dir, self.cfg)  # type: ignore[arg-type]
        self.assertEqual(f.run("alpha", "nope", None, False, "t")["code"], "no_marker")
        self.assertEqual(f.run("zzz", "m1", None, False, "t")["code"], "conversation_not_found")

    def test_name_is_sanitized(self) -> None:
        self.assertEqual(store_mod.safe_name("../../etc/passwd", "x"), "passwd")
        self.assertEqual(store_mod.safe_name("..", "fallback"), "fallback")


class CliTests(Tmp):
    def cli(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"SOX_TEAMS_ROOT": str(self.root)}), redirect_stdout(out), redirect_stderr(err):
            code = teams_sync.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def seed(self) -> None:
        today = __import__("datetime").datetime.now().astimezone().isoformat()
        self.store.ingest(msg("a", "good morning from anna", ts=today, conv="19:one@thread.v2", title="Anna Kowalska"))
        self.store.ingest(msg("b", "other topic", ts=today, conv="19:two@thread.v2", title="Anna Nowak"))
        self.store.ingest(msg("c", "bob here", ts=today, conv="19:three@thread.v2", title="Bob"))
        self.store.commit()

    def test_show_today_ambiguity_and_find(self) -> None:
        self.seed()
        code, out, _ = self.cli("show", "bob", "--today")
        self.assertEqual(code, 0)
        self.assertIn("bob here", out)
        code, out, err = self.cli("show", "anna", "--today")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("anna-kowalska", err)
        self.assertIn("anna-nowak", err)
        code, out, _ = self.cli("find", "morning")
        self.assertEqual(code, 0)
        self.assertIn("\ta\t", out)
        self.assertEqual(self.cli("find", "absent-text")[0], 1)

    def test_fetch_with_teams_closed_exits_nonzero_and_changes_nothing(self) -> None:
        self.store.ingest(msg("m1", attachments=[{"media": "image", "name": None, "index": 0}]))
        self.store.commit()
        before = {p: p.stat().st_mtime_ns for p in self.root.rglob("*") if p.is_file()}
        for state, code in (("not_running", "teams_not_attached"), ("no_debug_port", "teams_no_debug_port")):
            with mock.patch.object(cdp, "attach_state", return_value=state):
                rc, out, err = self.cli("fetch", "alpha", "m1", "--yes")
            self.assertEqual(rc, 3)
            self.assertIn(code, err)
            self.assertIn("sox pack run teams-sync launch", err)
        after = {p: p.stat().st_mtime_ns for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertFalse((self.root / "_state").exists())

    def test_fetch_refuses_without_yes_and_never_touches_teams(self) -> None:
        self.store.ingest(msg("m1", attachments=[{"media": "image", "name": None, "index": 0}]))
        self.store.commit()
        with mock.patch.object(cdp, "attach_state", side_effect=AssertionError("Teams must not be touched")):
            rc, _, err = self.cli("fetch", "alpha", "m1")
        self.assertEqual(rc, 4)
        self.assertIn("consent_required", err)

    def test_fetch_already_fetched_prints_path_without_teams(self) -> None:
        self.store.ingest(msg("m1", attachments=[{"media": "image", "name": None, "index": 0}]))
        folder = self.store.convs[CONV].folder
        (folder / "files").mkdir()
        (folder / "files" / "m1-0-image.png").write_bytes(b"x")
        self.store.record_fetch(CONV, "m1", 0, "fetched", path=f"{folder.name}/files/m1-0-image.png", sha256="x", size=1)
        with mock.patch.object(cdp, "attach_state", side_effect=AssertionError("Teams must not be touched")):
            rc, out, _ = self.cli("fetch", "alpha", "m1", "--yes")
        self.assertEqual(rc, 0)
        self.assertIn("m1-0-image.png", out)

    def test_status_without_daemon(self) -> None:
        with mock.patch.object(cdp, "attach_state", return_value="no_debug_port"):
            rc, out, _ = self.cli("status")
        self.assertEqual(rc, 0)
        self.assertIn("daemon: not running", out)
        self.assertIn("Teams runs without debug port", out)


class DaemonTests(Tmp):
    def test_binding_and_network_events_flow_into_archive_without_duplicates(self) -> None:
        import daemon
        d = daemon.Daemon(self.root)
        d.cdp = mock.Mock()
        d.cdp.call.return_value = {"body": (FIX / "rest_messages.json").read_text(), "base64Encoded": False}
        url = "https://x.invalid/v1/users/ME/conversations/19%3Aaaa111%40thread.v2/messages"
        for _ in range(2):  # replay
            d.handle_event({"method": "Network.responseReceived", "params": {"requestId": "r1", "response": {"url": url, "mimeType": "application/json"}}})
            d.handle_event({"method": "Network.loadingFinished", "params": {"requestId": "r1"}})
            d.handle_event({"method": "Network.webSocketFrameReceived", "params": {"response": {"payloadData": (FIX / "ws_frame.json").read_text()}}})
        mids = [e["mid"] for e in self.lines() if e["kind"] == "message"]
        self.assertEqual(sorted(mids), sorted(set(mids)))
        self.assertEqual(len(mids), 4)
        d.handle_event({"method": "Runtime.bindingCalled", "params": {"name": "__sxEmit", "payload": json.dumps(
            {"kind": "caption", "payload": {"author": "Anna", "text": "hello all", "title": "Meet", "at": "2026-12-19T10:00:00+00:00"}})}})
        self.assertEqual(len(list(self.root.glob("*/transcripts/*.md"))), 1)

    def test_unknown_shape_logged_once_marks_degraded(self) -> None:
        import daemon
        d = daemon.Daemon(self.root)
        d.note_shape("{a:str}")
        d.note_shape("{a:str}")
        self.assertTrue(d.degraded)
        self.assertEqual(len((self.root / "_state" / "unknown-shapes.log").read_text().splitlines()), 1)

    def test_write_failure_keeps_daemon_alive_and_retries(self) -> None:
        import daemon
        d = daemon.Daemon(self.root)
        with mock.patch.object(d.store, "ingest", side_effect=OSError("disk full")):
            d.handle_messages([msg("a")])
        self.assertEqual(len(d.retry), 1)
        d.retry_failed()
        self.assertEqual(len(self.lines()), 1)


class ReviewRegressionTests(Tmp):
    def test_replay_of_old_version_is_not_an_edit_and_abab_keeps_last(self) -> None:
        self.store.ingest(msg(text="v1"))
        self.store.ingest(msg(text="v2", edited=True, edited_at="200"))
        self.store.ingest(msg(text="v1"))  # replay of the old copy
        self.store.ingest(msg(text="v1", edited=True, edited_at="150"))  # older edit time
        self.store.ingest(msg(text="v3", edited=True, edited_at="300"))
        self.assertEqual([e["kind"] for e in self.lines()], ["message", "edit", "edit"])
        self.store.commit()
        self.assertIn("v3", next(self.root.glob("*/*.md")).read_text().split("earlier")[0])

    def test_dom_copy_then_network_copy_gives_no_fake_edit(self) -> None:
        dom = {"src": "dom", "conv": None, "mid": "d1", "ts": "2026-12-19T09:00:00+00:00", "author": {"name": "Anna", "id": None},
               "text": "see the doc", "title": "Alpha", "attachments": []}
        self.store.ingest(dom)
        self.store.ingest(msg("d1", text="see [the doc](https://x.invalid)", edited=False))
        self.assertEqual(len([e for e in self.lines() if e["kind"] == "edit"]), 0)

    def test_one_to_one_chat_without_topic_is_found_by_person_name_and_dom_resolves(self) -> None:
        self.store.ingest(msg("a", title="", author={"name": "Jan Kowalski", "id": "j"}))
        fresh = store_mod.Store(self.root)
        self.assertEqual(len(fresh.resolve_conv("jan")), 1)
        fresh.load_all()
        self.assertEqual(fresh.resolve_title("Jan Kowalski"), CONV)

    def test_edit_without_original_time_stays_in_original_day(self) -> None:
        self.store.ingest(msg(ts="2026-12-18T10:00:00+00:00", text="a"))
        self.store.ingest(msg(ts="2026-12-19T10:00:00+00:00", text="b", edited=True, edited_at="9"))
        self.assertEqual(sorted(p.stem for p in self.root.glob("*/*.jsonl")), ["2026-12-18"])

    def test_repeated_caption_scans_write_nothing_new(self) -> None:
        w = store_mod.TranscriptWriter(self.root / "c" / "t.md", "T")
        for _ in range(3):
            w.add("Anna", "Hello", "10:00")
            w.add("Bob", "Hi", "10:01")
        w2 = store_mod.TranscriptWriter(self.root / "c" / "u.md", "U")
        for _ in range(3):
            w2.add("Anna", "Hello", "10:00")
            w2.add("Anna", "How are you", "10:00")
        self.assertEqual(len(w2.path.read_text().splitlines()), 3)
        self.assertEqual(w2.path.read_text().splitlines()[2], "[10:00] Anna: Hello How are you")

    def test_second_daemon_refuses_to_start(self) -> None:
        import daemon
        first = daemon.Daemon(self.root)
        (self.root / "_state").mkdir(parents=True)
        import fcntl
        with open(self.root / "_state" / "daemon.lock", "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.assertEqual(first.run(), 1)

    def test_log_failure_does_not_crash_error_handler(self) -> None:
        import daemon
        d = daemon.Daemon(self.root)
        with mock.patch.object(d.store, "ingest", side_effect=OSError("disk full")), \
                mock.patch.object(daemon, "_open_private", side_effect=OSError("disk full")):
            d.handle_messages([msg("a")])
            d.retry_failed()
        self.assertEqual(len(d.retry), 1)


if __name__ == "__main__":
    unittest.main()
