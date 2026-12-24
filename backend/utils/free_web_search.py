"""Evidence discovery through TruthLens SearchGrid (SearXNG).

SearchGrid is the only web-discovery provider in TruthLens.  It keeps search
provider selection, safe-search policy, result provenance, and query logging
inside the private SearXNG deployment rather than scattering them across
third-party search SDKs.
"""

import requests
import re
import logging
import os
from dataclasses import dataclass, field
from typing import List, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlsplit

logger = logging.getLogger("TruthLensAI")

# ── Config ────────────────────────────────────────────────────────────
MAX_CONTENT_CHARS = 3000  # chars to keep per source
REQUEST_TIMEOUT   = 10    # seconds
HEADERS = {
    "User-Agent": "TruthLensAI-Research/1.0 (educational fact-checking tool)",
    "Accept": "text/plain, text/html, */*",
}


def _bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        return max(minimum, min(int(os.getenv(name, str(default))), maximum))
    except ValueError:
        return default


@dataclass
class FreeWebSearchResult:
    query: str
    answer: str = ""
    sources: List[dict] = field(default_factory=list)
    evidence_quotes: List[str] = field(default_factory=list)
    claim_supported: Optional[bool] = None
    search_engine: str = "SearchGrid (SearXNG)"

    def to_dict(self) -> dict:
        return {
            "query":          self.query,
            "answer":         self.answer,
            "sources":        self.sources[:12],
            "evidence_quotes": self.evidence_quotes[:6],
            "claim_supported": self.claim_supported,
            "search_engine":  self.search_engine,
        }


# ── SearchGrid / SearXNG ──────────────────────────────────────────────
def _searchgrid_search(query: str, max_results: int = 8) -> List[dict]:
    """Search the locally hosted SearXNG service through the TruthLens adapter."""
    try:
        from utils.searchgrid import discover
        return discover(query, categories=("general", "news"), limit=max_results)
    except Exception as exc:
        logger.debug("  SearchGrid discovery error: %s", exc)
        return []


# ── Direct evidence retrieval (not discovery) ─────────────────────────
def _read_source_url(url: str) -> str:
    """Extract article text from a SearchGrid-discovered source URL."""
    try:
        resp = requests.get(
            url,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False,
        )
        content_type = resp.headers.get("content-type", "").lower()
        if resp.status_code == 200 and ("html" in content_type or "text/" in content_type):
            import trafilatura
            text = trafilatura.extract(resp.text, include_comments=False, include_tables=True) or ""
            return text.strip()[:MAX_CONTENT_CHARS]
    except Exception as e:
        logger.debug("  Source retrieval error for %s: %s", url[:60], e)
    return ""


# ── Snippet extractor ─────────────────────────────────────────────────
def _extract_relevant_sentences(text: str, claim_words: List[str], max_sents: int = 3) -> List[str]:
    """Extract sentences from text most relevant to the claim."""
    if not text or not claim_words:
        return []

    # Split into sentences
    sentences = re.split(r"(?<=[.!?])\s+", text)
    scored = []
    for sent in sentences:
        if len(sent) < 30:
            continue
        sent_lower = sent.lower()
        hits = sum(1 for w in claim_words if w in sent_lower)
        if hits > 0:
            scored.append((hits, sent.strip()))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [s for _, s in scored[:max_sents]]


def _detect_support(text: str, claim_words: List[str]) -> Optional[bool]:
    """
    Simple heuristic: does the content support or deny the claim?
    Returns True (supports), False (contradicts), None (unclear).
    """
    if not text:
        return None

    text_lower = text.lower()
    claim_hits = sum(1 for w in claim_words if w in text_lower)
    if claim_hits == 0:
        return None

    # Negation signals near claim words
    NEGATORS = ["not", "false", "incorrect", "wrong", "never", "debunked",
                "no evidence", "untrue", "denied", "misleading", "fabricated"]
    deny_hits = sum(1 for n in NEGATORS if n in text_lower)

    CONFIRMERS = ["confirmed", "true", "correct", "verified", "accurate",
                  "indeed", "in fact", "evidence shows", "research shows"]
    confirm_hits = sum(1 for c in CONFIRMERS if c in text_lower)

    if deny_hits > confirm_hits:
        return False
    if confirm_hits > deny_hits:
        return True
    return None


