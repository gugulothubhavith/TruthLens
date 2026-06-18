"""
Search Orchestrator — Layer 2 of Deep Research Agent
======================================================
Runs 5 search engines + 10 fact-check RSS feeds in parallel (ASYNC).
Zero API keys. Uses DuckDuckGo, Jina Search, Wikipedia, Google/Bing News RSS.
"""

import re
import asyncio
import logging
import feedparser
from urllib.parse import quote_plus, urlparse
from typing import List, Dict

import httpx

logger = logging.getLogger("TruthLensAI.SearchOrchestrator")

HEADERS = {"User-Agent": "TruthLensAI-DeepResearch/2.0 (educational fact-checking async)"}
TIMEOUT = 10.0

# ── 10 Fact-Check RSS Feeds ───────────────────────────────────────────
FACTCHECK_RSS = [
    ("Snopes",            "https://www.snopes.com/feed/"),
    ("PolitiFact",        "https://www.politifact.com/rss/statements/"),
    ("FactCheck.org",     "https://www.factcheck.org/feed/"),
    ("Reuters FactCheck", "https://www.reuters.com/fact-check/rss.xml"),
    ("AP Fact Check",     "https://apnews.com/hub/ap-fact-check/rss"),
    ("Full Fact",         "https://fullfact.org/feed/"),
    ("Africa Check",      "https://africacheck.org/feed/"),
    ("Lead Stories",      "https://leadstories.com/rss/"),
    ("Check Your Fact",   "https://checkyourfact.com/feed/"),
    ("Logically Facts",   "https://www.logically.ai/factchecks/rss.xml"),
]

# Low-value domains to exclude
EXCLUDE_DOMAINS = {
    "youtube.com", "twitter.com", "x.com", "facebook.com",
    "instagram.com", "tiktok.com", "pinterest.com", "reddit.com",
    "amazon.com", "ebay.com", "linkedin.com",
}


async def _ddg_search(query: str, max_results: int = 10) -> List[Dict]:
    try:
        def fetch_ddg():
            from duckduckgo_search import DDGS
            results = []
            with DDGS() as ddgs:
                for r in ddgs.text(query, max_results=max_results, safesearch="off"):
                    results.append({
                        "title":   r.get("title", ""),
                        "url":     r.get("href", ""),
                        "snippet": r.get("body", ""),
                        "source":  "DuckDuckGo",
                    })
            return results
            
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, fetch_ddg)
    except Exception as e:
        logger.debug("DDG error: %s", e)
        return []


async def _jina_search(client: httpx.AsyncClient, query: str, max_results: int = 5) -> List[Dict]:
    try:
        encoded = quote_plus(query)
        resp = await client.get(f"https://s.jina.ai/{encoded}")
        if resp.status_code == 200:
            urls = re.findall(r"https?://[^\s\)\"'<>\[\]]+", resp.text)
            return [{"url": u, "title": "", "snippet": "", "source": "Jina"} for u in urls[:max_results]]
    except Exception as e:
        logger.debug("Jina search error: %s", e)
    return []


async def _wikipedia_search(client: httpx.AsyncClient, query: str, max_results: int = 5) -> List[Dict]:
    try:
        resp = await client.get(
            "https://en.wikipedia.org/w/api.php",
            params={"action": "query", "list": "search", "srsearch": query,
                    "srlimit": max_results, "format": "json"}
        )
        data = resp.json()
        results = []
        for item in data.get("query", {}).get("search", []):
            title = item.get("title", "")
            url = f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"
            results.append({"title": title, "url": url, "snippet": re.sub(r"<[^>]+>", "", item.get("snippet", "")), "source": "Wikipedia"})
        return results
    except Exception as e:
        logger.debug("Wikipedia search error: %s", e)
    return []


async def _fetch_rss(client: httpx.AsyncClient, url: str) -> str:
    try:
        resp = await client.get(url)
        return resp.text
    except Exception:
        return ""

async def _google_news_rss(client: httpx.AsyncClient, query: str, max_results: int = 10) -> List[Dict]:
    try:
        encoded = quote_plus(query)
        url = f"https://news.google.com/rss/search?q={encoded}&hl=en&gl=US&ceid=US:en"
        xml_data = await _fetch_rss(client, url)
        if not xml_data: return []
        
        feed = feedparser.parse(xml_data)
        results = []
        for entry in feed.entries[:max_results]:
            results.append({
                "title":   getattr(entry, "title", ""),
                "url":     getattr(entry, "link", ""),
                "snippet": re.sub(r"<[^>]+>", "", getattr(entry, "summary", "")),
                "source":  "Google News",
            })
        return results
    except Exception as e:
        logger.debug("Google News RSS error: %s", e)
    return []


