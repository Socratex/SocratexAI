"""Checks for the Jira sync: pull seeds files, local edits survive a pull, diff, 3-way conflicts, dry-run push."""

from __future__ import annotations

import copy
import importlib.util
import tempfile
import unittest
from pathlib import Path
from typing import Any

SPEC = importlib.util.spec_from_file_location("jira_sync", Path(__file__).parents[1] / "jira_sync.py")
assert SPEC is not None and SPEC.loader is not None
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)


def raw(key: str, summary: str = "S", status: str = "To Do", labels: list[str] | None = None) -> dict[str, Any]:
    return {"key": key, "fields": {"summary": summary, "description": "d", "status": {"name": status},
                                   "assignee": None, "labels": labels or [], "issuetype": {"name": "Task"}}}


class FakeClient:
    def __init__(self, *issues: dict[str, Any]) -> None:
        self.issues = {i["key"]: i for i in issues}
        self.calls: list[tuple[str, Any]] = []

    def search(self, jql: str) -> list[dict[str, Any]]:
        return copy.deepcopy(list(self.issues.values()))

    def get_issue(self, key: str) -> dict[str, Any]:
        return copy.deepcopy(self.issues[key])

    def update_fields(self, key: str, fields: dict[str, Any]) -> None:
        self.calls.append(("update", (key, fields)))
        self.issues[key]["fields"].update(fields)

    def transition_to(self, key: str, status: str) -> None:
        self.calls.append(("transition", (key, status)))
        self.issues[key]["fields"]["status"] = {"name": status}

    def create_issue(self, fields: dict[str, Any]) -> str:
        self.calls.append(("create", fields))
        self.issues["TST-99"] = raw("TST-99", fields["summary"])
        return "TST-99"


class JiraSyncTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def edit(self, key: str, **fields: Any) -> None:
        path = self.dir / "desired" / f"{key}.json"
        rec = sync.read_json(path)
        rec.update(fields)
        sync.write_json(path, rec)

    def test_first_pull_seeds_actual_base_and_desired(self) -> None:
        sync.pull(FakeClient(raw("TST-1")), self.dir, "project = TST")
        for sub in ("actual", "base", "desired"):
            self.assertTrue((self.dir / sub / "TST-1.json").exists())
        self.assertEqual(sync.compute_diff(self.dir)["changes"], {})

    def test_pull_requires_jql_first_time(self) -> None:
        with self.assertRaises(SystemExit):
            sync.pull(FakeClient(), self.dir, None)

    def test_diff_shows_only_my_edits(self) -> None:
        sync.pull(FakeClient(raw("TST-1")), self.dir, "q")
        self.edit("TST-1", summary="New title", labels=["b", "a"])
        changes = sync.compute_diff(self.dir)["changes"]["TST-1"]
        self.assertEqual(set(changes), {"summary", "labels"})

    def test_pull_keeps_local_edit_but_follows_jira_elsewhere(self) -> None:
        client = FakeClient(raw("TST-1"))
        sync.pull(client, self.dir, "q")
        self.edit("TST-1", summary="Mine")
        client.issues["TST-1"]["fields"]["status"] = {"name": "Done"}
        report = sync.pull(client, self.dir, None)
        self.assertEqual(report["kept_local_edits"], ["TST-1"])
        rec = sync.read_json(self.dir / "desired" / "TST-1.json")
        self.assertEqual((rec["summary"], rec["status"]), ("Mine", "Done"))

    def test_remote_change_is_not_reverted_by_push(self) -> None:
        client = FakeClient(raw("TST-1"))
        sync.pull(client, self.dir, "q")
        self.edit("TST-1", summary="Mine")
        client.issues["TST-1"]["fields"]["labels"] = ["jira-side"]
        sync.push(client, self.dir, apply=True)
        self.assertEqual(client.issues["TST-1"]["fields"]["labels"], ["jira-side"])
        self.assertEqual(client.issues["TST-1"]["fields"]["summary"], "Mine")

    def test_conflict_is_skipped(self) -> None:
        client = FakeClient(raw("TST-1"))
        sync.pull(client, self.dir, "q")
        self.edit("TST-1", summary="Mine")
        client.issues["TST-1"]["fields"]["summary"] = "Theirs"
        log = sync.push(client, self.dir, apply=True)
        self.assertTrue(any(line.startswith("CONFLICT TST-1.summary") for line in log))
        self.assertEqual(client.issues["TST-1"]["fields"]["summary"], "Theirs")
        self.assertEqual(client.calls, [])

    def test_dry_run_writes_nothing(self) -> None:
        client = FakeClient(raw("TST-1"))
        sync.pull(client, self.dir, "q")
        self.edit("TST-1", summary="Mine", status="Done")
        log = sync.push(client, self.dir, apply=False)
        self.assertTrue(log[0].startswith("WOULD UPDATE TST-1"))
        self.assertEqual(client.calls, [])

    def test_apply_updates_fields_and_transitions_then_rebases(self) -> None:
        client = FakeClient(raw("TST-1"))
        sync.pull(client, self.dir, "q")
        self.edit("TST-1", summary="Mine", status="Done")
        sync.push(client, self.dir, apply=True)
        self.assertEqual([c[0] for c in client.calls], ["update", "transition"])
        self.assertEqual(sync.compute_diff(self.dir)["changes"], {})

    def test_new_issue_is_created_and_renamed(self) -> None:
        client = FakeClient()
        sync.write_json(self.dir / "desired" / "NEW-1.json",
                        {"project": "FP", "issuetype": "Task", "summary": "Fresh", "labels": ["x"]})
        sync.push(client, self.dir, apply=True)
        self.assertFalse((self.dir / "desired" / "NEW-1.json").exists())
        self.assertTrue((self.dir / "desired" / "TST-99.json").exists())

    def test_new_issue_missing_fields_is_skipped(self) -> None:
        client = FakeClient()
        sync.write_json(self.dir / "desired" / "NEW-1.json", {"summary": "No project"})
        log = sync.push(client, self.dir, apply=True)
        self.assertTrue(log[0].startswith("SKIP NEW-1"))
        self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()
