"""
Generation — Mistral-backed answers from retrieved chunks (architecture.md,
"Query path" / "Generation"; PRD §6.1-6.2).

Builds a facts-only system prompt and a verbatim-context user prompt, POSTs to
the Mistral chat-completions REST endpoint, and returns an Answer dataclass.
The API key is read from the environment (MISTRAL_API_KEY) and never logged or
persisted. Every degraded path returns an ok=False Answer instead of raising.
Only the standard library is used (urllib.request), so the module imports even
without a key or network access.
"""

from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.retrieve.retrieve import RetrievalResult

from src.config.paths import REPO_ROOT

# Mistral model id chosen for the cheapest model that follows instructions
# (PRD §12 reserves the exact id; mistral-small-latest is the default).
MISTRAL_API_URL = "https://api.mistral.ai/v1/chat/completions"
MISTRAL_MODEL = "mistral-small-latest"
REQUEST_TIMEOUT = 30  # seconds, per PRD §7 first-answer latency
# Mistral API key from env. Never commit it; documented in README, not in git.
MISTRAL_API_KEY_ENV = "MISTRAL_API_KEY"

MISSING_KEY_TEXT = (
    "Generation unavailable: set MISTRAL_API_KEY. Retrieval found the sources."
)
API_ERROR_TEXT = (
    "Generation unavailable: the Mistral request failed. Retrieval found the sources."
)
EMPTY_OUTPUT_TEXT = "Generation unavailable: the model returned an empty answer."


@dataclass
class Answer:
    text: str
    citation_url: str | None = None
    last_updated: str | None = None
    ok: bool = False
    note: str | None = None


def load_env_file(path: Path) -> None:
    """Minimal stdlib .env loader: KEY=VALUE lines, '#' comments, optional quotes.

    Uses os.environ.setdefault so a real shell variable always wins over the
    file. Missing/unreadable file is silently ignored.
    """
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if not key or not (key[0].isalpha() or key[0] == "_") or not all(
            c.isalnum() or c == "_" for c in key
        ):
            continue
        if os.environ.get(key) is None:
            os.environ[key] = value


_ENV_FILE_LOADED = False


def _ensure_env_file() -> None:
    """Load <repo>/ .env once; used before reading any API key."""
    global _ENV_FILE_LOADED
    if _ENV_FILE_LOADED:
        return
    _ENV_FILE_LOADED = True
    load_env_file(REPO_ROOT / ".env")


def mistral_api_key() -> str:
    """Read the Mistral API key from .env or the environment (or "")."""
    _ensure_env_file()
    return os.environ.get(MISTRAL_API_KEY_ENV, "")


def build_system_prompt() -> str:
    """Facts-only system rules: answer only from context, <= 3 sentences."""
    return (
        "You are a facts-only assistant for a prototype that answers questions "
        "about five HDFC mutual funds using ONLY the retrieved page snippets "
        "supplied in the user message. Follow these rules strictly: "
        "1) Answer ONLY from the snippets; do not use outside knowledge. "
        "2) Use at most 3 sentences. "
        "3) Never invent numbers, percentages, dates, or operational steps; if "
        "a fact is not present in the snippets, say it is not in the sources. "
        "4) Never give investment advice, opinions, buy/sell recommendations, "
        "suitability guidance, or return calculations. "
        "5) Do not repeat the citation URL or last-updated date in your answer; "
        "the interface renders those separately. "
        "6) Use a warm, friendly, approachable tone while keeping every fact "
        "grounded in the snippets. "
        "If the snippets contain no usable content, say the fact is not in the "
        "allowed sources."
    )


def build_user_prompt(question: str, chunks: list[dict]) -> str:
    """Verbatim chunk texts (URL + fact number prefixed) followed by the question."""
    lines = [
        "Here are the retrieved source snippets. Ground your answer strictly in them.",
        "",
    ]
    if not chunks:
        lines.append("No source snippets were retrieved.")
        lines.append("")
    else:
        for i, chunk in enumerate(chunks, start=1):
            url = chunk.get("url") or "unknown"
            text = chunk.get("text") or ""
            lines.append(f"Source {i}")
            lines.append(f"URL: {url}")
            lines.append(f"Fact text: {text}")
            lines.append("")
    lines.append(f"Question: {question}")
    return "\n".join(lines).strip()


def _chat_completion(system_prompt: str, user_prompt: str) -> str:
    """POST to Mistral and return stripped message content ("" on bad shape)."""
    payload: dict[str, Any] = {
        "model": MISTRAL_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    request = urllib.request.Request(
        MISTRAL_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {mistral_api_key()}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        body = json.loads(response.read().decode("utf-8"))
    content = body["choices"][0]["message"]["content"]
    if not isinstance(content, str):
        return ""
    return content.strip()


def generate_answer(question: str, result: RetrievalResult) -> Answer:
    """Single public entry: turn a retrieval result into an Answer."""
    if result.status == "greeting":
        return Answer(text=result.message or "", ok=True, note=None)

    if result.status != "ok":
        return Answer(
            text=result.message or "",
            citation_url=result.url,
            last_updated=result.ingest_date,
            ok=False,
            note="no retrieval",
        )

    if not mistral_api_key():
        return Answer(
            text=MISSING_KEY_TEXT,
            citation_url=result.url,
            last_updated=result.ingest_date,
            ok=False,
            note="missing_key",
        )

    system_prompt = build_system_prompt()
    user_prompt = build_user_prompt(question, result.chunks)

    try:
        text = _chat_completion(system_prompt, user_prompt)
    except Exception as exc:
        # Never crash the UI; never leak exception details to the user.
        return Answer(
            text=API_ERROR_TEXT,
            citation_url=result.url,
            last_updated=result.ingest_date,
            ok=False,
            note=f"api_error: {type(exc).__name__}",
        )

    if not text:
        return Answer(
            text=EMPTY_OUTPUT_TEXT,
            citation_url=result.url,
            last_updated=result.ingest_date,
            ok=False,
            note="empty_output",
        )

    return Answer(
        text=text,
        citation_url=result.url,
        last_updated=result.ingest_date,
        ok=True,
        note=None,
    )