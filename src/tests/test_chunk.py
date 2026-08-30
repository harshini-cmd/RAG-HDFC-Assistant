"""
Phase 6 — corpus invariant tests (architecture.md Phase 2 rules).

These are pure-data tests over data/chunks/chunks.json: they never touch the
Chroma index or gates. They lock the corpus contract declared in PRD §4/§6.2.
"""

from __future__ import annotations

VALID_SOURCE_TYPES = frozenset({"html", "factsheet_pdf"})
REQUIRED_KEYS = frozenset({"id", "text", "fund_id", "url", "ingest_date", "source_type"})


def test_every_chunk_url_allowlisted(chunks, allowed_urls):
    bad = [c["id"] for c in chunks if c["url"] not in allowed_urls]
    assert not bad, f"chunks with non-allowlisted url: {bad}"


def test_chunk_ids_unique(chunks):
    ids = [c["id"] for c in chunks]
    dupes = {i for i in ids if ids.count(i) > 1}
    assert not dupes, f"duplicate chunk ids: {dupes}"


def test_every_chunk_has_required_keys(chunks):
    bad = [c["id"] for c in chunks if REQUIRED_KEYS - set(c)]
    assert not bad, f"chunks missing required keys: {bad}"


def test_source_type_is_valid(chunks):
    bad = [(c["id"], c.get("source_type")) for c in chunks
           if c.get("source_type") not in VALID_SOURCE_TYPES]
    assert not bad, f"chunks with invalid source_type: {bad}"


def test_fund_id_in_five_funds(chunks, fund_ids):
    fund_set = set(fund_ids)
    bad = [(c["id"], c.get("fund_id")) for c in chunks
           if c.get("fund_id") not in fund_set]
    assert not bad, f"chunks with unknown fund_id: {bad}"


def test_one_fund_per_chunk(chunks, fund_ids):
    """No cross-fund merging: each fund_id maps to exactly one allowlisted url."""
    fund_set = set(fund_ids)
    bad = [c["id"] for c in chunks
           if c.get("fund_id") not in fund_set or c.get("url") not in {u for f, u in _FUND_URLS()}]
    assert not bad, f"chunks with a fund_id not matching an allowlisted url: {bad}"

    by_fund: dict[str, set[str]] = {}
    for c in chunks:
        by_fund.setdefault(c["fund_id"], set()).add(c["url"])
    multi = {f: urls for f, urls in by_fund.items() if len(urls) > 1}
    assert not multi, f"fund_id spans multiple urls (cross-fund merging?): {multi}"


def _FUND_URLS():
    from src.config.corpus import FUNDS

    return [(f["fund_id"], f["url"]) for f in FUNDS]


def test_ingest_date_non_empty(chunks):
    bad = [c["id"] for c in chunks if not (c.get("ingest_date") or "").strip()]
    assert not bad, f"chunks with empty ingest_date: {bad}"


def test_chunks_cover_all_five_funds(chunks, fund_ids):
    missing = set(fund_ids) - {c["fund_id"] for c in chunks}
    assert not missing, f"no chunks present for fund(s): {missing}"
