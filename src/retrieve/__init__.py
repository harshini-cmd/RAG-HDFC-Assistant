"""
Phase 5 — Retrieval logic.

Public API:
    retrieve(question, top_k=5) -> RetrievalResult
    RetrievalResult

Only light modules (gates, config) are imported here; the heavy
sentence-transformers / chromadb imports stay lazy inside retrieve().
"""

from __future__ import annotations

from src.retrieve.retrieve import RetrievalResult, retrieve

__all__ = ["retrieve", "RetrievalResult"]
