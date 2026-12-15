"""Resolve the profile dir (PRINCIPLES, RULE, EVALS) and the raw data dir of an advisor profile.

Profile dir: env var ADVISOR_PROFILE if set, else the current working directory.
Data dir: env var ADVISOR_DATA if set, else <profile dir>/data.
"""
import os
from pathlib import Path


def profile_dir():
    value = os.environ.get("ADVISOR_PROFILE")
    return Path(value).expanduser().resolve() if value else Path.cwd()


def profile_path(relative):
    """Absolute path of `relative` inside the profile dir, as a string (for argparse defaults)."""
    return str(profile_dir() / relative)


def data_dir():
    """Raw data dir: env var ADVISOR_DATA if set, else <profile dir>/data."""
    value = os.environ.get("ADVISOR_DATA")
    return Path(value).expanduser().resolve() if value else profile_dir() / "data"


def data_path(relative):
    """Absolute path of `relative` (given as 'data/...' or just '...') inside the data dir, as a string."""
    rel = relative[len("data/"):] if relative.startswith("data/") else relative
    return str(data_dir() / rel)