# ── Main Entry Point ──────────────────────────────────────────────────
def free_verify_claims(claims: List[str]) -> List[FreeWebSearchResult]:
    """
    Verify a list of claims using the private SearchGrid (SearXNG) service.

    When SearchGrid is unavailable, the result deliberately contains no
    discovered sources.  Falling back to another search provider would make
    the evidence trail and privacy policy inconsistent.
    """
    results = []

    for claim in claims:
        logger.info("  🔍 Web searching: '%s...'", claim[:60])

        # Extract meaningful keywords
        stopwords = {"a","an","the","is","are","was","were","in","on","at","to",
                     "of","and","or","but","it","its","this","that","with","for"}
        claim_words = [
            w.lower() for w in re.findall(r"\b[a-zA-Z]{3,}\b", claim)
            if w.lower() not in stopwords
        ]

        # SearchGrid/SearXNG is deliberately the sole discovery boundary. Its
        # paginated, domain-diverse response is broader than a single-provider
        # lookup while remaining under one auditable privacy policy.
        searchgrid_results = _searchgrid_search(
            claim,
            max_results=_bounded_int("TL_CLAIM_DISCOVERY_RESULTS", 36, 5, 120),
        )

        # Combine and deduplicate URLs
        seen_urls = set()
        all_sources = []
        for r in searchgrid_results:
            url = r.get("url", "")
            if url and url not in seen_urls:
                seen_urls.add(url)
                all_sources.append(r)

        # Filter out low-value domains
        EXCLUDE = ["youtube.com", "twitter.com", "facebook.com",
                   "instagram.com", "tiktok.com", "reddit.com"]
        all_sources = [s for s in all_sources
                       if not any(ex in s.get("url","") for ex in EXCLUDE)]

        # 4) Extract a bounded, diverse set of SearchGrid-discovered sources
        # in parallel. This is evidence retrieval, not a second search path.
        def fetch_source(source: dict) -> dict:
            url = source.get("url", "")
            if not url:
                return source
            content = _read_source_url(url)
            source["content"] = content
            try:
                source["domain"] = (urlsplit(url).hostname or "").lower().removeprefix("www.")
            except ValueError:
                source["domain"] = ""
            return source

        fetch_limit = _bounded_int("TL_CLAIM_EVIDENCE_FETCH_LIMIT", 12, 1, 32)
        fetch_workers = _bounded_int("TL_CLAIM_EVIDENCE_FETCH_CONCURRENCY", 8, 1, 24)
        enriched_by_rank: dict[int, dict] = {}
        with ThreadPoolExecutor(max_workers=min(fetch_workers, fetch_limit)) as ex:
            futures = {
                ex.submit(fetch_source, source): rank
                for rank, source in enumerate(all_sources[:fetch_limit])
            }
            for future in as_completed(futures):
                enriched_by_rank[futures[future]] = future.result()
        # Fetches complete out of order; retain SearchGrid's relevance order in
        # the final evidence record so citations remain reproducible.
        enriched = [enriched_by_rank[rank] for rank in sorted(enriched_by_rank)]

        # 5) Extract relevant quotes from all content
        all_quotes = []
        supports_list = []
        for source in enriched:
            content = source.get("content", source.get("snippet", ""))
            quotes = _extract_relevant_sentences(content, claim_words)
            all_quotes.extend(quotes)
            support = _detect_support(content, claim_words)
            if support is not None:
                supports_list.append(support)

        # 6) Determine overall support
        if supports_list:
            support_pct = sum(1 for s in supports_list if s) / len(supports_list)
            if support_pct >= 0.6:
                claim_supported = True
            elif support_pct <= 0.35:
                claim_supported = False
            else:
                claim_supported = None
        else:
            claim_supported = None

        # 7) Build answer summary from the strongest SearchGrid result.
        answer = ""
        if searchgrid_results:
            answer = searchgrid_results[0].get("snippet", "")[:500]

        # 7) Format sources
        formatted_sources = [
            {
                "title":  s.get("title") or s.get("domain", ""),
                "url":    s.get("url", ""),
                "domain": s.get("domain", ""),
                "engines": s.get("engines", []),
                "discovery_source": s.get("discovery_source", ""),
                "published_date": s.get("published_date", ""),
            }
            for s in enriched[:fetch_limit]
        ]

        result = FreeWebSearchResult(
            query=claim,
            answer=answer,
            sources=formatted_sources,
            evidence_quotes=list(dict.fromkeys(all_quotes))[:6],
            claim_supported=claim_supported,
            search_engine="SearchGrid (SearXNG)",
        )
        results.append(result)
        logger.info("  ✓ Found %d sources, %d quotes, supported=%s",
                    len(formatted_sources), len(all_quotes), claim_supported)

    return results
