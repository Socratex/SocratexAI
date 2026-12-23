"""Shared fixtures."""

from __future__ import annotations

import os

import pytest


@pytest.fixture(scope="session")
def symlinks(tmp_path_factory):
    """Skip on a machine that cannot create symlinks (Windows without Developer Mode or admin rights)."""
    base = tmp_path_factory.mktemp("symlink-probe")
    try:
        os.symlink(base / "target", base / "link")
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create symlinks (Windows without Developer Mode)")
