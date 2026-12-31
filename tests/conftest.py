"""Shared fixtures for the portfolio-sync tests.

Puts sync/ and tests/ on sys.path so `portfolio_sync` and the helper modules
import without installing the package.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

_TESTS = Path(__file__).resolve().parent
_ROOT = _TESTS.parent
for extra in (_ROOT / "sync", _TESTS):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from notion_stub import NotionStub, install  # noqa: E402


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Keep the developer's real NOTION_* settings and git env out of every test."""
    for name in list(os.environ):
        if name.startswith("NOTION_") or name in (
            "CLAUDE_MODEL",
            "GIT_DIR",
            "GIT_WORK_TREE",
            "GIT_INDEX_FILE",
        ):
            monkeypatch.delenv(name, raising=False)


@pytest.fixture
def notion_stub(monkeypatch):
    """The real notion-client, talking to a fake Notion API over httpx.MockTransport."""
    stub = NotionStub()
    install(monkeypatch, stub)
    yield stub
    assert not stub.unmatched, f"requests with no stub route: {stub.unmatched}"
