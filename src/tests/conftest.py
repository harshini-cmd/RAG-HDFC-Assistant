"""
Shared pytest fixtures for the Phase 6 retrieval / gate test suite.

Puts the repo root on sys.path (repo root is parents[2] of this file, i.e.
``src/tests -> src -> <repo root>``) so ``py -m pytest`` resolves ``src.*``
imports regardless of the directory pytest is launched from.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from src.config import corpus
from src.config.paths import CHUNKS_DIR, REPO_ROOT

REPO_ROOT_STR = str(REPO_ROOT)
if REPO_ROOT_STR not in sys.path:
    sys.path.insert(0, REPO_ROOT_STR)

FUND_IDS = tuple(fund["fund_id"] for fund in corpus.FUNDS)
ALLOWED_PAGE_URLS = corpus.ALLOWED_PAGE_URLS


def load_chunks() -> list[dict]:
    import json

    path = CHUNKS_DIR / "chunks.json"
    if not path.exists():
        pytest.fail(f"chunks file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def chunks() -> list[dict]:
    """The persisted chunk list from data/chunks/chunks.json."""
    return load_chunks()


@pytest.fixture(scope="session")
def fund_ids() -> tuple[str, ...]:
    return FUND_IDS


@pytest.fixture(scope="session")
def allowed_urls() -> frozenset[str]:
    return ALLOWED_PAGE_URLS
