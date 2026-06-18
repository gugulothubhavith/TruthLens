"""
ScraperAgent — Agent 2 of Multi-Agent Deep Research
=====================================================
Aggressively fetches web content using DuckDuckGo + Bing News RSS.
No hardcoded fact-check site lists. Dynamic quality scoring.
Streams real-time URL visit events to frontend.
"""

import re
import asyncio
import logging
from urllib.parse import urlparse, quote_plus
from typing import List, Dict, AsyncGenerator

import httpx
import feedparser

logger = logging.getLogger("TruthLensAI.ScraperAgent")

HEADERS = {"User-Agent": "TruthLensAI-DeepResearch/3.0 (educational fact-checking)"}
TIMEOUT = 12.0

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

async def _ddg_search(query: str, max_results: int = 10) -> List[Dict]:
    """DuckDuckGo search (works without API key)."""
    try:
        def fetch_ddg():
            from ddgs import DDGS
            results = []
            with DDGS() as ddgs:
                for r in ddgs.text(query, max_results=max_results, safesearch="off"):
                    results.append({
                        "title": r.get("title", ""),
                        "url": r.get("href", ""),
                        "snippet": r.get("body", ""),
                        "source": "DuckDuckGo",
                    })
            return results
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, fetch_ddg)
    except Exception as e:
        logger.debug("DDG error: %s", e)
        return []


async def _bing_news_rss(client: httpx.AsyncClient, query: str, max_results: int = 8) -> List[Dict]:
    """Bing News RSS search (works without API key)."""
    try:
        encoded = quote_plus(query)
        url = f"https://www.bing.com/news/search?q={encoded}&format=rss"
        resp = await client.get(url)
        if resp.status_code != 200:
            return []
        feed = feedparser.parse(resp.text)
        results = []
        for entry in feed.entries[:max_results]:
            raw_url = getattr(entry, "link", "")
            try:
                from urllib.parse import parse_qs
                qs = parse_qs(urlparse(raw_url).query)
                if "url" in qs:
                    raw_url = qs["url"][0]
            except Exception:
                pass
            results.append({
                "title": getattr(entry, "title", ""),
                "url": raw_url,
                "snippet": re.sub(r"<[^>]+>", "", getattr(entry, "summary", "")),
                "source": "Bing News",
            })
        return results
    except Exception as e:
        logger.debug("Bing News error: %s", e)
        return []


# ── Content Extraction ────────────────────────────────────────

JINA_READER_URL = "https://r.jina.ai/"
MAX_CHARS = 12000

async def _extract_content(client: httpx.AsyncClient, url: str) -> str:
    """Extract content using Jina Reader (primary) + trafilatura (fallback) + Playwright (last resort)."""
    content = ""
    
    # Tier 1: Try Jina Reader first
    try:
        resp = await client.get(f"{JINA_READER_URL}{url}", timeout=15.0)
        if resp.status_code == 200 and len(resp.text.strip()) > 100:
            content = resp.text.strip()
    except Exception:
        pass
    
    # Tier 2: Fallback to trafilatura
    if not content:
        try:
            import trafilatura
            loop = asyncio.get_event_loop()
            downloaded = await loop.run_in_executor(None, trafilatura.fetch_url, url)
            if downloaded:
                text = trafilatura.extract(downloaded)
                if text:
                    content = text
        except Exception:
            pass
    
    # Tier 3: Fallback to Playwright headless browser (for JS-heavy sites)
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
        "message": f"Searching {len(queries)} queries across DuckDuckGo and Bing News..."
    }
    
    # Step 1: Run all searches in parallel
    all_results: List[Dict] = []
    
    async with httpx.AsyncClient(headers=HEADERS, timeout=TIMEOUT, follow_redirects=True) as client:
        tasks = []
        for qobj in queries:
            q = qobj["query"]
            tasks.append(_ddg_search(q, 8))
            tasks.append(_bing_news_rss(client, q, 6))
        
        results_lists = await asyncio.gather(*tasks)
        for r_list in results_lists:
            all_results.extend(r_list)
    
    # Deduplicate by normalized URL
    seen = set()
    unique = []
    for r in all_results:
        url = r.get("url", "")
        if not url:
            continue
        norm = _normalize_url(url)
        domain = _get_domain(url)
        if norm in seen or domain in EXCLUDE_DOMAINS:
            continue
        seen.add(norm)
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
    
    # Step 2: Rank by authority + keyword overlap, take top 20
    for item in unique:
        text = (item.get("title", "") + " " + item.get("snippet", "")).lower()
        kw_hits = sum(1 for kw in keywords if kw.lower() in text)
        item["_relevance"] = kw_hits / max(len(keywords), 1)
        item["_rank_score"] = 0.5 * item["authority"] + 0.5 * item["_relevance"]
    
    unique.sort(key=lambda x: x["_rank_score"], reverse=True)
    top_urls = unique[:20]
    
    # Step 3: Download content for each URL (parallel), streaming events
    documents = []
    
    async with httpx.AsyncClient(headers=HEADERS, timeout=15.0, follow_redirects=True) as client:
        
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
        
        # Process URLs concurrently but stream events
        semaphore = asyncio.Semaphore(14)  # Max 14 concurrent downloads
        
        async def bounded_fetch(item):
            async with semaphore:
                events = []
                async for event in fetch_one(item):
                    events.append(event)
                # We can't yield from inside gather, so collect
                return events, item if item.get("content") else None
        
        # Use gather for parallelism
        fetch_tasks = [bounded_fetch(item) for item in top_urls]
        results = await asyncio.gather(*fetch_tasks)
        
        for events_list, doc in results:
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
