"""Fact-check discovery through TruthLens SearchGrid (SearXNG).

This module intentionally uses the same search boundary as the rest of the
platform. It restricts queries to known fact-check publishers and records the
SearchGrid engines that surfaced a review, rather than maintaining separate
RSS-search infrastructure.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from typing import List

from utils.searchgrid import discover

logger = logging.getLogger("TruthLensAI")


def _bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        return max(minimum, min(int(os.getenv(name, str(default))), maximum))
    except ValueError:
        return default

# Trusted destinations, not alternate search providers. Queries are limited
# to these domains and every returned URL is validated against this registry.
FACTCHECK_SOURCES = {
    "snopes.com": {"org": "Snopes", "region": "US"},
    "politifact.com": {"org": "PolitiFact", "region": "US"},
    "factcheck.org": {"org": "FactCheck.org", "region": "US"},
    "reuters.com": {"org": "Reuters Fact Check", "region": "Global"},
    "apnews.com": {"org": "AP Fact Check", "region": "Global"},
    "fullfact.org": {"org": "Full Fact (UK)", "region": "UK"},
    "africacheck.org": {"org": "Africa Check", "region": "Africa"},
    "leadstories.com": {"org": "Lead Stories", "region": "US"},
    "logicallyfacts.com": {"org": "Logically Facts", "region": "Global"},
    "checkyourfact.com": {"org": "Check Your Fact", "region": "US"},
}

VERDICT_KEYWORDS = {
    "true": ["true", "accurate", "correct", "confirmed", "verified", "real", "fact"],
    "false": ["false", "fake", "wrong", "incorrect", "misinformation", "fabricated",
              "hoax", "debunked", "baseless", "lie", "untrue", "no evidence"],
    "misleading": ["misleading", "missing context", "out of context", "partly", "distorted",
                    "exaggerated", "manipulated", "spun", "half"],
    "unverified": ["unverified", "unsubstantiated", "unclear", "unknown", "unproven"],
    "satire": ["satire", "parody", "joke", "humor", "fictional"],
}


@dataclass
class FreeFactCheckResult:
    claim_query: str
    matches: List[dict] = field(default_factory=list)
    dominant_verdict: str = "unverified"
    confidence: float = 0.0
    has_match: bool = False

    def to_dict(self) -> dict:
        return {
            "query": self.claim_query,
            "has_existing_factcheck": self.has_match,
            "dominant_verdict": self.dominant_verdict,
            "confidence": self.confidence,
            "reviews": [
                {
                    "publisher_name": match.get("org"),
                    "rating_text": match.get("verdict"),
                    "review_url": match.get("url"),
                    "title": match.get("title"),
                    "region": match.get("region"),
                    "discovery_source": "SearchGrid (SearXNG)",
                    "engines": match.get("engines", []),
                }
                for match in self.matches[:5]
            ],
        }


def _source_for_domain(domain: str) -> dict | None:
    for allowed_domain, source in FACTCHECK_SOURCES.items():
        if domain == allowed_domain or domain.endswith(f".{allowed_domain}"):
            return source
    return None


def _keyword_match_score(claim_words: List[str], article_text: str) -> float:
    if not claim_words:
        return 0.0
    return sum(word in article_text for word in claim_words) / len(claim_words)


def _detect_verdict(article_text: str, article_title: str) -> str:
    combined = f"{article_title} {article_text}".lower()
    for verdict, keywords in VERDICT_KEYWORDS.items():
        if any(keyword in combined for keyword in keywords):
            return verdict
    return "unverified"


def _extract_claim_words(claim: str) -> List[str]:
    stopwords = {
        "a", "an", "the", "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
        "do", "does", "did", "will", "would", "could", "should", "may", "might", "shall",
        "to", "of", "in", "for", "on", "with", "at", "by", "from", "as", "into", "that", "this",
        "it", "its", "and", "or", "not", "no", "but", "so", "yet", "both", "either", "whether",
        "there", "their", "they", "he", "she", "we", "i", "you", "what", "who", "how", "when", "where",
    }
    return [word for word in re.findall(r"\b[a-zA-Z]{3,}\b", claim.lower()) if word not in stopwords]


def _discover_reviews(claim: str, claim_words: List[str], min_score: float) -> List[dict]:
    domain_clause = " OR ".join(f"site:{domain}" for domain in FACTCHECK_SOURCES)
    query = f"({claim}) ({domain_clause})"
    try:
        results = discover(
            query,
            categories=("general", "news"),
            limit=_bounded_int("TL_FACTCHECK_DISCOVERY_RESULTS", 60, 10, 120),
        )
    except Exception as exc:
        logger.warning("Fact-check discovery through SearchGrid failed: %s", exc)
        return []

    matches: List[dict] = []
    for result in results:
        domain = result.get("domain", "")
        publisher = _source_for_domain(domain)
        if not publisher:
            continue
        title = result.get("title", "")
        snippet = result.get("snippet", "")
        score = _keyword_match_score(claim_words, f"{title} {snippet}".lower())
        if score < min_score:
            continue
        matches.append({
            **publisher,
            "title": title,
            "summary": snippet,
            "url": result.get("url", ""),
            "engines": result.get("engines", []),
            "match_score": score,
            "verdict": _detect_verdict(snippet, title),
        })
    return matches


def scan_factcheck_feeds(claims: List[str], min_score: float = 0.3) -> List[FreeFactCheckResult]:
    """Discover prior fact-checks through SearchGrid and score their evidence."""
    results: List[FreeFactCheckResult] = []
    for claim in claims:
        claim_words = _extract_claim_words(claim)
        if not claim_words:
            results.append(FreeFactCheckResult(claim_query=claim))
            continue

        matches = _discover_reviews(claim, claim_words, min_score)
        matches.sort(key=lambda item: item["match_score"], reverse=True)
        top_matches = matches[:10]

        if top_matches:
            weighted_verdicts: dict[str, float] = {}
            for match in top_matches:
                verdict = match["verdict"]
                weighted_verdicts[verdict] = weighted_verdicts.get(verdict, 0.0) + match["match_score"]
            dominant = max(weighted_verdicts, key=weighted_verdicts.get)
            confidence = min(1.0, top_matches[0]["match_score"] * 1.2)
        else:
            dominant, confidence = "unverified", 0.0

        results.append(FreeFactCheckResult(
            claim_query=claim,
            matches=top_matches,
            dominant_verdict=dominant,
            confidence=round(confidence, 3),
            has_match=bool(top_matches),
        ))
        logger.info(
            "  ✓ SearchGrid fact-check lookup for %r → %d matches, verdict: %s",
            claim[:50], len(top_matches), dominant,
        )
    return results
