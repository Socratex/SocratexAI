"""Guards the always-loaded context: what every session really loads (the compiled parts) must stay within the norm."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[4]
sys.path.insert(0, str(ROOT / "core"))

import budget  # noqa: E402  (the norm lives in core/budget.json)
import compiler  # noqa: E402


class StartupBudget(unittest.TestCase):
    def test_compiled_context_fits_norm(self) -> None:
        # dry_run renders the global and project parts in memory and writes nothing into compiled/.
        sizes = compiler.compile_project(str(ROOT), ROOT, dry_run=True)
        self.assertEqual(budget.over(sizes["global_chars"], sizes["chars"], ROOT), [])

    def test_each_part_over_norm_is_reported(self) -> None:
        norm = budget.load(ROOT)
        self.assertEqual(budget.over(norm["global_chars"], norm["project_chars"], ROOT), [])
        self.assertEqual(len(budget.over(norm["global_chars"] + 1, norm["project_chars"] + 1, ROOT)), 2)


if __name__ == "__main__":
    unittest.main()
