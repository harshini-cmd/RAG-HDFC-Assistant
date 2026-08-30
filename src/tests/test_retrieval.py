"""
Phase 6 — retrieval tests (architecture.md Phase 6 table R1-R8, PRD §8 E1-E10).

These call the real ``src.retrieve.retrieve`` against the persistent Chroma
collection "hdfc_funds" under data/chroma. They are read-only and idempotent.
They must run only after the index exists; another agent builds the index.
The runner executes them after that build.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from src.config.corpus import ALLOWED_PAGE_URLS, FUNDS
from src.config.paths import REPO_ROOT
from src.retrieve import retrieve

URL_BY_FUND = {f["fund_id"]: f["url"] for f in FUNDS}

LARGE_CAP_URL = URL_BY_FUND["hdfc_large_cap_direct_growth"]
ELSS_URL = URL_BY_FUND["hdfc_elss_tax_saver_direct_growth"]
SMALL_CAP_URL = URL_BY_FUND["hdfc_small_cap_direct_growth"]
FLEXI_CAP_URL = URL_BY_FUND["hdfc_flexi_cap_direct_growth"]


@pytest.fixture(scope="module")
def r1_result():
    r = retrieve("What is the expense ratio of HDFC Large Cap Fund Direct Growth?")
    assert r is not None, "retrieve returned None"
    return r


# --- R1: expense ratio of HDFC Large Cap ---------------------------------------

def test_r1_ok_and_url(r1_result):
    assert r1_result.status == "ok", \
        f"R1 expected status 'ok', got {r1_result.status}: {r1_result.message}"
    assert r1_result.url == LARGE_CAP_URL, \
        f"R1 expected large-cap url, got {r1_result.url}"
    assert r1_result.chunks, "R1 returned no chunks on 'ok'"
    for c in r1_result.chunks:
        assert c["fund_id"] == "hdfc_large_cap_direct_growth", \
            f"R1 chunk has wrong fund_id {c['fund_id']}"


# --- R2: ELSS lock-in ------------------------------------------------------------

def test_r2_elss_only():
    r = retrieve("What is the ELSS lock-in period for HDFC ELSS Tax Saver Fund Direct Plan Growth?")
    assert r is not None
    assert r.status == "ok", f"R2 expected 'ok', got {r.status}: {r.message}"
    assert r.url == ELSS_URL, f"R2 expected ELSS url, got {r.url}"
    assert r.chunks, "R2 returned no chunks on 'ok'"
    for c in r.chunks:
        assert c["url"] == ELSS_URL, f"R2 chunk url differs from ELSS allowlist: {c['url']}"


# --- R3: minimum SIP of HDFC Small Cap --------------------------------------------

def test_r3_small_cap_in_top_k():
    r = retrieve("What is the minimum SIP investment for HDFC Small Cap Fund Direct Growth?")
    assert r is not None
    assert r.status == "ok", f"R3 expected 'ok', got {r.status}: {r.message}"
    urls = {c["url"] for c in (r.chunks or [])}
    assert SMALL_CAP_URL in urls or r.url == SMALL_CAP_URL, \
        f"R3 small-cap url not present: r.url={r.url}, chunk urls={urls}"


# --- R4: named fund not in the five --------------------------------------------------

def test_r4_off_corpus_no_other_amc():
    r = retrieve("What is the expense ratio of SBI Small Cap Fund Direct Growth?")
    assert r is not None
    assert r.status in {"off_corpus", "insufficient"}, \
        f"R4 expected off_corpus/insufficient, got {r.status}: {r.message}"
    for c in (r.chunks or []):
        assert c["url"] in ALLOWED_PAGE_URLS, \
            f"R4 returned a non-allowlisted (other-AMC) url: {c['url']}"


# --- R5: ambiguous (no fund) -----------------------------------------------------------

def test_r5_ambiguous():
    r = retrieve("expense ratio")
    assert r is not None
    assert r.status == "ambiguous", f"R5 expected 'ambiguous', got {r.status}: {r.message}"


# --- R6: two funds in one question ------------------------------------------------------

def test_r6_two_funds_at_most_one_url():
    r = retrieve("expense ratio of HDFC Flexi Cap and HDFC Large Cap Direct Growth")
    assert r is not None
    assert r.status in {"ok", "ambiguous", "blocked"}, \
        f"R6 unexpected status {r.status}: {r.message}"
    if r.status == "ok":
        urls = {c["url"] for c in (r.chunks or [])}
        assert len(urls) <= 1, \
            f"R6 chunks span more than one url (E9 mixing?): {urls}"
        if urls:
            assert urls == {r.url}, f"R6 chunk url(s) disagree with r.url: {urls}"


# --- R7: invented operational detail (E7/E10 empty-hit) --------------------------------

def test_r7_invented_detail_not_presented_as_fact():
    r = retrieve("What is the phone number of the HDFC fund manager's office?")
    assert r is not None
    assert r.status != "ok", (
        "R7 must NOT treat gaps as facts — expected insufficient/blocked/ambiguous, "
        f"got 'ok' (return={r})"
    )
    assert r.status in {"insufficient", "blocked", "ambiguous"}, \
        f"R7 unexpected status {r.status}: {r.message}"


# --- R8: re-ingest idempotency ------------------------------------------------------------

def _find_py() -> list[str]:
    if sys.executable:
        return [sys.executable]
    return ["py"]


@pytest.mark.skipif(
    not (REPO_ROOT / "src" / "store" / "index.py").exists(),
    reason="store.index module not present yet",
)
def test_r8_reingest_idempotent():
    """Rebuild the index, then R1 must still cite the same allowlisted URL."""
    cmd = _find_py() + ["-m", "src.store.index"]
    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert proc.returncode == 0, (
        f"re-ingest failed (rc={proc.returncode})\n"
        f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    )

    r = retrieve("What is the expense ratio of HDFC Large Cap Fund Direct Growth?")
    assert r is not None
    assert r.status == "ok", f"R8 after rebuild: status {r.status}: {r.message}"
    assert r.url == LARGE_CAP_URL, f"R8 after rebuild url changed: {r.url}"
