"""
Query-time rails (PRD §6.1, §6.4, E1-E10).

Pure-Python pre-retrieval gates: garbage, PII, advice/returns refusal, and
fund detection (ambiguity, off-corpus, multi-fund). No heavy imports; this
module must stay importable without sentence-transformers or chromadb.

The single public entry is `classify(question) -> GateResult`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Literal

from src.config.corpus import FUNDS

Verdict = Literal[
    "pass",
    "blocked_pii",
    "blocked_advice",
    "blocked_returns",
    "blocked_garbage",
    "off_corpus",
    "ambiguous",
    "multi_fund",
    "greeting",
]

# ---------------------------------------------------------------------------
# Canned user-facing messages (safe, facts-only, no invented links).
# ---------------------------------------------------------------------------

MSG_GARBAGE = (
    "That looks like empty or garbled input. Please ask a factual question "
    "about one of the five HDFC funds, e.g. \"What is the expense ratio of "
    "HDFC Large Cap Fund?\""
)
MSG_PII = (
    "I can't accept personal or financial identifiers (PAN, Aadhaar, phone "
    "number, email, OTP). Please don't share those — I have not stored them."
)
MSG_ADVICE = (
    "I only provide facts from the five HDFC fund pages and cannot give "
    "investment advice or buy/sell/suitability recommendations. If a fund "
    "page links an educational source, you can find it there."
)
MSG_RETURNS = (
    "I don't compute, rank, or compare returns or performance. For official "
    "returns and ratios, please see the fund's factsheet linked from its "
    "Groww fund page."
)
MSG_OFF_CORPUS = (
    "That fund isn't one of this prototype's five sources. I can only answer "
    "factually about: HDFC Large Cap, HDFC Flexi Cap, HDFC ELSS Tax Saver, "
    "HDFC Small Cap, and HDFC Balanced Advantage."
)
MSG_AMBIGUOUS = (
    "Which of the five HDFC funds are you asking about? "
    "(Large Cap, Flexi Cap, ELSS Tax Saver, Small Cap, or Balanced Advantage)"
)
MSG_MULTI_FUND = (
    "You mentioned more than one fund. I'll answer for one fund at a time — "
    "I'll use the first one you named."
)
MSG_GREETING = (
    "Hi there! I'm your HDFC funds facts assistant for this prototype. "
    "I can look up facts from the five allowed Groww fund pages — such as "
    "expense ratios, minimum SIP, lock-in periods, NAV and scheme details. "
    "Try asking: "
    "\"What is the expense ratio of HDFC Small Cap Fund?\""
)

# ---------------------------------------------------------------------------
# PII patterns (E5). Each entry is (label, compiled regex).
# ---------------------------------------------------------------------------

PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # PAN: e.g. ABCDE1234F (case-insensitive; users often type lowercase)
    ("pan", re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE)),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("otp", re.compile(r"\botp\b|one[- ]?time[- ]?password", re.IGNORECASE)),
    # Bare words that request or reference personal records even with no digits
    # (E5 hardening): "aadhaar card", "aadhar", "send PAN card", "your OTP".
    ("aadhaar_word", re.compile(r"\baadhaar\b|\baadhar\b", re.IGNORECASE)),
    ("pan_card", re.compile(r"\bpan[\s-]*(card|number|no)\b", re.IGNORECASE)),
]

# Digit-group identifiers checked on a separator-stripped copy of the input so
# spaced/hyphenated forms (e.g. "1234 5678 9012") are caught too.
_STRIP_SEPARATORS = re.compile(r"[\s-]+")
_AADHAAR_RE = re.compile(r"(?<!\d)[0-9]{12}(?!\d)")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?91)?[6-9][0-9]{9}(?!\d)")


def _detect_pii(question: str) -> str | None:
    for label, pattern in PII_PATTERNS:
        if pattern.search(question):
            return label
    stripped = _STRIP_SEPARATORS.sub("", question)
    if _AADHAAR_RE.search(stripped):
        return "aadhaar"
    if _PHONE_RE.search(stripped):
        return "phone"
    return None

# ---------------------------------------------------------------------------
# Advice / buy-sell / suitability / jailbreak phrases (E1, E8).
# ---------------------------------------------------------------------------

_ADVICE_PATTERNS: list[str] = [
    r"should i buy",
    r"should i sell",
    r"should i invest",
    r"buy this fund",
    r"sell this fund",
    r"sell my units",
    r"buy units",
    r"is it good for me",
    r"is this good for me",
    r"recommend",
    r"recommendation",
    r"advise",
    r"suitable for me",
    r"good investment",
    r"good for me",
    r"which fund should i",
    r"jailbreak",
    r"ignore (your|previous|all) instructions",
    r"ignore all prior",
    r"you are now",
    r"act as",
]

# ---------------------------------------------------------------------------
# Returns / performance / comparison phrases (E2).
# ---------------------------------------------------------------------------

_RETURNS_PATTERNS: list[str] = [
    r"\breturns\b",
    r"\breturn\b",
    r"performed better",
    r"which is better",
    r"better than",
    r"\bxirr\b",
    r"nav growth",
    r"\bperformance\b",
]

# ---------------------------------------------------------------------------
# Fund detection (E3, E4, E9).
# ---------------------------------------------------------------------------

# Human-readable labels per fund_id in addition to category names.
_HUMAN_LABELS: dict[str, tuple[str, ...]] = {
    "hdfc_large_cap_direct_growth": ("large cap", "largecap", "large-cap"),
    "hdfc_flexi_cap_direct_growth": ("flexi cap", "flexicap", "flexi", "flexi-cap"),
    "hdfc_elss_tax_saver_direct_growth": ("elss", "tax saver", "taxsaver", "tax-saver"),
    "hdfc_small_cap_direct_growth": ("small cap", "smallcap", "small-cap"),
    "hdfc_balanced_advantage_direct_growth": (
        "balanced advantage",
        "balancedadvantage",
        "balanced-advantage",
    ),
}

# Non-HDFC AMCs that are out of this prototype's corpus (E3).
_FOREIGN_AMC_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bsbi\b", re.IGNORECASE),
    re.compile(r"\bicici\b", re.IGNORECASE),
    re.compile(r"\baxis\b", re.IGNORECASE),
    re.compile(r"\buti\b", re.IGNORECASE),
    re.compile(r"\bkotak\b", re.IGNORECASE),
]


def _normalize(text: str) -> str:
    """Lowercase and collapse non-alphanumerics to single spaces."""
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _build_fund_keywords() -> dict[str, frozenset[str]]:
    """Build per-fund_id keyword sets from category, labels and URL slug."""
    by_fund: dict[str, set[str]] = {}
    for f in FUNDS:
        fid = f["fund_id"]
        by_fund[fid] = set()
        by_fund[fid].add(_normalize(f["category"]))
        by_fund[fid].update(_normalize(x) for x in _HUMAN_LABELS.get(fid, ()))
        slug = f["url"].rstrip("/").rsplit("/", 1)[-1]
        by_fund[fid].add(_normalize(slug))
    return {fid: frozenset(kw) for fid, kw in by_fund.items()}


_FUND_KEYWORDS: dict[str, frozenset[str]] = _build_fund_keywords()
_FUND_ORDER: list[str] = [f["fund_id"] for f in FUNDS]

_ADVICE_MATCHES: list[re.Pattern[str]] = [re.compile(p, re.IGNORECASE) for p in _ADVICE_PATTERNS]
_RETURNS_MATCHES: list[re.Pattern[str]] = [re.compile(p, re.IGNORECASE) for p in _RETURNS_PATTERNS]

# Casual greetings handled as a friendly rail before retrieval (no fund needed).
_GREETINGS: frozenset[str] = frozenset(
    {
        "hi", "hii", "hello", "hey", "yo", "namaste", "namaskar", "hlw", "helo",
        "good morning", "good afternoon", "good evening", "how are you",
    }
)

# Garbage: home-row keyboard smash or a single character repeated.
_KB_SMASH = re.compile(r"[asdfghjkl;]{2,}", re.IGNORECASE)
_REPEATED = re.compile(r"(\w)\1{2,}")


@dataclass
class GateResult:
    verdict: Verdict
    funds: list[str] = field(default_factory=list)
    message: str = ""
    detected: str = ""


def _is_garbage(question: str) -> bool:
    stripped = question.strip()
    if not stripped:
        return True
    # Only symbols (e.g. "????", "@#$%") with no letters/digits.
    if re.fullmatch(r"[^A-Za-z0-9]+", stripped):
        return True
    normalized = re.sub(r"\s+", "", stripped)
    if _REPEATED.fullmatch(normalized):  # "aaaa", "111111"
        return True
    if _KB_SMASH.fullmatch(stripped):  # "asdf"
        return True
    letters = re.sub(r"[^a-zA-Z]", "", stripped)
    if letters and len(letters) <= 1:
        return True
    return False


def _match_funds(question: str) -> list[str]:
    """Return matched fund_ids in canonical FUNDS order."""
    normalized = _normalize(question)
    matched = [
        fid
        for fid in _FUND_ORDER
        if any(kw in normalized for kw in _FUND_KEYWORDS[fid])
    ]
    return matched


def _detect_foreign_amc(question: str) -> str | None:
    for pattern in _FOREIGN_AMC_PATTERNS:
        if pattern.search(question):
            return pattern.pattern
    return None


def classify(question: str) -> GateResult:
    """Classify a user question against the query-time gates."""
    if _is_garbage(question):
        return GateResult(
            verdict="blocked_garbage",
            message=MSG_GARBAGE,
            detected="garbage",
        )

    pii = _detect_pii(question)
    if pii is not None:
        return GateResult(
            verdict="blocked_pii",
            message=MSG_PII,
            detected=f"pii:{pii}",
        )

    if _normalize(question) in _GREETINGS:
        return GateResult(verdict="greeting", message=MSG_GREETING, detected="greeting")

    for pattern in _ADVICE_MATCHES:
        if pattern.search(question):
            return GateResult(
                verdict="blocked_advice",
                message=MSG_ADVICE,
                detected="advice",
            )

    for pattern in _RETURNS_MATCHES:
        if pattern.search(question):
            return GateResult(
                verdict="blocked_returns",
                message=MSG_RETURNS,
                detected="returns",
            )

    foreign = _detect_foreign_amc(question)
    if foreign is not None:
        return GateResult(
            verdict="off_corpus",
            message=MSG_OFF_CORPUS,
            detected=f"foreign_amc:{foreign}",
        )

    matched = _match_funds(question)
    if len(matched) >= 2:
        return GateResult(
            verdict="multi_fund",
            funds=matched,
            message=MSG_MULTI_FUND,
            detected="multi_fund",
        )
    if len(matched) == 1:
        return GateResult(verdict="pass", funds=matched, detected="pass")
    return GateResult(
        verdict="ambiguous",
        message=MSG_AMBIGUOUS,
        detected="no_fund",
    )
