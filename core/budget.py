"""The norm of the always-loaded context (core/budget.json) and the comparison with a measured size. Stdlib only."""

from __future__ import annotations

import json
from pathlib import Path

SHIPPED = Path(__file__).resolve().parent / "budget.json"   # used when a fake root has no core/budget.json
PARTS = ("global", "project")


def load(root: Path | None = None) -> dict:
    """{'global_chars': int, 'project_chars': int}: the most each always-loaded part may hold."""
    path = Path(root) / "core" / SHIPPED.name if root else SHIPPED
    data = json.loads((path if path.is_file() else SHIPPED).read_text(encoding="utf-8"))
    return {f"{part}_chars": data[f"{part}_chars"] for part in PARTS}


def over(global_chars: int, project_chars: int, root: Path | None = None) -> list[str]:
    """One message per part that is above its norm; empty when both fit."""
    norm = load(root)
    return [f"The {part} part is {size:,} chars, above the norm of {norm[f'{part}_chars']:,}: move text to on-demand rules."
            .replace(",", " ")
            for part, size in zip(PARTS, (global_chars, project_chars)) if size > norm[f"{part}_chars"]]
