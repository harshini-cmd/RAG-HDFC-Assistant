"""
Phase 1 — Data loading (architecture.md).

Fetch only the five allowlisted Groww URLs. Persist raw HTML (and in-page
factsheet PDFs if linked). Write clean text + metadata. Fail closed on
non-200 or empty body. Does not write Chroma, chunks, or embeddings.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

from src.config.corpus import ALLOWED_PAGE_URLS, FUNDS, GROWW_PAGE_NETLOC, FundSpec
from src.config.paths import CLEAN_DIR, RAW_HTML_DIR, RAW_PDF_DIR, ensure_data_dirs

USER_AGENT = (
    "Mozilla/5.0 (compatible; BuildHours-RAG-Prototype/1.0; "
    "+https://groww.in/mutual-funds)"
)
FETCH_TIMEOUT_SEC = 45

# Curated fields from Groww __NEXT_DATA__ (same page only; no peer funds).
FACT_FIELDS = (
    "scheme_name",
    "fund_name",
    "amc",
    "fund_house",
    "category",
    "sub_category",
    "super_category",
    "scheme_type",
    "plan_type",
    "expense_ratio",
    "exit_load",
    "stamp_duty",
    "min_sip_investment",
    "min_investment_amount",
    "mini_additional_investment",
    "sip_allowed",
    "lumpsum_allowed",
    "benchmark",
    "benchmark_name",
    "nfo_risk",
    "lock_in",
    "description",
    "launch_date",
    "nav",
    "nav_date",
    "aum",
    "isin",
    "scheme_code",
    "sid_url",
    "brochure_link",
    "scheme_info_link",
)

PDF_URL_RE = re.compile(
    r"https?://[^\s\"'<>\\]+\.pdf(?:\?[^\s\"'<>\\]*)?",
    re.IGNORECASE,
)

CHROME_TAGS = frozenset(
    {
        "script",
        "style",
        "noscript",
        "svg",
        "iframe",
        "header",
        "footer",
        "nav",
        "aside",
    }
)

SKIP_HTML_SECTIONS = (
    "compare similar funds",
    "also manages these schemes",
    "products",
    "download the app",
)


class _ChromeStripper(HTMLParser):
    """Drop nav/header/footer/scripts; keep remaining text nodes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in CHROME_TAGS:
            self._skip_depth += 1
            return
        role = dict(attrs).get("role")
        if role == "navigation":
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in CHROME_TAGS or tag in {"header", "footer", "nav", "aside"}:
            if self._skip_depth:
                self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        text = data.strip()
        if text:
            self._parts.append(text)

    def text(self) -> str:
        return "\n".join(self._parts)


def _http_get(url: str) -> tuple[int, bytes]:
    req = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
        },
        method="GET",
    )
    try:
        with urlopen(req, timeout=FETCH_TIMEOUT_SEC) as resp:
            status = getattr(resp, "status", 200)
            body = resp.read()
            return int(status), body
    except HTTPError as exc:
        return int(exc.code), b""
    except (URLError, TimeoutError, OSError):
        return 0, b""


def _parse_next_data(html: str) -> dict[str, Any] | None:
    match = re.search(
        r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>',
        html,
        flags=re.DOTALL,
    )
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None


def _mf_payload(next_data: dict[str, Any] | None) -> dict[str, Any] | None:
    if not next_data:
        return None
    mf = (
        next_data.get("props", {})
        .get("pageProps", {})
        .get("mfServerSideData")
    )
    return mf if isinstance(mf, dict) else None


def _fmt_value(value: Any) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, dict):
        bits = []
        for key, val in value.items():
            formatted = _fmt_value(val)
            if formatted:
                bits.append(f"{key}: {formatted}")
        return "; ".join(bits)
    if isinstance(value, list):
        bits = [_fmt_value(item) for item in value]
        return " | ".join(b for b in bits if b)
    return str(value)


def structured_facts_text(mf: dict[str, Any] | None, page_url: str) -> str:
    if not mf:
        return ""
    lines = [f"Source URL: {page_url}", "Fund facts (from page data):"]
    for field in FACT_FIELDS:
        formatted = _fmt_value(mf.get(field))
        if formatted:
            lines.append(f"{field}: {formatted}")
    historic = mf.get("historic_exit_loads")
    if isinstance(historic, list) and historic:
        lines.append("historic_exit_loads: " + _fmt_value(historic))
    return "\n".join(lines)


def strip_html_chrome(html: str) -> str:
    parser = _ChromeStripper()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        return ""
    lines: list[str] = []
    skip = False
    for line in parser.text().splitlines():
        lowered = line.strip().lower()
        if any(lowered.startswith(marker) for marker in SKIP_HTML_SECTIONS):
            skip = True
            continue
        if skip and lowered.startswith(("##", "holdings", "minimum", "about ", "exit")):
            skip = False
        if skip:
            continue
        lines.append(line.strip())
    collapsed: list[str] = []
    prev_empty = False
    for line in lines:
        empty = not line
        if empty and prev_empty:
            continue
        collapsed.append(line)
        prev_empty = empty
    return "\n".join(collapsed).strip()


