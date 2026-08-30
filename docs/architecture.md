# Architecture: HDFC Fund FAQ RAG Prototype

**Scope:** This document implements **only** [PRD.md](./PRD.md). No extra products, APIs, or data sources.  
**Style:** Single-process Python prototype. Ingest is a **separate command** from Streamlit chat (PRD §7).  
**Locked stack:** Streamlit · `sentence-transformers/all-MiniLM-L6-v2` · ChromaDB · Mistral API.

---

## 0. System view

Two runtimes, one persistent index.

```
┌─────────────────────────────────────────────────────────────┐
│  INDEX (one-shot CLI)                                        │
│  Phase 1 Data loading → 2 Chunking → 3 Embedding → 4 Store  │
└──────────────────────────────┬──────────────────────────────┘
                               │ Chroma persistent collection
                               ▼
┌─────────────────────────────────────────────────────────────┐
│  QUERY (Streamlit)                                           │
│  PII / rails (pre-LLM) → Phase 5 Retrieval → Mistral → UI    │
│  Phase 6 Retrieval testing (offline, against the same index) │
└─────────────────────────────────────────────────────────────┘
```

**Hard corpus:** the five Groww URLs in PRD §4. No crawl beyond those pages. Factsheet PDFs only if **linked from those pages** (PRD §12 default).

**Query-time rails (PRD §6.1, §6.4, E1–E10)** sit **in front of** retrieval and generation: PII block, empty/garbage, advice/returns/jailbreak classifiers. They are not a sixth data store.

**Generation (not a numbered ingest phase):** Mistral API, key from env, never committed. Prompt: answer **only** from retrieved context; ≤3 sentences; never invent numbers; one citation URL + `Last updated from sources: <ISO date>` from chunk metadata.

---

## Phase 1 — Data loading

**Purpose:** Fetch and persist **only** the five public Groww fund pages (plus in-page factsheet PDFs if linked).

| | |
|---|---|
| **In** | Allowlist of 5 URLs from PRD §4 (`fund_id`, category, canonical URL). |
| **Out** | Per fund: `raw` HTML (and optional PDF bytes), `clean` text (nav/boilerplate stripped), `url`, `ingest_date` (ISO), `factsheet_url` if found **on that page**. |
| **Store** | Local files (raw + clean). Not Chroma yet. |

**Rules**

- HTTP GET those five URLs only. Do not follow site-wide navigation, help center, blogs, or other funds.
- Strip chrome (header/footer/nav) so chunking sees fund facts, not site chrome.
- If a factsheet PDF is linked **on the same fund page**, download it and extract text; use only to support “link to official factsheet / do not compute returns” (PRD §4, §6.1). If the PDF is behind an unlisted URL not present on the page, skip (PRD §12).
- Record `ingest_date` at fetch time; this is the **Last updated from sources** value later (PRD §6.1).
- Fail closed: if a URL returns non-200 or empty body, mark that fund failed and do not invent content.

**Out of scope here:** user questions, embeddings, LLM, any URL not in the allowlist.

**Done when:** five (or N successful) clean documents exist on disk with metadata `{fund_id, url, ingest_date, factsheet_url?}`.

---

## Phase 2 — Chunking

**Purpose:** Split clean text into overlapping units sized for MiniLM, with **traceability** to one Groww URL.

| | |
|---|---|
| **In** | Clean documents from Phase 1. |
| **Out** | List of chunks: `id`, `text`, `fund_id`, `url`, `ingest_date`. |

**Rules (PRD §6.2)**

- Target chunk size **~400–600 tokens**, overlap **~50–80** tokens (character/token heuristic is acceptable for this prototype).
- Every chunk is tagged with **`fund_id`**, **`url`**, **`ingest_date`** — required for single citation and last-updated line.
- Do not merge text from two funds into one chunk.
- Optional: keep a `source_type` of `html` vs `factsheet_pdf` so retrieval testing can see which layer answered.

**Out of scope here:** embedding model, Chroma, query routing.

**Done when:** chunk JSON/list is complete and each chunk maps to exactly one of the five URLs.

---

## Phase 3 — Embedding

**Purpose:** Turn chunk text (and later the user question) into vectors with **one** local model.

| | |
|---|---|
| **In** | Chunk `text` (index time); user question string (query time). |
| **Out** | Fixed-size vectors from **`sentence-transformers/all-MiniLM-L6-v2`**. |

**Rules (PRD §6.2, §7)**

- Same model for index and query. No second embedding API.
- CPU-friendly, local Hugging Face weights. No user text stored as a “document” in Chroma except **corpus chunks** from Phase 2.
- Batch-embed chunks at ingest; embed **one query vector** per question at retrieval.

**Out of scope here:** choosing k, similarity threshold, Mistral.

**Done when:** every Phase 2 chunk has a vector from MiniLM-L6-v2.

---

## Phase 4 — Vector store

**Purpose:** Persist chunk vectors + metadata for the prototype lifetime.

| | |
|---|---|
| **In** | Embeddings + metadata `{fund_id, url, ingest_date}` (+ optional `source_type`). |
| **Out** | One **ChromaDB persistent** collection. |

**Rules (PRD §6.2, §7)**

- Single collection for this hobby index. Re-ingest command **rebuilds** (delete + upsert) so the five URLs stay the only corpus.
- Persist on disk so Streamlit does not re-scrape on every chat turn.
- **Do not** upsert user queries, PII, or chat logs into Chroma (PRD §6.4).

