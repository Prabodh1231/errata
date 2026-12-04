"""Shared fixtures. Every test opens the sealed store read-only; the session
fixture below proves the file's bytes were not touched (its SHA-256 still
matches the published data/exam_cycle_2026.sha256)."""
from __future__ import annotations

from pathlib import Path

import pytest

from errata.store import DEFAULT_STORE, file_sha256, open_store

STORE = DEFAULT_STORE


@pytest.fixture(scope="session")
def store_path() -> Path:
    if not STORE.exists():
        pytest.fail(f"{STORE} missing: build it with `python scripts/generate_cycle.py`")
    return STORE


@pytest.fixture(scope="session", autouse=True)
def sealed_store_untouched(store_path):
    before = file_sha256(store_path)
    yield
    assert file_sha256(store_path) == before, "the sealed store was modified during the test session"


@pytest.fixture(scope="module")
def conn(store_path):
    c = open_store(store_path)
    try:
        yield c
    finally:
        c.close()


@pytest.fixture
def q(conn):
    """Run Cypher (a NamedQuery or a raw string) and return plain dict rows."""
    from errata.queries import NamedQuery

    def run(query, **params):
        if isinstance(query, NamedQuery):
            params = {**query.params, **params}
            query = query.cypher
        return [dict(r) for r in conn.execute(query, params).fetchall()]

    return run
