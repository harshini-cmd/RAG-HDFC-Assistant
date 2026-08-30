"""Groww-inspired Streamlit app for the HDFC fund FAQ prototype (PRD §6.3).

Start: py -m streamlit run src/ui/app.py
Per-turn logic lives in src.ui.query._run_query so it stays unit-testable
without launching Streamlit.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Streamlit adds only the script's directory to sys.path; on a host like Render
# the repo root is not present, so expose it explicitly for `src.*` imports.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import streamlit as st

from src.ui.query import _run_query

ACCENT = "#00D09C"
FACTS_NOTE = "Facts-only. No investment advice."
WELCOME = (
    "Hi! I'm your friendly HDFC funds assistant for this prototype. Ask me "
    "anything factual about the five HDFC Direct Growth funds - like expense "
    "ratios, minimum SIP, lock-in periods and NAV details. Short, cited, "
    "no-nonsense answers, always grounded in the official pages."
)

EXAMPLE_QUESTIONS: tuple[str, str, str] = (
    "What is the expense ratio of HDFC Large Cap Fund Direct Growth?",
    "What is the ELSS lock-in for HDFC ELSS Tax Saver Fund Direct Plan Growth?",
    "What is the minimum SIP of HDFC Small Cap Fund Direct Growth?",
)

_CSS = f"""
<style>
:root {{
  color-scheme: light;
  --groww: {ACCENT};
  --groww-dark: #03231a;
  --background-color: #ffffff;
  --secondary-background-color: #f6f8f7;
  --text-color: #111111;
  --primary-color: {ACCENT};
}}

/* Hide Streamlit chrome so there is no black band / toolbar above the page */
header[data-testid="stHeader"],
[data-testid="stToolbar"],
[data-testid="stDecoration"],
[data-testid="stStatusWidget"] {{
  display: none !important;
}}

