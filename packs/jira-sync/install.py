#!/usr/bin/env python3
"""install for pack jira-sync: nothing to install (run it through `sox pack run jira-sync ...`). --plan and --yes both change nothing."""

import sys

if __name__ == "__main__":
    print("install plan (jira-sync): no changes; the pack is used in place via `sox pack run jira-sync`")
    sys.exit(0)
