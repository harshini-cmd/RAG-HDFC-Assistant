"""Allowlist of Groww fund pages (PRD §4 / architecture Phase 1)."""

from __future__ import annotations

from typing import TypedDict


class FundSpec(TypedDict):
    fund_id: str
    category: str
    name: str
    url: str


FUNDS: list[FundSpec] = [
    {
        "fund_id": "hdfc_large_cap_direct_growth",
        "category": "large-cap",
        "name": "HDFC Large Cap Fund Direct Growth",
        "url": "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth",
    },
    {
        "fund_id": "hdfc_flexi_cap_direct_growth",
        "category": "flexi-cap",
        "name": "HDFC Flexi Cap Fund Direct Growth",
        "url": "https://groww.in/mutual-funds/hdfc-equity-fund-direct-growth",
    },
    {
        "fund_id": "hdfc_elss_tax_saver_direct_growth",
        "category": "elss",
        "name": "HDFC ELSS Tax Saver Fund Direct Plan Growth",
        "url": "https://groww.in/mutual-funds/hdfc-elss-tax-saver-fund-direct-plan-growth",
    },
    {
        "fund_id": "hdfc_small_cap_direct_growth",
        "category": "small-cap",
        "name": "HDFC Small Cap Fund Direct Growth",
        "url": "https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth",
    },
    {
        "fund_id": "hdfc_balanced_advantage_direct_growth",
        "category": "hybrid",
        "name": "HDFC Balanced Advantage Fund Direct Growth",
        "url": "https://groww.in/mutual-funds/hdfc-balanced-advantage-fund-direct-growth",
    },
]

ALLOWED_PAGE_URLS: frozenset[str] = frozenset(f["url"] for f in FUNDS)

GROWW_PAGE_NETLOC = "groww.in"
