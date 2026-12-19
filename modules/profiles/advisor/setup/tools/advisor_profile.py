"""Resolve the profile dir (PRINCIPLES, RULE, EVALS) and the raw data dir of an advisor profile.

Profile dir, first match wins:
  1. env var ADVISOR_PROFILE
  2. the config key profile_variants.advisor (a folder next to setup/, e.g. SocratexDev), read from the merged config of the
     project in env SOCRATEX_PROJECT, else of the git project of the current folder
  3. the current working directory
Data dir: env var ADVISOR_DATA if set, else <profile dir>/data.
"""
import os
from pathlib import Path


ADVISOR = Path(__file__).resolve().parents[2]            # modules/profiles/advisor
HOME = ADVISOR.parents[2]                                 # the SocratexAI checkout


def configured_variant():
    """The folder named by profile_variants.advisor, or None when the key is not set. An unknown name is an error, never a fallback."""
    import sys
    sys.path.insert(0, str(HOME / "core"))
    import core
    import hookswitch
    import options
    project = os.environ.get("SOCRATEX_PROJECT") or hookswitch.project_of(Path.cwd())
    values = core.resolve(Path(project) if project else None, HOME)["values"]
    name = (values.get("profile_variants") or {}).get("advisor")
    if not name:
        return None
    folder = ADVISOR / name
    if name not in options.variants_of(ADVISOR):
        raise SystemExit(f"profile_variants.advisor is '{name}', but {folder} is not a profile variant folder")
    return folder


def profile_dir():
    value = os.environ.get("ADVISOR_PROFILE")
    if value:
        return Path(value).expanduser().resolve()
    return configured_variant() or Path.cwd()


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
