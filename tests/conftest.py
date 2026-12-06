"""Shared fixtures. Every test opens the sealed store read-only; the session fixture
below proves the file's bytes were not touched (its SHA-256 still matches the
published data/kvu_2026.sha256)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from tracegraph import service
from tracegraph.store import DEFAULT_STORE, file_sha256, open_store

os.environ.setdefault("DO_NOT_TRACK", "1")
STORE = DEFAULT_STORE


@pytest.fixture(scope="session")
def store_path() -> Path:
    if not STORE.exists():
        pytest.fail(f"{STORE} missing: build it with `python scripts/generate.py`")
    return STORE


@pytest.fixture(scope="session", autouse=True)
def sealed_store_untouched(store_path):
    published = store_path.with_suffix(".sha256").read_text(encoding="utf-8").split()[0]
    before = file_sha256(store_path)
    assert before == published, "data/kvu_2026.rl does not match data/kvu_2026.sha256"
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
    """Run a named query (by name or NamedQuery) or raw Cypher and return plain dict rows."""
    from tracegraph import queries as Q
    from tracegraph.queries import NamedQuery

    def run(query, **params):
        if isinstance(query, str) and query in Q.BY_NAME:
            query = Q.BY_NAME[query]
        if isinstance(query, NamedQuery):
            params = {**query.params, **params}
            query = query.cypher
        return [service._plain(dict(r)) for r in conn.execute(query, params).fetchall()]

    return run


@pytest.fixture(scope="module")
def all_findings(conn) -> list[dict]:
    return service.findings(conn)["findings"]
