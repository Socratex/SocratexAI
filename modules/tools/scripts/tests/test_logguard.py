"""Checks for the log guard hook: big logs cannot be dumped, bounded reads and logdig pass."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).parents[4] / "claude" / "hooks" / "logguard.py"


def run(tool: str, **tool_input) -> subprocess.CompletedProcess:
    payload = json.dumps({"tool_name": tool, "tool_input": tool_input})
    return subprocess.run([sys.executable, "-I", str(HOOK)], input=payload, capture_output=True, text=True)


class LogGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.big = Path(self.folder.name) / "app.log"
        self.big.write_text("x" * 200_000)
        self.small = Path(self.folder.name) / "small.log"
        self.small.write_text("tiny")

    def test_cat_of_big_log_is_blocked_with_the_right_command(self) -> None:
        result = run("Bash", command=f"cat {self.big.as_posix()}")
        self.assertEqual(result.returncode, 2)
        self.assertIn("logdig.py", result.stderr)
        self.assertIn("--trace", result.stderr)

    def test_read_of_big_log_needs_a_small_limit(self) -> None:
        self.assertEqual(run("Read", file_path=str(self.big)).returncode, 2)
        self.assertEqual(run("Read", file_path=str(self.big), limit=100).returncode, 0)
        self.assertEqual(run("Read", file_path=str(self.big), limit=5000).returncode, 2)

    def test_bounded_and_filtered_reads_pass(self) -> None:
        for command in (f"tail -n 100 {self.big.as_posix()}", f"head -n 50 {self.big.as_posix()}", f"rg ERROR {self.big.as_posix()} | head -20",
                        f"cat {self.big.as_posix()} | rg ERROR | head", f"sed -n '10,40p' {self.big.as_posix()}", f"cat {self.small.as_posix()}"):
            self.assertEqual(run("Bash", command=command).returncode, 0, command)

    def test_unbounded_tail_head_and_follow_are_blocked(self) -> None:
        for command in (f"tail -n 5000 {self.big.as_posix()}", f"head -n 9000 {self.big.as_posix()}", f"tail -f {self.big.as_posix()}", f"less {self.big.as_posix()}"):
            self.assertEqual(run("Bash", command=command).returncode, 2, command)

    def test_logdig_and_non_logs_pass(self) -> None:
        other = Path(self.folder.name) / "data.txt"
        other.write_text("x" * 200_000)
        self.assertEqual(run("Bash", command=f"python3 logdig.py {self.big.as_posix()} --trace 42").returncode, 0)
        self.assertEqual(run("Bash", command=f"cat {other.as_posix()}").returncode, 0)

    def test_broken_input_never_blocks(self) -> None:
        result = subprocess.run([sys.executable, "-I", str(HOOK)], input="not json", capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