**Out of scope here:** query embedding, LLM, Streamlit.

**Done when:** `chroma` directory contains the five-fund index and can be opened read-only by the query app and by Phase 6 tests.

---

## Phase 5 — Retrieval logic

**Purpose:** Given a **cleared** user question, return the chunks the generator may use — or an empty/insufficient result.

This phase runs **only after** query-time gates (PRD):

1. Empty / garbage → E6, no retrieval.
2. PII regex → E5, no retrieval, no LLM, no log of raw message.
3. Advice / buy-sell / suitability / jailbreak → E1, E8: refuse path (educational link from cited page **if** we already know the fund; do not invent blog URLs).
4. Returns compare / “which is better?” → E2: refuse + **factsheet URL from cited fund page**, no computed numbers.
5. Ambiguous fact with **no fund name** → E4: ask which of the five funds; skip retrieval until named.
6. Two funds in one question → E9: clarify **or** retrieve for **one** primary fund only (one citation later).

**Retrieval algorithm (PRD §6.2)**

1. Embed question with **the same MiniLM** (Phase 3).
2. Query Chroma **top-k = 3–5**.
3. **Empty hit:** if max similarity **below threshold** (threshold chosen at build; PRD §12) **or** chunks are off-topic → treat as no hit. Response: fact is not in the **allowed five pages**; **do not web-search**.
4. Off-corpus fund (E3): if the question names a fund that is not one of the five `fund_id`s, do not retrieve other AMCs; return “Not in this prototype’s sources.”
5. Prefer chunks sharing one `url` so the answer can emit **exactly one citation** (PRD §6.1). If top-k spans two funds, drop the minority fund or refuse to mix (E9).

**Handoff to generation (PRD §6.1–6.2)**

- Context = surviving chunk texts only.
- Citation = that single `url`.
- Last-updated = that `ingest_date`.
- If context does not contain the asked fact (E7, E10): generator must say **not found in sources** and still attach the page searched — **do not invent** capital-gains UI steps or numbers.

**Out of scope here:** Streamlit chrome (welcome, three example chips, Groww colors) except as the caller of this API.

**Done when:** a function `retrieve(question) -> {chunks, url, ingest_date} | insufficient | blocked_reason` matches the rules above.

---

## Phase 6 — Retrieval testing

**Purpose:** Prove Phase 5 against the **same** Chroma index, without requiring a full UI session. Complements PRD §8 / milestone 5; this phase is **retrieval-focused**. Generation/UI rails still need a short E1–E10 log, but tests below **must** lock corpus and ranking behavior.

**How:** Offline script (or pytest) that embeds **fixed questions**, calls the same `retrieve()` as production, asserts on metadata and emptiness. No extra URLs. No production auth.

| ID | Question intent (PRD) | Assert on retrieval |
|----|------------------------|---------------------|
| R1 | Expense ratio of **HDFC Large Cap Fund Direct Growth** | Top chunks `url` = Large Cap Groww URL; `fund_id` matches. |
| R2 | ELSS lock-in | Top chunks from **ELSS** URL only. |
| R3 | Min SIP of **HDFC Small Cap** | Small Cap URL in top-k. |
| R4 | Named fund **not** in the five | No useful hits **or** explicit off-corpus branch (E3); must not return another AMC’s chunks as if in-scope. |
| R5 | Ambiguous “expense ratio” with **no** fund | Retrieval **not** required; logic must not silently pick a random fund (E4). |
| R6 | Two funds in one question | Chunks from **at most one** `url` (E9). |
| R7 | Fact unlikely on pages (e.g. invented operational steps) | Similarity below threshold **or** chunks that must not be treated as sufficient (E7/E10) — empty-hit path. |
| R8 | Re-ingest idempotency | After rebuild, R1 still cites the same allowlisted URL. |

**Not in this phase:** judging Mistral prose quality (that is E1–E10 + prompt tests). Retrieval tests **must not** call Mistral unless asserting “no LLM on PII” (E5) as a **gate** test: PII input → `retrieve` never invoked.

**Done when:** R1–R8 are recorded pass/fail next to the E1–E10 product log.

---

## Query path (assembly only)

Shown so phases 1–6 sit in one picture. No extra components.

```
User (Streamlit)
    → PII / empty / advice / returns / ambiguity gates
    → Phase 5 retrieve (MiniLM + Chroma top-k + threshold)
    → Mistral (context only; ≤3 sentences; one url; last-updated)
    → UI: answer + citation + “Facts-only. No investment advice.”
```

**Latency (PRD §7):** first **answer** in a demo session ideally &lt; 15s; ingest is **not** on the chat path.

**Secrets:** `MISTRAL_API_KEY` in `.env` / Streamlit secrets only.

---

## Explicitly not in this architecture

Anything in PRD §9: extra URLs, blogs, AMFI dumps, private back-ends, calculators, user accounts, KYC, real statement download, multi-turn personal memory, auth, extra embedding models, extra vector DBs.

---

## Build order (maps to PRD milestones)

1. Phases 1–4 → index command.  
2. Phase 5 → retrieve function.  
3. Phase 6 → R1–R8.  
4. Gates + Mistral + Streamlit (PRD §6.1, §6.3, §8) on top of Phase 5.
