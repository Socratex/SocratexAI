import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import build_eval  # noqa: E402

OPTS = [
    {"label": "A (Recommended)", "description": "first"},
    {"label": "B", "description": "second"},
]


def event(eid, session, ts, question, answer, options=OPTS, split="eval", kind="question", **extra):
    row = {
        "id": eid, "session_id": session, "ts": ts, "kind": kind, "split": split,
        "question": question, "answer": answer, "options": options, "header": "H",
        "assistant_context": "x" * 700 + "END", "owner_text": "SECRET_OWNER", "notes": "SECRET_NOTE",
    }
    row.update(extra)
    return row


class BuildEvalTest(unittest.TestCase):
    def run_build(self, events):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        src = Path(tmp.name) / "d.jsonl"
        src.write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
        out = Path(tmp.name) / "out"
        build_eval.build(src, out)
        read = lambda n: [json.loads(l) for l in (out / n).read_text().splitlines()]
        return read("cases.jsonl"), read("key.jsonl"), (out / "cases.jsonl").read_text()

    def test_dedupe_and_filters(self):
        events = [
            event("e1", "s1", "2026-01-01", "Q1", "B"),
            event("e2", "s1", "2026-01-02", "Q1", "B"),  # same session/question/answer
            event("e3", "s2", "2026-01-03", "Q1", "A (Recommended)"),  # same question+options
            event("e4", "s2", "2026-01-04", "Q2", "B"),
            event("e5", "s2", "2026-01-05", "Q3", ""),  # no answer
            event("e6", "s2", "2026-01-06", "Q4", "B", split="train"),
            event("e7", "s2", "2026-01-07", "Q5", "B", kind="redirect"),
        ]
        cases, keys, _ = self.run_build(events)
        self.assertEqual([k["event_id"] for k in keys], ["e1", "e4"])
        self.assertEqual(len(cases), 2)

    def test_outcome_classes(self):
        events = [
            event("e1", "s", "1", "Q1", "B"),
            event("e2", "s", "2", "Q2", "Przegadajmy to jutro"),
            event("e3", "s", "3", "Q3", "Zrób inaczej"),
            event("e4", "s", "4", "Q4", "B", options=[{"label": "B", "description": ""}]),
        ]
        _, keys, _ = self.run_build(events)
        by = {k["event_id"]: k for k in keys}
        self.assertEqual(by["e1"]["outcome"], "picked")
        self.assertEqual(by["e1"]["recommended_label"], "A (Recommended)")
        self.assertEqual(by["e1"]["picked_label"], "B")
        self.assertEqual(by["e2"]["outcome"], "defer")
        self.assertEqual(by["e3"]["outcome"], "free_text")
        self.assertIsNone(by["e4"]["recommended_label"])

    def test_options_as_repr_string(self):
        _, keys, _ = self.run_build([event("e1", "s", "1", "Q", "B", options=repr(OPTS))])
        self.assertEqual(keys[0]["outcome"], "picked")

    def test_cases_never_leak_answer(self):
        cases, keys, raw = self.run_build([event("e1", "s", "1", "Q1", "B")])
        self.assertNotIn("SECRET_OWNER", raw)
        self.assertNotIn("SECRET_NOTE", raw)
        for forbidden in ("answer", "owner_text", "notes", "id", "event_id"):
            self.assertNotIn(forbidden, cases[0])
        self.assertEqual(len(cases[0]["assistant_context"]), 600)
        self.assertTrue(cases[0]["assistant_context"].endswith("END"))
        self.assertNotEqual(cases[0]["case_id"], "e1")


if __name__ == "__main__":
    unittest.main()
