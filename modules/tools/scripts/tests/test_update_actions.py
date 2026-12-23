"""Checks for the update registry: pending state, apply with and without --yes, retry of failures, missing projects, ledger."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("update_actions", Path(__file__).parents[1] / "update_actions.py")
assert SPEC is not None and SPEC.loader is not None
actions = importlib.util.module_from_spec(SPEC)
sys.modules["update_actions"] = actions
SPEC.loader.exec_module(actions)

OK_ID = "2026-01-01-ok"
BAD_ID = "2026-01-02-bad"
ASK_ID = "2026-01-03-ask"


def action(action_id: str, code: str, consent: bool = False) -> dict:
    return {"id": action_id, "title": action_id, "scope": "project", "consent": consent,
            "run": ["{python}", "-c", code]}


class ActionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "socratex"
        self.repo = Path(self.tmp.name) / "repo-a"
        self.repo.mkdir()
        (self.root / "defaults").mkdir(parents=True)
        self.add_project("alpha", self.repo)
        self.add_project("gone", Path(self.tmp.name) / "missing-folder")
        self.write_actions([action(OK_ID, "print('done it')")])

    def add_project(self, key: str, path: Path) -> None:
        folder = self.root / "local" / "projects" / key
        folder.mkdir(parents=True)
        (folder / "project.json").write_text(json.dumps(
            {"schema_version": 1, "name": key, "summary": "s", "path": str(path), "storage": {"mode": "local"}}), encoding="utf-8")

    def write_actions(self, items: list[dict]) -> None:
        (self.root / "defaults" / "actions.json").write_text(
            json.dumps({"schema": "socratex-actions/v1", "actions": items}), encoding="utf-8")

    def rows(self) -> dict:
        return {row["key"]: row for row in actions.build_status(self.root)}

    def test_empty_ledger_everything_pending(self):
        rows = self.rows()
        self.assertEqual(set(rows), {"SocratexAI", "alpha", "gone"})
        self.assertEqual(rows["alpha"]["actions"][0]["state"], "pending")
        self.assertEqual(actions.pending_projects(self.root), ["SocratexAI", "alpha"])
        self.assertRegex(actions.brief_line(self.root), r"\b2\b")

    def test_missing_project_is_listed_and_skipped(self):
        self.assertFalse(self.rows()["gone"]["on_device"])
        lines = actions.apply(self.root, "gone", None, True, False)
        self.assertIn("gone", lines[0])
        self.assertFalse(actions.ledger_file(self.root).exists())

    def test_apply_runs_and_records(self):
        actions.apply(self.root, "alpha", None, False, False)
        record = actions.load_ledger(self.root)["projects"]["alpha"][OK_ID]
        self.assertEqual((record["result"], record["note"]), ("ok", "done it"))
        ledger = actions.load_ledger(self.root)
        self.assertEqual(len(actions.apply(self.root, "alpha", None, False, False)), 1)
        self.assertEqual(actions.load_ledger(self.root), ledger)
        self.assertEqual(actions.pending_projects(self.root), ["SocratexAI"])

    def test_consent_needs_yes(self):
        self.write_actions([action(ASK_ID, "print('x')", consent=True)])
        lines = actions.apply(self.root, "alpha", None, False, False)
        self.assertIn("--yes", lines[0])
        self.assertFalse(actions.ledger_file(self.root).exists())
        actions.apply(self.root, "alpha", None, True, False)
        self.assertEqual(actions.load_ledger(self.root)["projects"]["alpha"][ASK_ID]["result"], "ok")

    def test_dry_run_changes_nothing(self):
        lines = actions.apply(self.root, "alpha", None, True, True)
        self.assertIn(OK_ID, lines[0])
        self.assertFalse(actions.ledger_file(self.root).exists())

    def test_failed_action_is_retried_and_never_stops_others(self):
        marker = self.repo / "fixed.flag"
        code = f"import sys,pathlib; p=pathlib.Path(r'{marker}'); sys.exit(0 if p.exists() else (print('boom'), 1)[1])"
        self.write_actions([action(BAD_ID, code), action(OK_ID, "print('fine')")])
        lines = actions.apply(self.root, "alpha", None, True, False)
        self.assertIn(BAD_ID, lines[0])
        self.assertIn(OK_ID, lines[1])
        ledger = actions.load_ledger(self.root)["projects"]["alpha"]
        self.assertEqual((ledger[BAD_ID]["result"], ledger[BAD_ID]["note"]), ("failed", "boom"))
        self.assertEqual(ledger[OK_ID]["result"], "ok")
        marker.write_text("x", encoding="utf-8")
        lines = actions.apply(self.root, "alpha", None, True, False)
        self.assertEqual(len(lines), 1)
        self.assertEqual(actions.load_ledger(self.root)["projects"]["alpha"][BAD_ID]["result"], "ok")

    def test_mark_and_ledger_roundtrip(self):
        self.assertIn("skipped", actions.mark(self.root, "alpha", OK_ID, "skipped"))
        path = actions.ledger_file(self.root)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], actions.LEDGER_SCHEMA)
        self.assertEqual(data["projects"]["alpha"][OK_ID]["result"], "skipped")
        self.assertEqual(actions.load_ledger(self.root), data)
        self.assertFalse(path.with_suffix(".tmp").exists())
        self.assertEqual(self.rows()["alpha"]["actions"][0]["state"], "skipped")
        before = path.read_text(encoding="utf-8")
        self.assertIn("nope", actions.mark(self.root, "alpha", "nope", "ok"))
        self.assertIn("nobody", actions.mark(self.root, "nobody", OK_ID, "ok"))
        self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_project_by_folder_and_context_line(self):
        self.assertIn(OK_ID, actions.context_line(self.root, str(self.repo)))
        actions.mark(self.root, "alpha", OK_ID, "ok")
        self.assertEqual(actions.context_line(self.root, str(self.repo)), "")
        self.assertEqual(actions.context_line(self.root, "unknown"), "")

    def test_duplicate_ids_rejected(self):
        self.write_actions([action(OK_ID, "pass"), action(OK_ID, "pass")])
        with self.assertRaises(ValueError):
            actions.load_actions(self.root)

    def test_real_registry_file_is_valid(self):
        loaded = actions.load_actions(actions.SOCRATEX)
        self.assertEqual(loaded[0]["id"], "2026-12-06-memory-redirect")
        self.assertTrue(loaded[0]["consent"])


if __name__ == "__main__":
    unittest.main()