.stApp {{ background-color: #ffffff; color: #111111; }}
.block-container {{
  padding-top: 0.6rem;
  padding-bottom: 9.5rem;
  max-width: 780px;
}}

/* Accent strip + brand title */
.ui-accent-bar {{
  height: 3px;
  background: linear-gradient(90deg, {ACCENT}, #00b48a);
  border-radius: 2px;
  margin-bottom: 0.7rem;
}}
.ui-title {{
  font-size: 1.9rem;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: #111111;
}}
.ui-title span {{ color: {ACCENT}; }}

/* Force dark, readable text everywhere regardless of browser dark mode */
html, body, .stApp, .block-container {{
  color: #111111 !important;
  -webkit-text-fill-color: #111111 !important;
}}
[data-testid="stMarkdownContainer"],
[data-testid="stMarkdownContainer"] p,
.stMarkdown,
.stMarkdown p,
[data-testid="stChatMessage"],
[data-testid="stChatMessage"] p {{
  color: #111111 !important;
}}
[data-testid="stChatMessage"] a {{ color: #006b4f; }}
[data-testid="stChatMessage"] caption {{
  color: #4a6b5f !important;
}}

.stButton > button,
[data-testid="stButton"] > button {{
  background-color: var(--groww);
  color: var(--groww-dark);
  border: 1px solid #00b48a;
  border-radius: 24px;
  font-weight: 600;
  height: auto;
  min-height: 3.2rem;
  padding: 0.5rem 0.75rem;
  width: 100%;
  white-space: normal;
  line-height: 1.3;
}}
.stButton > button:hover,
[data-testid="stButton"] > button:hover {{
  background-color: #00b48a;
  color: #ffffff;
  border-color: #00b48a;
}}

[data-testid="stChatMessage"] {{ margin-bottom: 0.65rem; }}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageUser"]) {{
  background-color: #e6fbf3;
  border: 1px solid var(--groww);
  border-radius: 16px 16px 4px 16px;
  padding: 0.55rem 0.9rem;
}}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAssistant"]) {{
  background-color: #f5f8f6;
  border-radius: 16px 16px 16px 4px;
  padding: 0.55rem 0.9rem;
}}

/* Bot answers always render in plain black text */
[data-testid="stChatMessageAssistant"],
[data-testid="stChatMessageAssistant"] p,
[data-testid="stChatMessageAssistant"] li {{
  color: #000000 !important;
}}
[data-testid="stChatMessageAssistant"] a {{ color: #006b4f; }}
[data-testid="stChatMessageAssistant"] caption {{
  color: #4a6b5f !important;
}}

/* Pin the chat input to the bottom: white pill, Groww green outline */
section[data-testid="stChatInput"] {{
  position: fixed;
  bottom: 1rem;
  left: 50%;
  transform: translateX(-50%);
  z-index: 20;
  width: min(700px, calc(100% - 2.5rem));
  border: 1.5px solid {ACCENT};
  border-radius: 26px;
  background-color: #ffffff;
  box-shadow: 0 6px 20px rgba(3, 35, 26, 0.10);
}}
section[data-testid="stChatInput"] > div,
section[data-testid="stChatInput"] div[data-baseweb],
section[data-testid="stChatInput"] [role="textbox"] {{
  background-color: #ffffff !important;
  border: none !important;
  box-shadow: none !important;
}}
section[data-testid="stChatInput"] textarea {{
  color: #111111 !important;
  background: transparent !important;
  caret-color: {ACCENT};
}}
section[data-testid="stChatInput"] textarea::placeholder {{
  color: #8fa49b !important;
}}

.facts-note {{
  color: var(--groww-dark);
  background: #e6fbf3;
  border-left: 4px solid var(--groww);
  padding: 0.4rem 0.8rem;
  border-radius: 6px;
  font-size: 0.85rem;
  font-weight: 600;
}}
</style>
"""


def _inject_style() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def _render_header() -> None:
    st.markdown('<div class="ui-accent-bar"></div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="ui-title">HDFC Funds <span>FAQ</span></div>',
        unsafe_allow_html=True,
    )
    st.caption("Official fund facts from the five HDFC pages on Groww.")


def _render_examples() -> str | None:
    left, mid, right = st.columns(3, gap="small")
    with left:
        if st.button(EXAMPLE_QUESTIONS[0], key="example_0"):
            return EXAMPLE_QUESTIONS[0]
    with mid:
        if st.button(EXAMPLE_QUESTIONS[1], key="example_1"):
            return EXAMPLE_QUESTIONS[1]
    with right:
        if st.button(EXAMPLE_QUESTIONS[2], key="example_2"):
            return EXAMPLE_QUESTIONS[2]
    return None


def _render_messages() -> None:
    for msg in st.session_state["messages"]:
        _render_one(msg)


def _render_one(msg: dict) -> None:
    with st.chat_message(msg["role"]):
        st.markdown(msg.get("content") or "")
        if msg["role"] == "assistant":
            url = msg.get("citation_url")
            date = msg.get("last_updated")
            note = msg.get("note")
            if url:
                st.markdown(f"**Source:** [{url}]({url})")
            if date:
                st.caption(f"Last updated from sources: {date}")
            if note:
                st.caption(f"_{note}_")
            retrieved = msg.get("retrieved")
            if retrieved:
                with st.expander("Retrieved context (LLM unavailable)"):
                    for i, chunk in enumerate(retrieved, start=1):
                        sim = chunk.get("similarity")
                        label = chunk.get("fund_id") or f"chunk {i}"
                        if sim is not None:
                            label = f"{label}  (sim {sim:.3f})"
                        st.markdown(f"**{i}. {label}**  ·  _{chunk.get('source_type')}_")
                        st.markdown(f"> {(chunk.get('text') or '')[:600]}")


def _render_facts_note() -> None:
    st.markdown(
        f'<div class="facts-note">{FACTS_NOTE}</div>',
        unsafe_allow_html=True,
    )


st.set_page_config(page_title="HDFC Funds FAQ Assistant", layout="centered")

_inject_style()
_render_header()
st.markdown(WELCOME)
_render_facts_note()

picked = _render_examples()

if "messages" not in st.session_state:
    st.session_state["messages"] = []

_render_messages()

submitted = st.chat_input(
    "Ask about the five HDFC funds - e.g. expense ratio, minimum SIP, lock-in…"
)
question = picked if picked is not None else submitted

if question:
    with st.spinner("Looking up facts…"):
        user_msg, assistant_msg = _run_query(question)
    st.session_state["messages"].append(user_msg)
    st.session_state["messages"].append(assistant_msg)
    _render_one(user_msg)
    _render_one(assistant_msg)