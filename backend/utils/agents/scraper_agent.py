"""
ScraperAgent — Agent 2 of Multi-Agent Deep Research
=====================================================
Discovers evidence through the private SearchGrid (SearXNG) service, then
fetches the resulting public sources for analysis.
No hardcoded fact-check site lists. Dynamic quality scoring.
Streams real-time URL visit events to frontend.
"""

import re
import asyncio
import logging
import os
from urllib.parse import urlparse
from typing import List, Dict, AsyncGenerator

import httpx

logger = logging.getLogger("TruthLensAI.ScraperAgent")

HEADERS = {"User-Agent": "TruthLensAI-DeepResearch/3.0 (educational fact-checking)"}
TIMEOUT = 12.0


def _bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    """Read a safe runtime limit without letting a bad environment break research."""
    try:
        return max(minimum, min(int(os.getenv(name, str(default))), maximum))
    except ValueError:
        return default

# Domains to exclude (social media, ecommerce — not news)
EXCLUDE_DOMAINS = {
    "youtube.com", "twitter.com", "x.com", "facebook.com",
    "instagram.com", "tiktok.com", "pinterest.com", "reddit.com",
    "amazon.com", "ebay.com", "linkedin.com",
}

# Domain authority tiers
DOMAIN_AUTHORITY: Dict[str, float] = {
    # Government
    ".gov": 1.00, ".mil": 0.98,
    # Academic
    ".edu": 0.95, "arxiv.org": 0.93, "pubmed.ncbi.nlm.nih.gov": 0.95,
    # Tier-1 News
    "reuters.com": 0.93, "apnews.com": 0.92, "bbc.com": 0.91, "bbc.co.uk": 0.91,
    "nytimes.com": 0.89, "theguardian.com": 0.88, "washingtonpost.com": 0.87,
    "npr.org": 0.87, "aljazeera.com": 0.84,
    # Fact-Check Orgs
    "snopes.com": 0.90, "politifact.com": 0.89, "factcheck.org": 0.88,
    "fullfact.org": 0.87,
    # Science / Medical
    "who.int": 0.95, "cdc.gov": 0.95, "nih.gov": 0.94,
    "nature.com": 0.92, "science.org": 0.91,
    "nasa.gov": 0.96,
    # Knowledge
    "en.wikipedia.org": 0.82, "britannica.com": 0.80,
    # TLD fallbacks
    ".org": 0.62, ".net": 0.50, ".com": 0.45, ".io": 0.40,
}


def _get_authority(domain: str) -> float:
    """Look up domain authority score."""
    if not domain:
        return 0.3
    for key, score in DOMAIN_AUTHORITY.items():
        if key.startswith("."):
            if domain.endswith(key):
                return score
        else:
            if key in domain:
                return score
    return 0.40


def _get_domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().lstrip("www.")
    except Exception:
        return ""


def _normalize_url(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}{p.path}".rstrip("/").lower()


def _compute_content_quality(content: str) -> float:
    """Dynamic content quality scoring (replaces static domain lists)."""
    if not content or len(content) < 100:
        return 0.0
    
    score = 0.0
    word_count = len(content.split())
    
    # Length bonus (more content = more informative)
    if word_count >= 500:
        score += 0.3
    elif word_count >= 200:
        score += 0.2
    elif word_count >= 50:
        score += 0.1
    
    # Sentence structure (well-written content has proper sentences)
    sentences = re.split(r'[.!?]+', content)
    avg_sentence_len = sum(len(s.split()) for s in sentences if s.strip()) / max(len(sentences), 1)
    if 10 <= avg_sentence_len <= 30:
        score += 0.2  # Good sentence length
    
    # Low link density (high link density = spam/navigation page)
    link_count = len(re.findall(r'https?://', content))
    link_density = link_count / max(word_count, 1)
    if link_density < 0.02:
        score += 0.2
    
    # Has paragraphs (structured content)
    paragraphs = [p for p in content.split('\n\n') if len(p.strip()) > 50]
    if len(paragraphs) >= 3:
        score += 0.15
    
    # Low repetition (not bot-generated)
    words = content.lower().split()
    unique_ratio = len(set(words)) / max(len(words), 1)
    if unique_ratio > 0.4:
        score += 0.15
    
    return min(score, 1.0)


