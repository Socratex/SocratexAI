"""Checks for memory_setup: settings.local.json handling, repo vs local memory folder, count of old memory files."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("memory_setup", Path(__file__).parents[1] / "memory_setup.py")
assert SPEC is not None and SPEC.loader is not None
memory_setup = importlib.util.module_from_spec(SPEC)
sys.modules["memory_setup"] = memory_setup
SPEC.loader.exec_module(memory_setup)


class MemorySetupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "socratex"
        self.home = base / "claude-home"
        self.repo = base / "My Repo"
        self.repo.mkdir()
        (self.root / "local" / "projects").mkdir(parents=True)

    def add_project(self, key: str, mode_block: dict) -> None:
        folder = self.root / "local" / "projects" / key
        folder.mkdir()
        data = {"schema_version": 1, "name": key, "summary": "s", "path": str(self.repo), **mode_block}
        (folder / "project.json").write_text(json.dumps(data), encoding="utf-8")

    def run_setup(self, arg: str, dry: bool = False) -> list[str]:
        return memory_setup.setup(arg, self.root, self.home, dry)

    def settings(self) -> dict:
        return json.loads((self.repo / ".claude" / "settings.local.json").read_text(encoding="utf-8"))

    def test_local_storage_uses_socratex_folder_and_creates_files(self):
        self.add_project("proj", {"storage": {"mode": "local"}})
        lines = self.run_setup(str(self.repo))
        target = self.root / "local" / "projects" / "proj" / "memory"
        self.assertTrue(target.is_dir())
        self.assertEqual(self.settings()["autoMemoryDirectory"], str(target).replace("\\", "/"))
        self.assertIn("changed", lines[-1])
        self.assertIn("old memory folder empty", lines[-1])

    def test_repo_storage_uses_repo_folder(self):
        self.add_project("proj", {"storage": {"mode": "repo"}})
        self.run_setup("proj")
        target = self.repo / ".socratex-ai" / "memory"
        self.assertTrue(target.is_dir())
        self.assertEqual(self.settings()["autoMemoryDirectory"], str(target).replace("\\", "/"))

    def test_legacy_knowledge_mode_is_read(self):
        self.add_project("proj", {"knowledge": {"mode": "repo", "path": ".socratex-ai"}})
        self.run_setup("proj")
        self.assertTrue((self.repo / ".socratex-ai" / "memory").is_dir())

    def test_self_project_uses_local_folder(self):
        self.root.mkdir(exist_ok=True)
        self.run_setup(str(self.root))
        self.assertTrue((self.root / "local" / "projects" / "SocratexAI" / "memory").is_dir())
        self.assertTrue((self.root / ".claude" / "settings.local.json").is_file())

    def test_preserves_other_keys_backs_up_and_is_idempotent(self):
        self.add_project("proj", {"storage": {"mode": "local"}})
        path = self.repo / ".claude" / "settings.local.json"
        path.parent.mkdir()
        original = {"permissions": {"allow": ["Bash(ls)"]}, "model": "x"}
        path.write_text(json.dumps(original), encoding="utf-8")
        self.run_setup("proj")
        data = self.settings()
        self.assertEqual({k: data[k] for k in original}, original)
        backup = path.with_name(path.name + ".pre-memory.bak")
        self.assertEqual(json.loads(backup.read_text(encoding="utf-8")), original)
        before = path.read_text(encoding="utf-8")
        backup.unlink()
        lines = self.run_setup("proj")
        self.assertIn("unchanged", lines[-1])
        self.assertEqual(path.read_text(encoding="utf-8"), before)
        self.assertFalse(backup.exists())

    def test_invalid_json_is_refused_untouched(self):
        self.add_project("proj", {"storage": {"mode": "local"}})
        path = self.repo / ".claude" / "settings.local.json"
        path.parent.mkdir()
        path.write_text("{ not json", encoding="utf-8")
        with self.assertRaises(memory_setup.SetupError):
            self.run_setup("proj")
        self.assertEqual(path.read_text(encoding="utf-8"), "{ not json")
        self.assertEqual(memory_setup.main(["--project", "proj", "--root", str(self.root), "--claude-home", str(self.home)]), 1)

    def test_dry_run_writes_nothing(self):
        self.add_project("proj", {"storage": {"mode": "local"}})
        lines = self.run_setup("proj", dry=True)
        self.assertIn("dry run", lines[-1])
        self.assertFalse((self.repo / ".claude").exists())
        self.assertFalse((self.root / "local" / "projects" / "proj" / "memory").exists())

    def test_old_memory_files_are_counted_not_copied(self):
        self.add_project("proj", {"storage": {"mode": "local"}})
        old = self.home / "projects" / memory_setup.mangled_name(self.repo.resolve()) / "memory"
        old.mkdir(parents=True)
        for number in range(3):
            (old / f"m{number}.md").write_text("x", encoding="utf-8")
        lines = self.run_setup("proj")
        self.assertIn("needs compaction: 3 files", lines[-1])
        self.assertEqual(list((self.root / "local" / "projects" / "proj" / "memory").iterdir()), [])

    def test_mangled_name(self):
        name = memory_setup.mangled_name(Path("some dir") / "My.Project")
        self.assertRegex(name, r"^[A-Za-z0-9-]+$")
        self.assertTrue(name.endswith("some-dir-My-Project"))

    def test_unknown_project_errors(self):
        with self.assertRaises(memory_setup.SetupError):
            self.run_setup("nobody")


if __name__ == "__main__":
    unittest.main()
