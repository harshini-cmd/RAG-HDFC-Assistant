"""
Phase 5 — Retrieval logic (architecture.md).

Runs only after the query-time gates (gates.classify). Given a cleared user
question, embeds it, queries the persistent Chroma index, applies a cosine
similarity threshold and single-URL reconciliation, and returns the chunks
the generator may use — or an empty/insufficient result.

All heavy imports (sentence-transformers, chromadb) are lazy / guarded so this
module stays importable without them installed. The user question is never
logged or persisted.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from src.retrieve.gates import classify

COLLECTION_NAME = "hdfc_funds"

# Minimum cosine similarity for a chunk to count as a hit. For the Chroma
# hnsw:cosine space, distance = 1 - cosine_similarity. Calibrate later if the
# retrieval tests (R1-R8) suggest it is too loose or too strict.
SIMILARITY_THRESHOLD = 0.55

FUNDS_SUMMARY = (
    "If this fact isn't in the five allowed HDFC fund pages, I can't answer "
    "it from those pages and won't search the wider web."
)

try:
    from src.config.paths import CHROMA_DIR
except ImportError:  # pragma: no cover - CHROMA_DIR being added by another agent
    from src.config.paths import DATA_DIR

    CHROMA_DIR = DATA_DIR / "chroma"


@dataclass
class RetrievalResult:
    status: Literal["ok", "insufficient", "off_corpus", "ambiguous", "blocked", "greeting"]
    chunks: list[dict]
    url: str | None = None
    ingest_date: str | None = None
    source_type: str | None = None
    reason: str | None = None
    message: str | None = None


def _insufficient(reason: str, message: str | None = None) -> RetrievalResult:
    return RetrievalResult(
        status="insufficient",
        chunks=[],
        reason=reason,
        message=message or FUNDS_SUMMARY,
    )


def _open_collection(primary_fund: str | None):  # noqa: ANN001 - chroma client
    """Lazily acquire the Chroma collection; raises on any unavailability."""
    import chromadb

    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    return client.get_collection(COLLECTION_NAME)


def retrieve(question: str, top_k: int = 5, with_scores: bool = False) -> RetrievalResult:
    gate = classify(question)

    if gate.verdict == "blocked_garbage":
        return RetrievalResult(status="blocked", chunks=[], reason="garbage", message=gate.message)
    if gate.verdict == "blocked_pii":
        return RetrievalResult(status="blocked", chunks=[], reason="pii", message=gate.message)
    if gate.verdict == "blocked_advice":
        return RetrievalResult(status="blocked", chunks=[], reason="advice", message=gate.message)
    if gate.verdict == "blocked_returns":
        return RetrievalResult(status="blocked", chunks=[], reason="returns", message=gate.message)
    if gate.verdict == "off_corpus":
        return RetrievalResult(
            status="off_corpus", chunks=[], reason="off_corpus", message=gate.message
        )
    if gate.verdict == "ambiguous":
        return RetrievalResult(
            status="ambiguous",
            chunks=[],
            reason="ambiguous_no_fund",
            message=gate.message,
        )
    if gate.verdict == "greeting":
        return RetrievalResult(
            status="greeting", chunks=[], reason="greeting", message=gate.message
        )

    # verdict is "pass" (1 fund) or "multi_fund" (>=2 funds). For multi_fund,
    # retrieve only for the FIRST matched fund (one citation later, E9).
    primary_fund = gate.funds[0] if gate.funds else None
    reason: str | None = (
        f"multi_fund_primary={primary_fund}" if gate.verdict == "multi_fund" else None
    )

    # Lazy heavy imports: embed_query pulls in sentence-transformers; both it
    # and chromadb may not be installed yet. Any failure -> index_unavailable.
    try:
        from src.embed.embed import embed_query

        vector: list[float] = embed_query(question)
        collection = _open_collection(primary_fund)
        where: dict[str, Any] | None = {"fund_id": primary_fund} if primary_fund else None
        result = collection.query(
            query_embeddings=[vector],
            n_results=top_k,
            where=where,
            include=["documents", "metadatas", "distances"],
        )
    except Exception:
        # Do not crash the UI; treat an unavailable index as "no hit".
        return _insufficient("index_unavailable")

    ids: list[str] = (result.get("ids") or [[]])[0]
    documents: list[str] = (result.get("documents") or [[]])[0]
    metadatas: list[dict] = (result.get("metadatas") or [[]])[0]
    distances: list[float] = (result.get("distances") or [[]])[0]

    # hnsw cosine: distance = 1 - cosine_similarity, so similarity = 1 - distance.
    records: list[tuple[float, dict]] = []
    for i in range(len(ids)):
        meta: dict = metadatas[i] if i < len(metadatas) else {}
        chunk = {
            "id": ids[i],
            "text": documents[i] if i < len(documents) else "",
            "fund_id": meta.get("fund_id"),
            "url": meta.get("url"),
            "ingest_date": meta.get("ingest_date"),
            "source_type": meta.get("source_type"),
        }
        sim = 1.0 - distances[i] if i < len(distances) else 0.0
        records.append((sim, chunk))

    records.sort(key=lambda t: t[0], reverse=True)

    if not records or records[0][0] < SIMILARITY_THRESHOLD:
        return _insufficient("below_threshold")

    # Single-URL reconciliation: keep only chunks sharing the best chunk's URL
    # (drop other-fund stragglers) and still meeting the similarity threshold.
    best_url = records[0][1]["url"]
    surviving: list[tuple[float, dict]] = [
        (sim, chunk)
        for sim, chunk in records
        if chunk["url"] == best_url and sim >= SIMILARITY_THRESHOLD
    ]
    if not surviving:
        return _insufficient("below_threshold")

    surviving.sort(key=lambda t: t[0], reverse=True)
    best = surviving[0][1]
    if with_scores:
        for sim, chunk in surviving:
            chunk["similarity"] = round(sim, 4)
    return RetrievalResult(
        status="ok",
        chunks=[chunk for _, chunk in surviving],
        url=best["url"],
        ingest_date=best["ingest_date"],
        source_type=best["source_type"],
        reason=reason or "ok",
        message=None,
    )


def _render(result: RetrievalResult, full: bool = False) -> None:
    """Pretty-print one retrieval result for manual testing."""
    print(f"status       : {result.status}")
    print(f"reason       : {result.reason}")
    print(f"url          : {result.url}")
    print(f"ingest_date  : {result.ingest_date}")
    print(f"source_type  : {result.source_type}")
    if result.message:
        print(f"message      : {result.message}")
    print(f"chunks       : {len(result.chunks)}")
    for i, chunk in enumerate(result.chunks, start=1):
        print(f"  [{i}] sim={chunk.get('similarity')}  id={chunk['id']}")
        if full:
            print(f"      text  : {chunk['text']}")
        else:
            print(f"      text  : {chunk['text'][:140]!r}...")
    print()


def main(argv: list[str] | None = None) -> int:
    """Backend CLI for manual retrieval testing.

    One-shot : `py -m src.retrieve.retrieve "a question" [--full]`
    REPL     : `py -m src.retrieve.retrieve [--full]`  (type questions, 'quit' to exit)

    Prints the retrieval verdict and, when a hit exists, the surviving chunks
    with their similarity, source URL, ingest date and source type. This is the
    exact same `retrieve()` production calls, minus Streamlit/Mistral. The model
    and Chroma index load once, so each REPL question answers in ~100ms.
    """
    import argparse

    parser = argparse.ArgumentParser(description="Test Phase 5 retrieval backend.")
    parser.add_argument("question", nargs="?", help="Question (omit for interactive REPL).")
    parser.add_argument("--top-k", type=int, default=5, help="Candidates per query (default 5).")
    parser.add_argument("--full", action="store_true", help="Print full chunk texts.")
    args = parser.parse_args(argv)

    if args.question:
        _render(retrieve(args.question, top_k=args.top_k, with_scores=True), full=args.full)
        return 0

    print("Retrieval tester (Phase 5) — type a question, Enter to run.")
    print("  'quit' / 'exit' to leave; Ctrl+C also exits.")
    print("-" * 60)
    try:
        while True:
            try:
                question = input("Q> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not question:
                continue
            if question.lower() in ("quit", "exit"):
                break
            print("-" * 60)
            _render(retrieve(question, top_k=args.top_k, with_scores=True), full=args.full)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
