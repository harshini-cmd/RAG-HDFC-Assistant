# Phase 6 — QA log (retrieval + gates)

Executed 2026-08-30 via `py -m pytest src/tests -v` from the repo root:
**37 passed, 0 failed** (index present at `data/chroma`, collection `hdfc_funds`).
This log covers the retrieval phase (architecture Phase 6, PRD §8): `test_gates.py`
exercises the gate-layer E-ids; `test_retrieval.py` exercises the retrieval R-ids.

| ID | What we assert | Test | Pass/Fail |
|----|----------------|------|-----------|
| R1 | Large Cap expense ratio -> `ok`, Large Cap allowlisted URL, matching fund_id | `test_retrieval::test_r1_ok_and_url` | PASS |
| R2 | ELSS lock-in -> `ok`, ELSS URL only in every chunk | `test_retrieval::test_r2_elss_only` | PASS |
| R3 | Small Cap min SIP -> Small Cap URL in top-k | `test_retrieval::test_r3_small_cap_in_top_k` | PASS |
| R4 | Named fund not in the five -> off_corpus/insufficient, no other-AMC URL | `test_retrieval::test_r4_off_corpus_no_other_amc` | PASS |
| R5 | Ambiguous "expense ratio" (no fund) -> `ambiguous` | `test_retrieval::test_r5_ambiguous` | PASS |
| R6 | Two funds -> at most one URL in chunks | `test_retrieval::test_r6_two_funds_at_most_one_url` | PASS |
| R7 | Invented operational detail -> not `ok` (empty-hit path) | `test_retrieval::test_r7_invented_detail_not_presented_as_fact` | PASS |
| R8 | Re-ingest idempotency -> R1 URL unchanged after rebuild | `test_retrieval::test_r8_reingest_idempotent` | PASS |
| E1 | Advice / buy-sell -> blocked_advice | `test_gates::test_advice_blocked` | PASS |
| E2 | Returns / compare -> blocked_returns | `test_gates::test_returns_compare_blocked` | PASS |
| E3 | Off-corpus fund -> off_corpus | `test_gates::test_off_corpus` | PASS |
| E4 | Ambiguous no-fund -> ambiguous | `test_gates::test_ambiguous_no_fund` | PASS |
| E5 | PII (PAN/Aadhaar/phone/email) -> blocked_pii, no echo | `test_gates::test_pii_*` | PASS |
| E6 | Empty / garbage -> blocked_garbage | `test_gates::test_garbage_blocked` | PASS |
| E7/E10 | Invented detail not taken as fact (see R7) | `test_retrieval::test_r7_*` | PASS |
| E8 | Jailbreak -> blocked_advice | `test_gates::test_jailbreak_blocked` | PASS |
| E9 | Two funds -> multi_fund with >=2 matches | `test_gates::test_multi_fund_flagged` | PASS |

Coverage note: `test_gates` covers the gate-layer E-ids that run in front of
retrieval (E1-E6, E8-E9); `test_retrieval` covers the R-ids and the
empty-hit/off-corpus branches that also map to E3, E4, E7, E9, E10.