# ── Search Functions ──────────────────────────────────────────

async def _searchgrid_search(query: str, max_results: int = 10) -> List[Dict]:
    """Discover sources exclusively through the shared SearXNG adapter."""
    try:
        from utils.searchgrid import discover

        raw_results = await asyncio.to_thread(
            discover,
            query,
            categories=("general", "news", "science"),
            limit=max_results,
        )
        return [
            {
                "title": result.get("title", ""),
                "url": result.get("url", ""),
                "snippet": result.get("snippet", ""),
                "source": "SearchGrid (SearXNG)",
                "engines": result.get("engines", []),
                "published_date": result.get("published_date", ""),
            }
            for result in raw_results
        ]
    except Exception as e:
        logger.warning("SearchGrid discovery error: %s", e)
        return []


# ── Content Extraction ────────────────────────────────────────

MAX_CHARS = 12000

async def _extract_content(client: httpx.AsyncClient, url: str) -> str:
    """Extract a SearchGrid-discovered page using trafilatura, then Playwright."""
    content = ""

    # Tier 1: Fetch and extract directly from the discovered evidence URL.
    try:
        response = await client.get(url, timeout=15.0)
        content_type = response.headers.get("content-type", "").lower()
        if response.status_code == 200 and "html" in content_type:
            import trafilatura
            content = await asyncio.to_thread(
                trafilatura.extract,
                response.text,
                include_comments=False,
                include_tables=True,
            ) or ""
    except Exception:
        pass

    # Tier 2: Use a local browser only for JS-heavy evidence pages.
    if not content:
        try:
            from utils.agents.browser_agent import extract_with_playwright
            playwright_content = await extract_with_playwright(url)
            if playwright_content and len(playwright_content) > 100:
                content = playwright_content
                logger.debug("Playwright extracted %d chars from %s", len(content), url)
        except Exception as e:
            logger.debug("Playwright fallback failed for %s: %s", url, e)
    
    if content:
        content = content[:MAX_CHARS]
        content = re.sub(r'\n{3,}', '\n\n', content)
    
    return content


# ── Main Agent ────────────────────────────────────────────────

