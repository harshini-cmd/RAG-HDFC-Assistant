"""
Generation — Mistral-backed answers from retrieved chunks (architecture.md).

Public API:
    generate_answer(question, result) -> Answer
    Answer
    build_system_prompt()
    build_user_prompt(question, chunks)
    mistral_api_key()
    MISTRAL_API_URL
    MISTRAL_MODEL

Only the standard library is imported here; the Mistral call stays lazy inside
generate_answer() and RetrievalResult is type-checked, not imported at runtime.
"""

from __future__ import annotations

from src.generate.generate import (
    MISTRAL_API_URL,
    MISTRAL_MODEL,
    Answer,
    build_system_prompt,
    build_user_prompt,
    generate_answer,
    mistral_api_key,
)

__all__ = [
    "MISTRAL_API_URL",
    "MISTRAL_MODEL",
    "Answer",
    "build_system_prompt",
    "build_user_prompt",
    "generate_answer",
    "mistral_api_key",
]