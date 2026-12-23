"""What the parts of the configurator server share: its error and small helpers. Standard library only."""

from __future__ import annotations

from pathlib import Path



MAX_BODY = 256 * 1024
LAYER_LABELS = {"preference": "Preferences", "group": "Group", "project": "Project", "project-repo": "Project repo files",
                "global": "Global"}


class ApiError(Exception):
    def __init__(self, status: int, message: str, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.status, self.message, self.details = status, message, details or []


def ext_default_enabled(root: Path | None) -> list[str]:
    import extensions
    return extensions.default_enabled(root)


def ext_errors():
    import extensions
    return extensions.ExtensionError


def _custom(item: dict, base: Path) -> dict | None:
    """Where a rule was changed by this project: it overrides another rule, or another rule appends to it."""
    atom = item.get("atom") or {}
    if item.get("overrides"):
        return {"mode": item["override_mode"], "target": item["overrides"], "where": f"{_label(item['source'], base)}:{atom.get('line', 0)}"}
    by = item.get("overridden_by")
    if by:
        return {"mode": "appended", "target": "", "where": "; ".join(f"{_label(b['source'], base)}:{b['line']}" for b in by)}
    return None


def _short(text: str, limit: int = 110) -> str:
    line = " ".join(text.split())
    return line if len(line) <= limit else line[:limit - 1].rstrip() + "\u2026"


def _label(source: str, base: Path) -> str:
    if source.startswith("("):
        return source
    try:
        return Path(source).relative_to(base).as_posix()
    except ValueError:
        return source
