"""Checks for the self-audit index: remove, duplicate bump, reworded, restore, check and storage-mode resolution."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("self_audit", Path(__file__).parents[1] / "self_audit.py")
assert SPEC is not None and SPEC.loader is not None
audit = importlib.util.module_from_spec(SPEC)
sys.modules["self_audit"] = audit
SPEC.loader.exec_module(audit)

DAY = "2026-12-06"
LINE = "- Always run the full test suite before you answer"


class SelfAuditTest(unittest.TestCase):
    def test_remove_stores_verbatim_line(self):
        entries: list[dict] = []
        entry, outcome = audit.remove(entries, "CLAUDE.md", LINE, "fixed-by-model", "", DAY)
        self.assertEqual(outcome, "added")
        self.assertEqual(entry["text"], LINE)
        self.assertEqual((entry["deleted"], entry["restored"], entry["reworded"]), (1, 0, 0))

    def test_same_text_bumps_deleted(self):
        entries: list[dict] = []
        audit.remove(entries, "CLAUDE.md", LINE, "stale", "", DAY)
        entry, outcome = audit.remove(entries, "CLAUDE.md", LINE.upper() + "!", "stale", "", "2026-12-07")
        self.assertEqual(outcome, "deleted-again")
        self.assertEqual((len(entries), entry["deleted"], entry["last"]), (1, 2, "2026-12-07"))

    def test_other_wording_bumps_reworded(self):
        entries: list[dict] = []
        audit.remove(entries, "CLAUDE.md", LINE, "stale", "", DAY)
        entry, outcome = audit.remove(entries, "AGENTS.md", LINE.replace("Always", "Always please"), "stale", "", DAY)
        self.assertEqual(outcome, "reworded")
        self.assertEqual((len(entries), entry["reworded"], entry["deleted"]), (1, 1, 1))

    def test_different_rule_is_new_entry(self):
        entries: list[dict] = []
        audit.remove(entries, "CLAUDE.md", LINE, "stale", "", DAY)
        audit.remove(entries, "CLAUDE.md", "- Commit messages are English", "derivable", "", DAY)
        self.assertEqual(len(entries), 2)

    def test_restore_counts_and_flags_keep(self):
        entries: list[dict] = []
        entry, _ = audit.remove(entries, "CLAUDE.md", LINE, "stale", "", DAY)
        self.assertFalse(audit.must_keep(entry))
        restored = audit.restore(entries, entry["id"], DAY)
        self.assertEqual((restored["restored"], restored["status"]), (1, "restored"))
        self.assertTrue(audit.must_keep(restored))
        self.assertIsNone(audit.restore(entries, "nope", DAY))

    def test_removed_again_after_restore_resets_status(self):
        entries: list[dict] = []
        entry, _ = audit.remove(entries, "CLAUDE.md", LINE, "stale", "", DAY)
        audit.restore(entries, entry["id"], DAY)
        entry, _ = audit.remove(entries, "CLAUDE.md", LINE, "stale", "", DAY)
        self.assertEqual((entry["status"], entry["deleted"], entry["restored"]), ("removed", 2, 1))

    def test_check_finds_similar_line(self):
        entries: list[dict] = []
        audit.remove(entries, "CLAUDE.md", LINE, "stale", "", DAY)
        self.assertIsNotNone(audit.find_similar(entries, LINE + "."))
        self.assertIsNone(audit.find_similar(entries, "Totally unrelated fact about the build server"))

    def test_storage_modes_and_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            local_repo, repo_repo = base / "work" / "localproj", base / "work" / "repoproj"
            local_repo.mkdir(parents=True)
            repo_repo.mkdir(parents=True)
            local_path = audit.index_path(local_repo, base)
            self.assertEqual(local_path, base / "local" / "projects" / "localproj" / "self-audit.json")

            proj = base / "local" / "projects" / "repoproj"
            proj.mkdir(parents=True)
            (repo_repo / ".socratex-ai").mkdir()
            data = {"schema": "socratex-project/v1", "name": "repoproj", "path": str(repo_repo), "storage": {"mode": "repo"}}
            (proj / "project.json").write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(audit.index_path(repo_repo, base), (repo_repo / ".socratex-ai" / "self-audit.json").resolve())

            argv = ["--project", str(local_repo), "--root", str(base)]
            self.assertEqual(audit.main(argv + ["remove", "--file", "CLAUDE.md", "--text", LINE, "--reason", "stale"]), 0)
            self.assertEqual(len(audit.load(local_path)), 1)
            self.assertEqual(audit.main(argv + ["restore", "--id", audit.entry_id(LINE)]), 0)
            self.assertEqual(audit.load(local_path)[0]["restored"], 1)


if __name__ == "__main__":
    unittest.main()
