"""
Phase 3 — Embedding (architecture.md).

One local model (sentence-transformers/all-MiniLM-L6-v2) is used for both
indexed chunk text and the user query. The model loads lazily so importing
this module does not trigger a download.
"""

from __future__ import annotations

from typing import Any

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

_model: Any = None


def _get_model() -> Any:
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer

        _model = SentenceTransformer(MODEL_NAME)
    return _model


def embed_texts(texts: list[str]) -> list[list[float]]:
    return _get_model().encode(texts, normalize_embeddings=True).tolist()


def embed_query(text: str) -> list[float]:
    return _get_model().encode(text, normalize_embeddings=True).tolist()
