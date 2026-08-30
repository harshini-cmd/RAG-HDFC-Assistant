"""On-disk layout from architecture.md (data/raw, data/clean)."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
RAW_HTML_DIR = DATA_DIR / "raw" / "html"
RAW_PDF_DIR = DATA_DIR / "raw" / "pdf"
CLEAN_DIR = DATA_DIR / "clean"
CHUNKS_DIR = DATA_DIR / "chunks"
CHROMA_DIR = DATA_DIR / "chroma"
EMBEDDINGS_DIR = DATA_DIR / "embeddings"


def ensure_data_dirs() -> None:
    for path in (RAW_HTML_DIR, RAW_PDF_DIR, CLEAN_DIR, CHUNKS_DIR, CHROMA_DIR, EMBEDDINGS_DIR):
        path.mkdir(parents=True, exist_ok=True)
