"""
Free RSS Fact-Check Scanner — replaces Google Fact Check API
=============================================================
Scans 10 major fact-check organizations' RSS feeds.
No API key. No cost. Uses feedparser + requests.
"""

import feedparser
import requests
import re
import logging
from dataclasses import dataclass, field
from typing import List
from concurrent.futures import ThreadPoolExecutor, as_completed
import time

logger = logging.getLogger("TruthLensAI")

# ── 10 Free Fact-Check RSS Feeds ─────────────────────────────────────
FACTCHECK_FEEDS = [
    {"org": "Snopes",           "url": "https://www.snopes.com/feed/",                              "region": "US"},
    {"org": "PolitiFact",       "url": "https://www.politifact.com/rss/statements/",                "region": "US"},
    {"org": "FactCheck.org",    "url": "https://www.factcheck.org/feed/",                           "region": "US"},
    {"org": "Reuters FactCheck","url": "https://www.reuters.com/fact-check/rss.xml",                "region": "Global"},
    {"org": "AP Fact Check",    "url": "https://apnews.com/hub/ap-fact-check/rss",                  "region": "Global"},
    {"org": "Full Fact (UK)",   "url": "https://fullfact.org/feed/",                                "region": "UK"},
    {"org": "Africa Check",     "url": "https://africacheck.org/feed/",                             "region": "Africa"},
    {"org": "Lead Stories",     "url": "https://leadstories.com/rss/",                              "region": "US"},
    {"org": "Logically Facts",  "url": "https://www.logically.ai/factchecks/rss.xml",               "region": "Global"},
    {"org": "Check Your Fact",  "url": "https://checkyourfact.com/feed/",                           "region": "US"},
]

VERDICT_KEYWORDS = {
    "true":          ["true", "accurate", "correct", "confirmed", "verified", "real", "fact"],
    "false":         ["false", "fake", "wrong", "incorrect", "misinformation", "fabricated",
                      "hoax", "debunked", "baseless", "lie", "untrue", "no evidence"],
    "misleading":    ["misleading", "missing context", "out of context", "partly", "distorted",
                      "exaggerated", "manipulated", "spun", "half"],
    "unverified":    ["unverified", "unsubstantiated", "unclear", "unknown", "unproven"],
    "satire":        ["satire", "parody", "joke", "humor", "fictional"],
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
            "query":             self.claim_query,
            "has_existing_factcheck": self.has_match,
            "dominant_verdict":  self.dominant_verdict,
            "confidence":        self.confidence,
            "reviews":           [
                {
                    "publisher_name": m.get("org"),
                    "rating_text":    m.get("verdict"),
                    "review_url":     m.get("url"),
                    "title":          m.get("title"),
                    "region":         m.get("region"),
                }
                for m in self.matches[:5]
            ],
        }


# ── Feed Cache to avoid re-fetching on every request ─────────────────
_feed_cache: dict = {}
_cache_time: dict = {}
CACHE_TTL = 1800  # 30 minutes


def _fetch_feed(feed_info: dict) -> List[dict]:
    """Fetch and parse a single RSS feed with caching."""
    url = feed_info["url"]
    org = feed_info["org"]
    region = feed_info["region"]
    now = time.time()

    if url in _feed_cache and (now - _cache_time.get(url, 0)) < CACHE_TTL:
        return _feed_cache[url]

    try:
        # feedparser handles most RSS/Atom formats
        feed = feedparser.parse(url)
        items = []
        for entry in feed.entries[:50]:  # last 50 articles
            title   = getattr(entry, "title", "") or ""
            summary = getattr(entry, "summary", "") or ""
            link    = getattr(entry, "link", "") or ""
            items.append({
                "org":     org,
                "region":  region,
                "title":   title,
                "summary": summary,
                "url":     link,
                "text":    (title + " " + summary).lower(),
            })
        _feed_cache[url] = items
        _cache_time[url] = now
        logger.debug("  ✓ Fetched %d articles from %s", len(items), org)
        return items
    except Exception as e:
        logger.debug("  ✗ Feed error %s: %s", org, e)
        return []


def _keyword_match_score(claim_words: List[str], article_text: str) -> float:
    """
    How many claim keywords appear in the article text?
    Returns 0.0 – 1.0.
    """
    if not claim_words:
        return 0.0
    hits = sum(1 for w in claim_words if w.lower() in article_text)
    return hits / len(claim_words)


def _detect_verdict(article_text: str, article_title: str) -> str:
    """Infer verdict from title/summary keywords."""
    combined = (article_title + " " + article_text).lower()
    for verdict, keywords in VERDICT_KEYWORDS.items():
        if any(kw in combined for kw in keywords):
            return verdict
    return "unverified"


def _extract_claim_words(claim: str) -> List[str]:
    """Extract meaningful words (remove stopwords manually)."""
    STOPWORDS = {
        "a","an","the","is","are","was","were","be","been","being","have","has","had",
        "do","does","did","will","would","could","should","may","might","shall",
        "to","of","in","for","on","with","at","by","from","as","into","that","this",
        "it","its","and","or","not","no","but","so","yet","both","either","whether",
        "there","their","they","he","she","we","i","you","what","who","how","when","where",
    }
    words = re.findall(r"\b[a-zA-Z]{3,}\b", claim.lower())
    return [w for w in words if w not in STOPWORDS]


def scan_factcheck_feeds(claims: List[str], min_score: float = 0.3) -> List[FreeFactCheckResult]:
    """
    Main entry point.
    Scans all 10 RSS feeds for each claim in parallel.
    Returns a FreeFactCheckResult per claim.
    """
    # 1) Fetch all feeds in parallel
    all_articles: List[dict] = []
    with ThreadPoolExecutor(max_workers=10) as ex:
        futures = {ex.submit(_fetch_feed, f): f for f in FACTCHECK_FEEDS}
        for future in as_completed(futures):
            all_articles.extend(future.result())

    logger.info("  📰 Loaded %d total articles from %d fact-check RSS feeds",
                len(all_articles), len(FACTCHECK_FEEDS))

    results = []
    for claim in claims:
        claim_words = _extract_claim_words(claim)
        if not claim_words:
            results.append(FreeFactCheckResult(claim_query=claim))
            continue

        scored: List[dict] = []
        for article in all_articles:
            score = _keyword_match_score(claim_words, article["text"])
            if score >= min_score:
                verdict = _detect_verdict(article["text"], article["title"])
                scored.append({**article, "match_score": score, "verdict": verdict})

        # Sort by match score desc
        scored.sort(key=lambda x: x["match_score"], reverse=True)
        top = scored[:10]

        # Determine dominant verdict
        if top:
            verdict_counts: dict = {}
            for m in top:
                v = m["verdict"]
                verdict_counts[v] = verdict_counts.get(v, 0) + m["match_score"]
            dominant = max(verdict_counts, key=verdict_counts.get)
            best_score = scored[0]["match_score"] if scored else 0.0
            confidence = min(1.0, best_score * 1.2)
        else:
            dominant, confidence = "unverified", 0.0

        results.append(FreeFactCheckResult(
            claim_query=claim,
            matches=top,
            dominant_verdict=dominant,
            confidence=round(confidence, 3),
            has_match=len(top) > 0,
        ))
        logger.info("  ✓ Claim '%s...' → %d matches, verdict: %s (conf: %.0f%%)",
                    claim[:50], len(top), dominant, confidence * 100)

    return results