async def run_scraper_agent(queries: List[Dict], keywords: List[str]) -> AsyncGenerator[Dict, None]:
    """
    Takes queries from QueryAgent, searches the web, downloads content.
    Yields SSE events for each URL visited.
    Returns enriched documents.
    """
    logger.info("🌐 ScraperAgent: Starting with %d queries", len(queries))
    
    yield {
        "type": "agent_status",
        "agent": "ScraperAgent",
        "status": "running",
        "message": f"Searching {len(queries)} evidence queries through SearchGrid/SearXNG..."
    }
    
    # Step 1: Run distinct query vectors through one bounded, parallel SearXNG
    # fan-out. SearXNG then runs the configured engines in parallel itself.
    all_results: List[Dict] = []
    max_results_per_query = _bounded_int("TL_EVIDENCE_RESULTS_PER_QUERY", 48, 5, 120)
    query_texts = [str(qobj.get("query", "")) for qobj in queries if qobj.get("query")]
    try:
        from utils.searchgrid import discover_many
        results_lists = await asyncio.to_thread(
            discover_many,
            query_texts,
            categories=("general", "news"),
            limit=max_results_per_query,
        )
    except Exception as exc:
        logger.warning("SearchGrid parallel discovery error: %s", exc)
        results_lists = []
    for r_list in results_lists:
        all_results.extend({
            "title": result.get("title", ""),
            "url": result.get("url", ""),
            "snippet": result.get("snippet", ""),
            "source": "SearchGrid (SearXNG)",
            "engines": result.get("engines", []),
            "published_date": result.get("published_date", ""),
        } for result in r_list)
    
    # Deduplicate by normalized URL
    seen = set()
    domains_seen: Dict[str, int] = {}
    unique = []
    max_per_domain = _bounded_int("TL_EVIDENCE_MAX_PER_DOMAIN", 3, 1, 8)
    for r in all_results:
        url = r.get("url", "")
        if not url:
            continue
        norm = _normalize_url(url)
        domain = _get_domain(url)
        if norm in seen or domain in EXCLUDE_DOMAINS or domains_seen.get(domain, 0) >= max_per_domain:
            continue
        seen.add(norm)
        domains_seen[domain] = domains_seen.get(domain, 0) + 1
        r["domain"] = domain
        r["authority"] = _get_authority(domain)
        unique.append(r)
    
    logger.info("🌐 ScraperAgent: Found %d unique URLs from %d raw results", len(unique), len(all_results))
    
    yield {
        "type": "agent_status",
        "agent": "ScraperAgent",
        "status": "running",
        "message": f"Found {len(unique)} unique sources. Downloading content..."
    }
    
    # Step 2: Rank by authority + keyword overlap, keeping a broad,
    # domain-diverse evidence set rather than a narrow handful of pages.
    for item in unique:
        text = (item.get("title", "") + " " + item.get("snippet", "")).lower()
        kw_hits = sum(1 for kw in keywords if kw.lower() in text)
        item["_relevance"] = kw_hits / max(len(keywords), 1)
        item["_rank_score"] = 0.5 * item["authority"] + 0.5 * item["_relevance"]
    
    unique.sort(key=lambda x: x["_rank_score"], reverse=True)
    max_sources = _bounded_int("TL_EVIDENCE_MAX_SOURCES", 90, 10, 150)
    top_urls = unique[:max_sources]
    
    # Step 3: Download content for each URL (parallel), streaming events
    documents = []
    
    async with httpx.AsyncClient(headers=HEADERS, timeout=15.0, follow_redirects=False) as client:
        
        async def fetch_one(item):
            url = item["url"]
            domain = item["domain"]
            
            yield {
                "type": "url_visiting",
                "url": url,
                "domain": domain,
                "authority": item["authority"],
                "status": "downloading"
            }
            
            content = await _extract_content(client, url)
            
            if content and len(content) > 100:
                quality = _compute_content_quality(content)
                item["content"] = content
                item["quality_score"] = quality
                
                yield {
                    "type": "url_analyzed",
                    "url": url,
                    "domain": domain,
                    "authority": item["authority"],
                    "status": "complete",
                    "content_length": len(content),
                    "quality_score": round(quality, 2)
                }
                return
            else:
                yield {
                    "type": "url_failed",
                    "url": url,
                    "domain": domain,
                    "status": "failed",
                    "error": "No content extracted"
                }
                return
        
        # Process independent evidence URLs concurrently while retaining bounded
        # pressure on publishers. Per-domain selection above prevents one site
        # from absorbing the entire worker pool.
        fetch_concurrency = _bounded_int("TL_EVIDENCE_FETCH_CONCURRENCY", 24, 2, 48)
        semaphore = asyncio.Semaphore(fetch_concurrency)
        
        async def bounded_fetch(item):
            async with semaphore:
                events = []
                async for event in fetch_one(item):
                    events.append(event)
                # We can't yield from inside gather, so collect
                return events, item if item.get("content") else None
        
        # Use as_completed for real-time streaming
        fetch_tasks = [bounded_fetch(item) for item in top_urls]
        for coro in asyncio.as_completed(fetch_tasks):
            events_list, doc = await coro
            for event in events_list:
                yield event
            if doc and doc.get("content"):
                documents.append(doc)
    
    logger.info("🌐 ScraperAgent: Successfully extracted content from %d/%d URLs", len(documents), len(top_urls))
    
    yield {
        "type": "agent_status",
        "agent": "ScraperAgent",
        "status": "complete",
        "message": f"Downloaded {len(documents)} documents from {len(top_urls)} sources",
        "result": {
            "documents": documents,
            "total_searched": len(unique),
            "total_downloaded": len(documents),
        }
    }
