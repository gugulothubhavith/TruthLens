"""
Free Web Search — replaces Tavily API
======================================
Uses DuckDuckGo (no key) + Jina AI Reader (no key, free tier)
to verify claims via live web search + content extraction.
"""

import requests
import re
import logging
import time
from dataclasses import dataclass, field
from typing import List, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote_plus

logger = logging.getLogger("TruthLensAI")

# ── Config ────────────────────────────────────────────────────────────
JINA_READER_URL  = "https://r.jina.ai/"
JINA_SEARCH_URL  = "https://s.jina.ai/"
MAX_CONTENT_CHARS = 3000  # chars to keep per source
REQUEST_TIMEOUT   = 10    # seconds
HEADERS = {
    "User-Agent": "TruthLensAI-Research/1.0 (educational fact-checking tool)",
    "Accept": "text/plain, text/html, */*",
}


@dataclass
class FreeWebSearchResult:
    query: str
    answer: str = ""
    sources: List[dict] = field(default_factory=list)
    evidence_quotes: List[str] = field(default_factory=list)
    claim_supported: Optional[bool] = None
    search_engine: str = "DuckDuckGo+Jina"

    def to_dict(self) -> dict:
        return {
            "query":          self.query,
            "answer":         self.answer,
            "sources":        self.sources[:5],
            "evidence_quotes": self.evidence_quotes[:3],
            "claim_supported": self.claim_supported,
            "search_engine":  self.search_engine,
        }


# ── DuckDuckGo Search ─────────────────────────────────────────────────
def _ddg_search(query: str, max_results: int = 8) -> List[dict]:
    """Search DuckDuckGo — no API key needed."""
    try:
        from duckduckgo_search import DDGS
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=max_results, safesearch="off"):
                results.append({
                    "title":  r.get("title", ""),
                    "url":    r.get("href", ""),
                    "snippet": r.get("body", ""),
                })
        return results
    except Exception as e:
        logger.debug("  DDG search error: %s", e)
        return []


# ── Jina AI Search (fallback / supplement) ────────────────────────────
def _jina_search(query: str) -> List[dict]:
    """Search via Jina AI — no key, 20 req/min free tier."""
    try:
        encoded = quote_plus(query)
        resp = requests.get(
            f"{JINA_SEARCH_URL}{encoded}",
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )
        if resp.status_code == 200:
            # Jina returns plain text/markdown with source blocks
            text = resp.text
            # Extract URLs from response
            urls = re.findall(r"https?://[^\s\)\"'<>]+", text)
            return [{"url": u, "title": "", "snippet": ""} for u in urls[:5]]
    except Exception as e:
        logger.debug("  Jina search error: %s", e)
    return []


# ── Jina AI Reader ────────────────────────────────────────────────────
def _jina_read_url(url: str) -> str:
    """
    Fetch clean Markdown content from any URL via Jina Reader.
    No API key required. Falls back gracefully.
    """
    try:
        resp = requests.get(
            f"{JINA_READER_URL}{url}",
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )
        if resp.status_code == 200:
            text = resp.text.strip()
            # Trim to max chars
            return text[:MAX_CONTENT_CHARS]
    except Exception as e:
        logger.debug("  Jina reader error for %s: %s", url[:60], e)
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
    Verify a list of claims using free DuckDuckGo + Jina AI.
    No API key needed.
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

        # 1) Run DuckDuckGo search
        ddg_results = _ddg_search(claim, max_results=8)
        time.sleep(0.5)  # be polite

        # 2) Run Jina search as supplement
        jina_links = _jina_search(claim + " fact check")
        time.sleep(0.3)

        # Combine and deduplicate URLs
        seen_urls = set()
        all_sources = []
        for r in ddg_results + jina_links:
            url = r.get("url", "")
            if url and url not in seen_urls:
                seen_urls.add(url)
                all_sources.append(r)

        # Filter out low-value domains
        EXCLUDE = ["youtube.com", "twitter.com", "facebook.com",
                   "instagram.com", "tiktok.com", "reddit.com"]
        all_sources = [s for s in all_sources
                       if not any(ex in s.get("url","") for ex in EXCLUDE)]

        # 3) Extract content from top 5 sources in parallel
        def fetch_source(source: dict) -> dict:
            url = source.get("url", "")
            if not url:
                return source
            content = _jina_read_url(url)
            source["content"] = content
            source["domain"] = re.sub(r"https?://([^/]+).*", r"\1", url)
            return source

        enriched = []
        with ThreadPoolExecutor(max_workers=5) as ex:
            futures = {ex.submit(fetch_source, s): s for s in all_sources[:5]}
            for future in as_completed(futures):
                enriched.append(future.result())

        # 4) Extract relevant quotes from all content
        all_quotes = []
        supports_list = []
        for source in enriched:
            content = source.get("content", source.get("snippet", ""))
            quotes = _extract_relevant_sentences(content, claim_words)
            all_quotes.extend(quotes)
            support = _detect_support(content, claim_words)
            if support is not None:
                supports_list.append(support)

        # 5) Determine overall support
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

        # 6) Build answer summary from top snippet
        answer = ""
        if ddg_results:
            answer = ddg_results[0].get("snippet", "")[:500]

        # 7) Format sources
        formatted_sources = [
            {
                "title":  s.get("title") or s.get("domain", ""),
                "url":    s.get("url", ""),
                "domain": s.get("domain", ""),
            }
            for s in enriched[:5]
        ]

        result = FreeWebSearchResult(
            query=claim,
            answer=answer,
            sources=formatted_sources,
            evidence_quotes=list(dict.fromkeys(all_quotes))[:3],
            claim_supported=claim_supported,
        )
        results.append(result)
        logger.info("  ✓ Found %d sources, %d quotes, supported=%s",
                    len(formatted_sources), len(all_quotes), claim_supported)

    return results
