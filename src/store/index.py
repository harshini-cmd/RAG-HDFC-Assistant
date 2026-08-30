"""
Phase 4 — Vector store (architecture.md).

Persist Phase 2 chunks as embeddings + metadata in a single ChromaDB
persistent collection at CHROMA_DIR. Rebuilds by deleting any existing
collection, so the five allowlisted funds remain the only corpus.
"""

from __future__ import annotations

import json
import sys
from typing import Any

import chromadb

from src.config.paths import CHROMA_DIR, CHUNKS_DIR, EMBEDDINGS_DIR, ensure_data_dirs
from src.embed.embed import embed_texts

COLLECTION_NAME = "hdfc_funds"
CHUNKS_FILE = CHUNKS_DIR / "chunks.json"


def _get_collection() -> tuple[chromadb.PersistentClient, Any]:
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )
    return client, collection


def build_index() -> dict:
    ensure_data_dirs()
    chunks = json.loads(CHUNKS_FILE.read_text(encoding="utf-8"))

    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    try:
        client.delete_collection(COLLECTION_NAME)
    except chromadb.errors.NotFoundError:
        pass
    collection = client.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    vectors = embed_texts([c["text"] for c in chunks])
    collection.add(
        ids=[c["id"] for c in chunks],
        documents=[c["text"] for c in chunks],
        embeddings=vectors,
        metadatas=[
            {
                "fund_id": c["fund_id"],
                "url": c["url"],
                "ingest_date": c["ingest_date"],
                "source_type": c["source_type"],
            }
            for c in chunks
        ],
    )

    counts: dict[str, int] = {}
    for c in chunks:
        counts[c["fund_id"]] = counts.get(c["fund_id"], 0) + 1

    embeddings_file = _write_embeddings(chunks, vectors)

    return {
        "total": len(chunks),
        "funds": dict(sorted(counts.items())),
        "collection": COLLECTION_NAME,
        "path": str(CHROMA_DIR),
        "embeddings_file": str(embeddings_file),
    }


def _write_embeddings(chunks: list[dict], vectors: list[list[float]]) -> Any:
    """Export every chunk's vector to a visible JSONL file for inspection.

    The authoritative copy stays in Chroma; this is a read-only audit export
    regenerated on every index build.
    """
    out = EMBEDDINGS_DIR / "embeddings.jsonl"
    with out.open("w", encoding="utf-8") as fh:
        for chunk, vector in zip(chunks, vectors):
            fh.write(
                json.dumps(
                    {
                        "id": chunk["id"],
                        "fund_id": chunk["fund_id"],
                        "url": chunk["url"],
                        "ingest_date": chunk["ingest_date"],
                        "source_type": chunk["source_type"],
                        "dim": len(vector),
                        "vector": [float(x) for x in vector],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    return out


def main() -> int:
    summary = build_index()
    print(f"Indexed {summary['total']} chunks into '{summary['collection']}'")
    for fund_id, count in summary["funds"].items():
        print(f"  {fund_id}: {count}")
    print(f"Collection count: {summary['total']}")
    print(f"Embeddings export: {summary['embeddings_file']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
