"""Pure per-turn query logic for the UI (PRD §6.3).

Separated from Streamlit so it stays importable and unit-testable offline.
Contains no heavy imports; retrieve / generate are pulled in lazily per turn.
"""

from __future__ import annotations

FALLBACK_TEXT = (
    "I couldn't look up facts for that just now - the index may be "
    "rebuilding, or a service is unavailable. Please try again in a moment."
)


def _run_query(question: str) -> tuple[dict, dict]:
    """Run retrieve + generate for one question, return (user_msg, assistant_msg).

    Both display dicts share the shape used by the app message list:
    {"role", "content", "citation_url", "last_updated", "note"}.
    Any local failure (missing index, model not loading, generate not yet
    available) degrades to a friendly fallback bubble instead of raising.
    """
    question = (question or "").strip()
    user_msg = {
        "role": "user",
        "content": question,
        "citation_url": None,
        "last_updated": None,
        "note": None,
    }

    try:
        from src.retrieve import retrieve
        from src.generate import generate_answer

        result = retrieve(question, with_scores=True)
        answer = generate_answer(question, result)

        text = (answer.text if answer else "") or ""
        if not text and result.status != "ok" and result.message:
            text = result.message
        if not text:
            text = FALLBACK_TEXT

        assistant_msg = {
            "role": "assistant",
            "content": text,
            "citation_url": (answer.citation_url if answer else None) or None,
            "last_updated": (answer.last_updated if answer else None) or None,
            "note": (answer.note if answer else None) or None,
        }

        # Frontend retrieval demo: when retrieval succeeded but LLM generation is
        # unavailable (no key / API failure), surface the raw retrieved chunks so
        # the user can see what was found and from where in the UI.
        if result.status == "ok" and answer and not answer.ok and result.chunks:
            assistant_msg["retrieved"] = [
                {
                    "similarity": chunk.get("similarity"),
                    "source_type": chunk.get("source_type"),
                    "fund_id": chunk.get("fund_id"),
                    "text": chunk.get("text") or "",
                }
                for chunk in result.chunks
            ]

        return user_msg, assistant_msg
    except Exception as exc:  # noqa: BLE001 - UI must survive local failures
        return user_msg, {
            "role": "assistant",
            "content": FALLBACK_TEXT,
            "citation_url": None,
            "last_updated": None,
            "note": f"local error: {type(exc).__name__}",
        }