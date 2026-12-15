"""Unit tests for tools/ingest.py on a synthetic temp dir (no real content)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import ingest  # noqa: E402


def session_lines(sid, day):
    def rec(rtype, content, ts):
        return json.dumps({"type": rtype, "sessionId": sid, "timestamp": ts, "isSidechain": False,
                           "message": {"role": rtype, "content": content}})
    return [
        rec("assistant", [{"type": "text", "text": "Plan A?"}], day + "T10:00:00Z"),
        rec("user", "nie, stop " + sid, day + "T10:01:00Z"),
    ]


class IngestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data = self.root / "data"
        self.src = self.root / "src" / "-home-x-proj"
        self.src.mkdir(parents=True)

    def add_session(self, sid, day):
        (self.src / (sid + ".jsonl")).write_text("\n".join(session_lines(sid, day)) + "\n")

    def run_ingest(self, **kw):
        args = dict(source="projects", device="laptop", path=self.root / "src", since=None, dry_run=False)
        args.update(kw)
        return ingest.run_ingest(self.data, **args)

    def events(self):
        return ingest.load_events(self.data)

    def test_idempotent_and_second_batch(self):
        self.add_session("s1", "2026-01-01")
        b1, s1 = self.run_ingest()
        self.assertEqual(b1, "b001")
        self.assertEqual(s1["sessions_added"], 1)
        b2, s2 = self.run_ingest()
        self.assertIsNone(b2)
        self.assertEqual(s2["sessions_added"], 0)
        self.add_session("s2", "2026-01-05")
        b3, s3 = self.run_ingest(device="account2")
        self.assertEqual(b3, "b002")
        self.assertEqual(s3["sessions_added"], 1)
        ledger = ingest.load_ledger(self.data)
        self.assertEqual(ledger["batches"][-1]["session_ids"], ["s2"])
        by_batch = {e["batch"]: e["device"] for e in self.events()}
        self.assertEqual(by_batch, {"b001": "laptop", "b002": "account2"})
        self.assertTrue(all(e["split"] == "eval_next" for e in self.events()))

    def test_dry_run_and_since_write_nothing(self):
        self.add_session("s1", "2026-01-01")
        _, s = self.run_ingest(dry_run=True)
        self.assertEqual(s["sessions_added"], 1)
        self.assertFalse((self.data / "decisions.jsonl").exists())
        self.assertFalse((self.data / "ingest_ledger.json").exists())
        _, s = self.run_ingest(since="2026-02-01")
        self.assertEqual((s["sessions_added"], s["skipped_old"]), (0, 1))

    def test_promote_flips_split_but_not_eval(self):
        self.data.mkdir()
        legacy = {"id": "old1", "session_id": "old", "ts": "2025-12-01T00:00:00Z", "kind": "correction", "split": "eval"}
        (self.data / "decisions.jsonl").write_text(json.dumps(legacy) + "\n")
        self.add_session("s1", "2026-01-01")
        batch, _ = self.run_ingest()
        ingest.run_promote(self.data, batch)
        splits = {e["id"]: e["split"] for e in self.events()}
        self.assertEqual(splits["old1"], "eval")
        self.assertEqual(sorted(v for k, v in splits.items() if k != "old1"), ["train"])
        self.assertEqual(ingest.load_ledger(self.data)["batches"][-1]["state"], "promoted")
        self.assertIn("promoted", ingest.format_status(ingest.load_ledger(self.data)))

    def test_legacy_migration_runs_once(self):
        self.data.mkdir()
        legacy = {"id": "old1", "session_id": "old", "ts": "2025-12-01T00:00:00Z", "kind": "correction", "split": "train"}
        (self.data / "decisions.jsonl").write_text(json.dumps(legacy) + "\n")
        self.add_session("s1", "2026-01-01")
        self.run_ingest()
        self.run_ingest()
        ledger = ingest.load_ledger(self.data)
        self.assertEqual([b["batch_id"] for b in ledger["batches"]], ["b000", "b001"])
        old = [e for e in self.events() if e["id"] == "old1"][0]
        self.assertEqual((old["batch"], old["device"]), ("b000", "legacy"))
        # a session already present in decisions.jsonl is not re-ingested
        self.add_session("old", "2025-12-01")
        _, s = self.run_ingest()
        self.assertEqual(s["sessions_added"], 0)


if __name__ == "__main__":
    unittest.main()
