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
        self.assertIn("ERROR 2 (1 distinct)", text)
        self.assertIn("ERROR x2 at lines 2, 6", text)

    def test_stack_trace_is_kept_in_shown_block(self) -> None:
        text = run()
        self.assertIn("#1 /app/Run.php(9): charge()", text)

    def test_level_word_inside_data_of_info_line_is_not_an_error(self) -> None:
        self.assertEqual(tool.severity("[2026-12-16 10:00:01] INFO request ok options=ERROR,UNKNOWN"), "OTHER")

    def test_grep_finds_text_inside_stack_frame(self) -> None:
        text = run(mode="grep", pattern=r"Run\.php")
        self.assertIn("1 match(es)", text)
        self.assertIn(">      4| #1 /app/Run.php(9): charge()", text)

    def test_cut_is_announced(self) -> None:
        self.assertIn("output cut", run(limit=120))


if __name__ == "__main__":
    unittest.main()
