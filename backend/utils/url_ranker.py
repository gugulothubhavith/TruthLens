"""
URL Ranker — Layer 3 of Deep Research Agent
=============================================
Ranks candidate URLs by domain authority, freshness, keyword overlap.
Selects top 25 most valuable sources for content extraction.
Pure algorithmic, no API.
"""

import re
import logging
from urllib.parse import urlparse
from datetime import datetime, timezone
from typing import List, Dict

logger = logging.getLogger("TruthLensAI.URLRanker")

# Domain authority tiers (0.0 – 1.0)
DOMAIN_AUTHORITY: Dict[str, float] = {
    # Government
    ".gov": 1.00, ".mil": 0.98,
    # Academic
    ".edu": 0.95, "arxiv.org": 0.93, "pubmed.ncbi.nlm.nih.gov": 0.95,
    "scholar.google.com": 0.90,
    # Tier-1 News
    "reuters.com": 0.93, "apnews.com": 0.92, "bbc.com": 0.91, "bbc.co.uk": 0.91,
    "nytimes.com": 0.89, "theguardian.com": 0.88, "washingtonpost.com": 0.87,
    "economist.com": 0.88, "ft.com": 0.87, "bloomberg.com": 0.86,
    "npr.org": 0.87, "pbs.org": 0.85, "aljazeera.com": 0.84,
    "time.com": 0.83, "theatlantic.com": 0.83,
    # Fact-Check Orgs
    "snopes.com": 0.90, "politifact.com": 0.89, "factcheck.org": 0.88,
    "fullfact.org": 0.87, "africacheck.org": 0.85, "leadstories.com": 0.83,
    "checkyourfact.com": 0.82, "logically.ai": 0.82,
    # Science / Medical
    "who.int": 0.95, "cdc.gov": 0.95, "nih.gov": 0.94,
    "nature.com": 0.92, "science.org": 0.91, "cell.com": 0.90,
    "nejm.org": 0.92, "thelancet.com": 0.91, "bmj.com": 0.90,
    # Knowledge
    "en.wikipedia.org": 0.82, "britannica.com": 0.80,
    # Tech
    "wired.com": 0.75, "arstechnica.com": 0.76, "techcrunch.com": 0.70,
    # TLD bonuses (fallback if no exact match)
    ".org": 0.62, ".net": 0.50, ".com": 0.45, ".io": 0.40,
}

# Fact-check source boost
FACTCHECK_SOURCES = {"FactCheck:", "Snopes", "PolitiFact", "Reuters FactCheck",
                     "AP Fact Check", "Full Fact", "Africa Check", "Lead Stories"}


def _get_authority(domain: str) -> float:
    """Look up domain authority score."""
    if not domain:
        return 0.3

    # Exact match first
    for key, score in DOMAIN_AUTHORITY.items():
        if key.startswith("."):
            # TLD match
            if domain.endswith(key):
                return score
        else:
            if key in domain:
                return score

    # Fallback by TLD
    if domain.endswith(".gov"): return 1.0
    if domain.endswith(".edu"): return 0.95
    if domain.endswith(".org"): return 0.62
    return 0.40


def _freshness_score(pub_date_str: str) -> float:
    """Score 0-1 based on how recent the article is."""
    if not pub_date_str:
        return 0.5
    try:
        from email.utils import parsedate_to_datetime
        dt = parsedate_to_datetime(pub_date_str)
        now = datetime.now(timezone.utc)
        days_old = (now - dt).days
        if days_old <= 7:   return 1.0
        if days_old <= 30:  return 0.85
        if days_old <= 90:  return 0.70
        if days_old <= 365: return 0.55
        return 0.35
    except Exception:
        return 0.5


def _keyword_overlap(title: str, snippet: str, keywords: List[str]) -> float:
    """Fraction of keywords present in title+snippet."""
    if not keywords:
        return 0.5
    text = (title + " " + snippet).lower()
    hits = sum(1 for kw in keywords if kw.lower() in text)
    return hits / len(keywords)


def _is_factcheck_source(source: str) -> bool:
    return any(fc in source for fc in FACTCHECK_SOURCES)


def rank_and_select(candidates: List[Dict], keywords: List[str], top_n: int = 25) -> List[Dict]:
    """
    Score each URL and return top_n ranked by composite score.
    Composite = 0.35*authority + 0.25*keyword_overlap + 0.15*freshness + 0.15*factcheck_bonus + 0.10*snippet_length
    """
    scored = []
    for item in candidates:
        domain   = item.get("domain", "")
        title    = item.get("title", "")
        snippet  = item.get("snippet", "")
        source   = item.get("source", "")
        pub_date = item.get("published", "")

        authority      = _get_authority(domain)
        kw_overlap     = _keyword_overlap(title, snippet, keywords)
        freshness      = _freshness_score(pub_date)
        factcheck_bonus= 1.0 if _is_factcheck_source(source) else 0.0
        snippet_score  = min(1.0, len(snippet) / 300)

        composite = (
            0.35 * authority +
            0.25 * kw_overlap +
            0.15 * freshness +
            0.15 * factcheck_bonus +
            0.10 * snippet_score
        )

        item["_authority"]  = round(authority, 3)
        item["_composite"]  = round(composite, 3)
        scored.append(item)

    # Sort by composite score descending
    scored.sort(key=lambda x: x["_composite"], reverse=True)
    selected = scored[:top_n]

    logger.info("  📊 Ranked %d candidates → selected top %d (scores: %.2f–%.2f)",
                len(scored), len(selected),
                selected[-1]["_composite"] if selected else 0,
                selected[0]["_composite"] if selected else 0)
    return selected
