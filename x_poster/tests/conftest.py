"""Shared pytest fixtures for x_poster tests."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure the parent directory (containing the x_poster package) is on sys.path
# so tests can `import x_poster` regardless of where pytest is invoked from.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import pytest

from x_poster.queue import Queue


@pytest.fixture
def queue(tmp_path):
    return Queue(tmp_path / "test.db")
