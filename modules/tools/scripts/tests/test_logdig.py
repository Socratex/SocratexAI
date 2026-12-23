"""Checks for logdig: no stack trace is cut from a shown block, severity ignores level words inside data, caps are announced."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("logdig", Path(__file__).parents[1] / "logdig.py")
assert SPEC is not None and SPEC.loader is not None
tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tool)

LOG = "\n".join(
    [
        "[2026-12-16 10:00:01] INFO request ok options=ERROR,UNKNOWN",
        "[2026-12-16 10:00:02] ERROR Pay::charge failed: timeout order=1",
        "#0 /app/Pay.php(42): curl()",
        "#1 /app/Run.php(9): charge()",
        "[2026-12-16 10:00:03] INFO request ok",
        "[2026-12-16 10:00:04] ERROR Pay::charge failed: timeout order=2",
        "#0 /app/Pay.php(42): curl()",
        "[2026-12-16 10:00:05] WARN slow request 900ms",
    ]
)


def run(extra_text: str = "", **kwargs) -> str:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "app.log"
        path.write_text(LOG + extra_text, encoding="utf-8")
        out = tool.Cap(kwargs.pop("limit", 8000))
        mode = kwargs.pop("mode", "digest")
        if mode == "digest":
            tool.digest(path, 3, 8, out)
        elif mode == "grep":
            tool.grep(path, kwargs["pattern"], 3, 10, out)
        return out.render()


class LogdigTest(unittest.TestCase):
    def test_same_error_is_one_group_with_all_line_numbers(self) -> None:
        text = run()
        self.assertRegex(text, r"ERROR 2 \(1\b")
        self.assertRegex(text, r"ERROR x2\b.*\b2, 6\b")

    def test_stack_trace_is_kept_in_shown_block(self) -> None:
        text = run()
        self.assertIn("#1 /app/Run.php(9): charge()", text)

    def test_level_word_inside_data_of_info_line_is_not_an_error(self) -> None:
        self.assertEqual(tool.severity("[2026-12-16 10:00:01] INFO request ok options=ERROR,UNKNOWN"), "OTHER")

    def test_grep_finds_text_inside_stack_frame(self) -> None:
        text = run(mode="grep", pattern=r"Run\.php")
        self.assertIn(">      4| #1 /app/Run.php(9): charge()", text)

    def test_cut_is_announced(self) -> None:
        self.assertIn("120", run(limit=120))


def digest_of(text: str, name: str = "x.log") -> str:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / name
        path.write_text(text, encoding="utf-8")
        tool.choose_window(path, False)
        out = tool.Cap(8000)
        tool.digest(path, 2, 8, out)
        return out.render()


class LogdigFormatsTest(unittest.TestCase):
    def test_json_lines_group_by_message_and_show_compact(self) -> None:
        big = '{"level":"warn","message":"low fps","timestamp_utc":"2026-05-19 14:49:11","context":{"a":"' + "x" * 5000 + '"}}'
        text = digest_of("\n".join([big, '{"level":"event","message":"tick","context":{}}'] * 3))
        self.assertIn("WARN x3", text)
        self.assertIn("message=low fps", text)
        self.assertLess(len(text), 3000)

    def test_multiline_records_with_few_stamped_lines_are_still_records(self) -> None:
        dump = "\n".join(["Array", "(", "    [a] => 1", ")", ""] * 8)
        text = digest_of("[2026-11-10 15:34:09] [ERROR] boom\n" + dump + "\n[2026-11-10 15:34:10] [ERROR] boom\n" + dump)
        self.assertIn("ERROR x2", text)

    def test_window_keeps_true_line_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "big.log"
            path.write_text("".join(f"[2026-12-16 10:00:00] INFO line {i}\n" for i in range(2000)) + "[2026-12-16 10:00:01] ERROR late\n")
            saved = (tool.BIG_BYTES, tool.WINDOW_BYTES)
            tool.BIG_BYTES, tool.WINDOW_BYTES = 1000, 500
            try:
                tool.choose_window(path, False)
                out = tool.Cap(8000)
                tool.digest(path, 1, 8, out)
            finally:
                tool.BIG_BYTES, tool.WINDOW_BYTES = saved
                tool.choose_window(path, True)
            self.assertIn("--full", out.render())
            self.assertRegex(out.render(), r"ERROR x1\b.*\b2001\b")


class LogdigFastEngineTest(unittest.TestCase):
    def write_big(self, folder: str) -> Path:
        path = Path(folder) / "big.log"
        body = "".join(f"[2026-12-16 10:00:00] INFO line {i} options=ERROR,UNKNOWN\n" for i in range(300))
        body += "[2026-12-16 10:00:01] ERROR boom order=1\n#0 /app/A.php(1): f()\n#1 /app/B.php(2): g()\n"
        body += "".join(f"[2026-12-16 10:00:02] INFO more {i}\n" for i in range(300))
        body += "[2026-12-16 10:00:03] ERROR boom order=2\n#0 /app/A.php(1): f()\n"
        path.write_text(body)
        return path

    def run_fast(self, path: Path) -> str:
        saved = tool.BIG_BYTES
        tool.BIG_BYTES = 1000
        try:
            tool.choose_window(path, False)
            out = tool.Cap(8000)
            tool.digest_fast(path, 1, 8, out)
            return out.render()
        finally:
            tool.BIG_BYTES = saved
            tool.choose_window(path, True)

    @unittest.skipUnless(tool.shutil.which("rg"), "ripgrep not installed")
    def test_fast_engine_finds_the_same_errors_and_keeps_stack_trace(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            text = self.run_fast(self.write_big(folder))
        self.assertRegex(text, r"ERROR x2\b.*\b301, 604\b")
        self.assertIn("#1 /app/B.php(2): g()", text)

    @unittest.skipUnless(tool.shutil.which("rg"), "ripgrep not installed")
    def test_ripgrep_failure_is_never_reported_as_no_errors(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_big(folder)
            saved = tool.RG_PATTERNS
            tool.RG_PATTERNS = ["("]  # invalid regex: ripgrep exits with 2
            try:
                with self.assertRaises(RuntimeError):
                    self.run_fast(path)
            finally:
                tool.RG_PATTERNS = saved


class LogdigTraceTest(unittest.TestCase):
    def lines(self) -> str:
        rows = []
        for minute in range(0, 10):
            rows.append(f"[2026-12-16 10:{minute:02d}:00] INFO user=42 login ok session=s{minute}")
            rows.append(f"[2026-12-16 10:{minute:02d}:30] INFO user=7 view page")
        rows.append("[2026-12-16 10:09:45] ERROR user=42 payment failed order=99")
        rows.append("#0 /app/Pay.php(1): charge()")
        return "\n".join(rows) + "\n"

    def run_tool(self, **kwargs) -> str:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.log"
            path.write_text(self.lines())
            out = tool.Cap(8000)
            if "trace" in kwargs:
                tool.trace(path, kwargs["trace"], kwargs.get("fixed", False), kwargs.get("max_lines", 40), out)
            else:
                tool.between(path, kwargs["start"], kwargs["end"], 40, out)
            return out.render()

    def test_trace_gives_one_line_per_match_with_time_range_and_kinds(self) -> None:
        text = self.run_tool(trace="user=42", fixed=True)
        self.assertRegex(text.splitlines()[0], r"\b11\b")
        self.assertIn("2026-12-16 10:00:00 .. 2026-12-16 10:09:45", text)
        self.assertRegex(text, r"\bx10\b")
        self.assertNotIn("user=7", text)

    def test_trace_omits_the_middle_and_says_how_many(self) -> None:
        text = self.run_tool(trace="user=", fixed=True, max_lines=4)
        self.assertRegex(text, r"\.\.\. 17\b")

    def test_between_counts_and_lists_problems_in_the_window(self) -> None:
        text = self.run_tool(start="2026-12-16 10:09", end="2026-12-16 10:09")
        self.assertRegex(text, r"2026-12-16 10:09:00 \.\. 2026-12-16 10:09:59: 3\b.*\bERROR 1\b")
        self.assertIn("payment failed order=99", text)

    def test_between_needs_a_date_when_the_log_has_dates(self) -> None:
        refused = self.run_tool(start="10:00", end="10:05")
        self.assertNotIn("user=", refused)
        self.assertNotIn("ERROR", refused)

    def test_between_outside_the_log_says_nothing_found(self) -> None:
        empty = self.run_tool(start="2026-12-17 00:00", end="2026-12-17 01:00")
        self.assertRegex(empty, r"\bERROR 0\b")
        self.assertNotIn("user=", empty)


if __name__ == "__main__":
    unittest.main()