def _walk_strings(obj: Any) -> list[str]:
    found: list[str] = []
    if isinstance(obj, str):
        found.append(obj)
    elif isinstance(obj, dict):
        for val in obj.values():
            found.extend(_walk_strings(val))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_walk_strings(item))
    return found


def factsheet_pdf_urls(html: str, next_data: dict[str, Any] | None, page_url: str) -> list[str]:
    """PDFs linked on this page only (architecture: skip unlisted URLs)."""
    discovered: list[str] = []
    seen: set[str] = set()

    def add(candidate: str) -> None:
        absolute = urljoin(page_url, candidate.strip())
        parsed = urlparse(absolute)
        if parsed.scheme not in {"http", "https"}:
            return
        if not parsed.path.lower().endswith(".pdf"):
            return
        if absolute in seen:
            return
        seen.add(absolute)
        discovered.append(absolute)

    for match in PDF_URL_RE.findall(html):
        add(match)

    for href in re.findall(r'href=["\']([^"\']+)["\']', html, flags=re.IGNORECASE):
        if ".pdf" in href.lower():
            add(href)

    for value in _walk_strings(next_data or {}):
        if ".pdf" in value.lower():
            if value.lower().startswith("http") or value.startswith("/"):
                add(value)
            for match in PDF_URL_RE.findall(value):
                add(match)

    return discovered


def extract_pdf_text(pdf_bytes: bytes) -> str:
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError:
        return ""
    import io

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages = []
        for page in reader.pages:
            pages.append(page.extract_text() or "")
        return "\n".join(pages).strip()
    except Exception:
        return ""


def load_fund(fund: FundSpec) -> dict[str, Any]:
    url = fund["url"]
    fund_id = fund["fund_id"]
    ingest_date = datetime.now(timezone.utc).date().isoformat()
    result: dict[str, Any] = {
        "fund_id": fund_id,
        "category": fund["category"],
        "name": fund["name"],
        "url": url,
        "ingest_date": ingest_date,
        "factsheet_url": None,
        "status": "failed",
        "error": None,
    }

    if url not in ALLOWED_PAGE_URLS:
        result["error"] = "url_not_on_allowlist"
        return result

    if urlparse(url).netloc.replace("www.", "") != GROWW_PAGE_NETLOC:
        result["error"] = "host_not_groww"
        return result

    status, html_bytes = _http_get(url)
    if status != 200 or not html_bytes.strip():
        result["error"] = f"fetch_failed status={status} empty={not bool(html_bytes.strip())}"
        return result

    html = html_bytes.decode("utf-8", errors="replace")
    RAW_HTML_DIR.joinpath(f"{fund_id}.html").write_bytes(html_bytes)

    next_data = _parse_next_data(html)
    mf = _mf_payload(next_data)
    facts = structured_facts_text(mf, url)
    page_text = strip_html_chrome(html)

    pdf_urls = factsheet_pdf_urls(html, next_data, url)
    pdf_text = ""
    if pdf_urls:
        factsheet_url = pdf_urls[0]
        result["factsheet_url"] = factsheet_url
        pdf_status, pdf_bytes = _http_get(factsheet_url)
        if pdf_status == 200 and pdf_bytes.strip():
            RAW_PDF_DIR.joinpath(f"{fund_id}.pdf").write_bytes(pdf_bytes)
            pdf_text = extract_pdf_text(pdf_bytes)
        else:
            result["pdf_error"] = f"pdf_fetch_failed status={pdf_status}"

    clean_parts = [p for p in (facts, page_text) if p]
    if pdf_text:
        clean_parts.append("Factsheet PDF text:\n" + pdf_text)
    clean_text = "\n\n".join(clean_parts).strip()

    if not clean_text:
        result["error"] = "empty_clean_text"
        return result

    meta = {
        "fund_id": fund_id,
        "url": url,
        "ingest_date": ingest_date,
        "factsheet_url": result["factsheet_url"],
        "category": fund["category"],
        "name": fund["name"],
        "status": "ok",
    }
    CLEAN_DIR.joinpath(f"{fund_id}.txt").write_text(clean_text, encoding="utf-8")
    CLEAN_DIR.joinpath(f"{fund_id}.json").write_text(
        json.dumps({**meta, "text": clean_text}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    result["status"] = "ok"
    result["error"] = None
    return result


def load_corpus() -> list[dict[str, Any]]:
    ensure_data_dirs()
    results = [load_fund(fund) for fund in FUNDS]
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ingest_date": date.today().isoformat(),
        "funds": results,
    }
    CLEAN_DIR.joinpath("manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return results


def main() -> int:
    results = load_corpus()
    ok = 0
    for row in results:
        flag = "OK" if row["status"] == "ok" else "FAIL"
        extra = ""
        if row.get("factsheet_url"):
            extra = f" factsheet={row['factsheet_url']}"
        err = f" {row['error']}" if row.get("error") else ""
        print(f"[{flag}] {row['fund_id']}{extra}{err}")
        if row["status"] == "ok":
            ok += 1
    print(f"Loaded {ok}/{len(results)} funds -> {CLEAN_DIR}")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
