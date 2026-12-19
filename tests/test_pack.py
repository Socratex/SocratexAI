"""Tests for core/pack.py: list, plan-only default, unknown pack."""

from __future__ import annotations

import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))

import pack  # noqa: E402


def run(*argv: str) -> tuple[int, str]:
    out = StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        return pack.main(list(argv)), out.getvalue()


class PackTest(unittest.TestCase):
    def test_list_shows_teams_sync(self) -> None:
        rc, out = run("list")
        self.assertEqual(rc, 0)
        self.assertIn("teams-sync", out)

    def test_install_without_yes_is_plan_only(self) -> None:
        rc, out = run("install", "teams-sync")
        self.assertEqual(rc, 0)
        self.assertIn("plan only: nothing changed", out)

    def test_unknown_pack_and_usage(self) -> None:
        with self.assertRaises(SystemExit):
            run("show", "nope")
        self.assertEqual(run("bogus")[0], 2)


if __name__ == "__main__":
    unittest.main()
