"""
Phase 2 — Chunking (architecture.md).

Read Phase 1 clean documents from data/clean and split each into overlapping
chunks sized for MiniLM (~400-600 tokens, overlap ~50-80; character/token
heuristic). Every chunk is tagged with fund_id, url, ingest_date and a
source_type (html vs factsheet_pdf). Never merge two funds into one chunk.
Writes data/chunks/chunks.json plus a manifest summary.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from typing import Any

from src.config.corpus import ALLOWED_PAGE_URLS, FUNDS
from src.config.paths import CHUNKS_DIR, CLEAN_DIR, ensure_data_dirs

CHARS_PER_TOKEN = 4
TARGET_CHUNK_TOKENS = 500
OVERLAP_TOKENS = 60

PDF_SECTION_MARKER = "Factsheet PDF text:"
VALID_SOURCE_TYPES = frozenset({"html", "factsheet_pdf"})

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\s*;\s+|\s*\|\s*")
_FUND_IDS = frozenset(fund["fund_id"] for fund in FUNDS)


def estimate_tokens(text: str) -> int:
    return max(1, round(len(text) / CHARS_PER_TOKEN))


def split_units(text: str) -> list[str]:
    """Split a document into small line/sentence units easy to pack."""
    units: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if estimate_tokens(line) > TARGET_CHUNK_TOKENS:
            for part in _SENTENCE_SPLIT.split(line):
                part = part.strip()
                if part:
                    units.append(part)
        else:
            units.append(line)
    return units


def chunk_units(units: list[str]) -> list[str]:
    """Greedy packing to ~TARGET_CHUNK_TOKENS with ~OVERLAP_TOKENS overlap."""
    chunks: list[str] = []
    i, n = 0, len(units)
    while i < n:
        window: list[str] = []
        tokens = 0
        j = i
        while j < n and tokens + estimate_tokens(units[j]) <= TARGET_CHUNK_TOKENS:
            window.append(units[j])
            tokens += estimate_tokens(units[j])
            j += 1
        if not window:
            window.append(units[i])
            j = i + 1
        chunks.append("\n".join(window))
        if j >= n:
            break
        back = 0
        k = j - 1
        while k >= i and back < OVERLAP_TOKENS:
            back += estimate_tokens(units[k])
            k -= 1
        i = max(i + 1, k + 1)
    return chunks


def _source_sections(text: str) -> list[tuple[str, str]]:
    idx = text.find(PDF_SECTION_MARKER)
    if idx == -1:
        return [("html", text.strip())]
    html_part = text[:idx].strip()
    pdf_part = text[idx + len(PDF_SECTION_MARKER):].strip()
    sections = [("html", html_part)] if html_part else []
    if pdf_part:
        sections.append(("factsheet_pdf", pdf_part))
    return sections


def chunk_document(doc: dict[str, Any]) -> list[dict[str, Any]]:
    fund_id = doc["fund_id"]
    url = doc["url"]
    ingest_date = doc["ingest_date"]
    text = doc.get("text", "")
    chunks: list[dict[str, Any]] = []
    for source_type, section in _source_sections(text):
        for chunk_text in chunk_units(split_units(section)):
            chunks.append(
                {
                    "id": f"{fund_id}__{len(chunks):04d}",
                    "text": chunk_text,
                    "fund_id": fund_id,
                    "url": url,
                    "ingest_date": ingest_date,
                    "source_type": source_type,
                }
            )
    return chunks


def load_clean_documents() -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    for fund in FUNDS:
        path = CLEAN_DIR.joinpath(f"{fund['fund_id']}.json")
        if not path.exists():
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("status") == "ok":
            docs.append(doc)
    docs.sort(key=lambda d: d["fund_id"])
    return docs


def validate_chunks(chunks: list[dict[str, Any]]) -> None:
    if not chunks:
        raise ValueError("no chunks produced from clean documents")
    for chunk in chunks:
        if chunk["fund_id"] not in _FUND_IDS:
            raise ValueError(f"chunk references unknown fund_id: {chunk['fund_id']}")
        if chunk["url"] not in ALLOWED_PAGE_URLS:
            raise ValueError(f"chunk url not on allowlist: {chunk['url']}")
        if chunk["source_type"] not in VALID_SOURCE_TYPES:
            raise ValueError(f"bad source_type: {chunk['source_type']}")
        if not chunk["text"].strip():
            raise ValueError(f"empty chunk text for id={chunk['id']}")


def chunk_corpus() -> dict[str, Any]:
    ensure_data_dirs()
    docs = load_clean_documents()
    all_chunks: list[dict[str, Any]] = []
    for doc in docs:
        all_chunks.extend(chunk_document(doc))
    validate_chunks(all_chunks)

    CHUNKS_DIR.joinpath("chunks.json").write_text(
        json.dumps(all_chunks, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    funds_summary: dict[str, dict[str, Any]] = {}
    for doc in docs:
        count = sum(1 for c in all_chunks if c["fund_id"] == doc["fund_id"])
        funds_summary[doc["fund_id"]] = {"url": doc["url"], "chunk_count": count}
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_chunks": len(all_chunks),
        "target_chunk_tokens": TARGET_CHUNK_TOKENS,
        "overlap_tokens": OVERLAP_TOKENS,
        "funds": funds_summary,
    }
    CHUNKS_DIR.joinpath("manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    manifest = chunk_corpus()
    print(f"Chunked {manifest['total_chunks']} chunks -> {CHUNKS_DIR}")
    for fund_id, info in manifest["funds"].items():
        print(f"  {fund_id}: {info['chunk_count']} chunks")
    return 0


if __name__ == "__main__":
    sys.exit(main())