#!/usr/bin/env python3
"""Remove the links of the gpt-share-read pack skills into ~/.claude/skills (--plan prints, --yes does it)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
import packskills  # noqa: E402

if __name__ == "__main__":
    sys.exit(packskills.main(Path(__file__).resolve().parent, sys.argv[1:], remove=True))