async def _bing_news_rss(client: httpx.AsyncClient, query: str, max_results: int = 8) -> List[Dict]:
    try:
        from urllib.parse import urlparse, parse_qs
        encoded = quote_plus(query)
        url = f"https://www.bing.com/news/search?q={encoded}&format=rss"
        xml_data = await _fetch_rss(client, url)
        if not xml_data: return []
        
        feed = feedparser.parse(xml_data)
        results = []
        for entry in feed.entries[:max_results]:
            raw_url = getattr(entry, "link", "")
            # Extract real URL from Bing wrapper: http://www.bing.com/news/apiclick.aspx?...url=REAL_URL
            try:
                qs = parse_qs(urlparse(raw_url).query)
                if "url" in qs:
                    raw_url = qs["url"][0]
            except Exception:
                pass
                
            results.append({
                "title":   getattr(entry, "title", ""),
                "url":     raw_url,
                "snippet": re.sub(r"<[^>]+>", "", getattr(entry, "summary", "")),
                "source":  "Bing News",
            })
        return results
    except Exception as e:
        logger.debug("Bing News RSS error: %s", e)
    return []


async def _scan_single_factcheck_feed(client: httpx.AsyncClient, name: str, url: str, keywords: List[str], min_score: float = 0.3) -> List[Dict]:
    try:
        xml_data = await _fetch_rss(client, url)
        if not xml_data: return []
        
        feed = feedparser.parse(xml_data)
        items = []
        for entry in feed.entries[:40]:
            title   = getattr(entry, "title", "") or ""
            summary = re.sub(r"<[^>]+>", "", getattr(entry, "summary", "") or "")
            link    = getattr(entry, "link", "") or ""
            text    = (title + " " + summary).lower()
            hits    = sum(1 for kw in keywords if kw.lower() in text)
            score   = hits / max(len(keywords), 1)
            if score >= min_score:
                items.append({
                    "title": title, "url": link, "snippet": summary,
                    "source": f"FactCheck:{name}", "match_score": score,
                })
        return sorted(items, key=lambda x: x["match_score"], reverse=True)[:3]
    except Exception:
        return []


async def _factcheck_rss_scan(client: httpx.AsyncClient, keywords: List[str]) -> List[Dict]:
    """Scan all 10 fact-check RSS feeds concurrently."""
    tasks = [_scan_single_factcheck_feed(client, name, url, keywords) for name, url in FACTCHECK_RSS]
    results_list = await asyncio.gather(*tasks)
    
    flat_results = []
    for r in results_list:
        flat_results.extend(r)
    return flat_results


def _normalize_url(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}{p.path}".rstrip("/").lower()


def _get_domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().lstrip("www.")
    except Exception:
        return ""


async def multi_source_search_async(queries: List[str], keywords: List[str], send_status=None) -> List[Dict]:
    """
    Run all 5 search engines + fact-check RSS in parallel using asyncio.
    """
    all_results: List[Dict] = []
    
    if send_status:
        await send_status(f"Scanning {len(FACTCHECK_RSS)} Fact-Check feeds and 5 search engines concurrently...")

    async with httpx.AsyncClient(headers=HEADERS, timeout=TIMEOUT, follow_redirects=True) as client:
        
        # Build tasks for all queries across all engines
        tasks = []
        for q in queries[:5]:
            tasks.append(_ddg_search(q, 10))
            tasks.append(_jina_search(client, q, 5))
            tasks.append(_wikipedia_search(client, q, 4))
            tasks.append(_bing_news_rss(client, q, 6))
            
        tasks.append(_factcheck_rss_scan(client, keywords))
        
        results_lists = await asyncio.gather(*tasks)
        for r_list in results_lists:
            all_results.extend(r_list)

    # Deduplicate by normalized URL
    seen: set = set()
    unique: List[Dict] = []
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
        unique.append(r)

    logger.info("  🔍 Search pool: %d unique URLs from %d raw results", len(unique), len(all_results))
    return unique
