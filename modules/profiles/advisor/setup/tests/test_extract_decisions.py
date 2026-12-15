"""Unit tests for tools/extract_decisions.py on a tiny synthetic fixture (no real content)."""
import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import extract_decisions as ex  # noqa: E402


def rec(rtype, content, ts, **extra):
    base = {"type": rtype, "sessionId": "s1", "timestamp": ts, "isSidechain": False,
            "message": {"role": rtype, "content": content}}
    base.update(extra)
    return json.dumps(base)


def text(t):
    return [{"type": "text", "text": t}]


def tool_use(uid, name, inp):
    return [{"type": "tool_use", "id": uid, "name": name, "input": inp}]


def tool_result(uid, content, **extra):
    return [dict({"type": "tool_result", "tool_use_id": uid, "content": content}, **extra)]


QUESTION = {"questions": [{"question": "Which one?", "header": "Pick", "multiSelect": False,
                           "options": [{"label": "A", "description": "first"}, {"label": "B", "description": "second"}]}]}

LINES = [
    rec("user", "start please", "2026-01-01T10:00:00.000Z", turnOrigin="human"),
    rec("assistant", text("Which way do we go?"), "2026-01-01T10:00:01.000Z"),
    rec("assistant", tool_use("q1", "AskUserQuestion", QUESTION), "2026-01-01T10:00:02.000Z"),
    rec("user", tool_result("q1", 'User has answered: "Which one?"="B".'), "2026-01-01T10:00:03.000Z",
        toolUseResult={"questions": QUESTION["questions"], "answers": {"Which one?": "B"}}),
    rec("assistant", text("Plan ready."), "2026-01-01T10:00:04.000Z"),
    rec("assistant", tool_use("p1", "ExitPlanMode", {"plan": "do the thing"}), "2026-01-01T10:00:05.000Z"),
    rec("user", tool_result("p1", "The user doesn't want to proceed. the user said:\nuse plan B", is_error=True),
        "2026-01-01T10:00:06.000Z"),
    rec("assistant", text("Doing it with a script."), "2026-01-01T10:00:07.000Z"),
    rec("assistant", tool_use("t1", "Bash", {"command": "x"}), "2026-01-01T10:00:08.000Z"),
    rec("user", text("nie tak, zamiast skryptu użyj funkcji"), "2026-01-01T10:00:09.000Z", turnOrigin="human"),
    rec("assistant", text("Options:\n- one\n- two\nWhich do you prefer?"), "2026-01-01T10:00:10.000Z"),
    rec("user", "go with two <pasted_content id=\"1\">x</pasted_content>", "2026-01-01T10:00:11.000Z", turnOrigin="human"),
    rec("assistant", text("Working."), "2026-01-01T10:00:12.000Z"),
    rec("user", text("[Request interrupted by user]"), "2026-01-01T10:00:13.000Z"),
    rec("user", text("just do it differently"), "2026-01-01T10:00:14.000Z", turnOrigin="human"),
    # noise that must be skipped
    rec("user", "<system-reminder>injected</system-reminder>", "2026-01-01T10:00:15.000Z", turnOrigin="human"),
    rec("user", text("nie, stop"), "2026-01-01T10:00:16.000Z", turnOrigin="sdk"),
    rec("user", text("stop"), "2026-01-01T10:00:17.000Z", isMeta=True),
    rec("assistant", text("sidechain"), "2026-01-01T10:00:18.000Z", isSidechain=True),
    '{"type":"queue-operation","content":"not a message"}',
    "not json",
    # late event for the holdout split
    rec("assistant", text("Anything else?"), "2026-03-01T10:00:00.000Z"),
    rec("user", "wait, no", "2026-03-01T10:00:01.000Z", turnOrigin="human"),
]


class ExtractTest(unittest.TestCase):
    def setUp(self):
        self.events, self.sid, _ = ex.extract_events(LINES, "stem", "proj", "projects")

    def kinds(self, kind):
        return [e for e in self.events if e["kind"] == kind]

    def test_question(self):
        (q,) = self.kinds("question")
        self.assertEqual(q["answer"], "B")
        self.assertFalse(q["answer_is_free_text"])
        self.assertEqual([o["label"] for o in q["options"]], ["A", "B"])
        self.assertEqual(q["assistant_context"], "Which way do we go?")

    def test_plan_review_rejected_with_feedback(self):
        (p,) = self.kinds("plan_review")
        self.assertEqual(p["answer"], "rejected")
        self.assertEqual(p["owner_text"], "use plan B")

    def test_corrections(self):
        texts = [e["owner_text"] for e in self.kinds("correction")]
        self.assertIn("nie tak, zamiast skryptu użyj funkcji", texts)
        self.assertIn("[Request interrupted by user]", texts)
        self.assertIn("just do it differently", texts)  # follows an interrupt
        self.assertIn("wait, no", texts)
        self.assertNotIn("nie, stop", texts)  # sdk origin
        self.assertNotIn("stop", texts)  # meta
        c = [e for e in self.kinds("correction") if e["owner_text"].startswith("nie tak")][0]
        self.assertEqual(c["tools_before"][-1], "Bash")
        self.assertEqual(c["assistant_context"], "Doing it with a script.")

    def test_redirect_and_paste(self):
        (r,) = self.kinds("redirect")
        self.assertEqual(r["confidence"], "low")
        self.assertTrue(r["has_paste"])

    def test_no_injected_or_sidechain(self):
        self.assertEqual(len(self.events), 7)

    def test_split(self):
        ex.assign_split(self.events, 14)
        self.assertEqual([e["split"] for e in self.events if e["ts"].startswith("2026-03")], ["eval"])
        self.assertTrue(all(e["split"] == "train" for e in self.events if e["ts"].startswith("2026-01")))

    def test_project_names(self):
        self.assertEqual(ex.normalize_project("-home-socratex-PhpstormProjects-Omega"), "Omega")
        self.assertEqual(ex.normalize_project("-home-socratex"), "home")

    def test_build_incremental_and_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            pdir = tmp / "projects" / "-home-socratex-PhpstormProjects-Demo"
            pdir.mkdir(parents=True)
            body = "\n".join(LINES) + "\n"
            (pdir / "s1.jsonl").write_text(body)
            extra = tmp / "data" / "sources" / "other"
            extra.mkdir(parents=True)
            (extra / "s1.jsonl").write_text(body)  # same session re-added
            args = argparse.Namespace(holdout_days=14, rebuild=False)
            kw = dict(data_dir=tmp / "data", projects_glob=str(tmp / "projects/*/*.jsonl"), zip_glob=str(tmp / "none-*.zip"))
            events, sessions, parsed, skipped = ex.build(args, **kw)
            self.assertEqual(len(events), 7)
            self.assertEqual(parsed, 2)
            self.assertEqual({e["project"] for e in events}, {"Demo"})
            events, _, parsed, skipped = ex.build(args, **kw)
            self.assertEqual((parsed, skipped, len(events)), (0, 2, 7))
            lines = (tmp / "data" / "decisions.jsonl").read_text().splitlines()
            self.assertEqual(len(lines), 7)


if __name__ == "__main__":
    unittest.main()
