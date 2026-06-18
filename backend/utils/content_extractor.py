"""
Content Extractor — Layer 4 of Deep Research Agent
====================================================
Extracts main article text from URLs using Jina Reader (free),
Trafilatura (local), and Wikipedia REST API.
Fully ASYNC execution for extreme speed.
"""

import asyncio
import logging
import re
from typing import List, Dict
import httpx

try:
    import trafilatura
except ImportError:
    trafilatura = None

logger = logging.getLogger("TruthLensAI.ContentExtractor")

JINA_READER_URL = "https://r.jina.ai/"
HEADERS = {"User-Agent": "TruthLensAI-Research/2.0 (async)"}
TIMEOUT = 12.0
MAX_CHARS = 10000  # Cap content length to avoid memory explosion


async def _extract_wikipedia(client: httpx.AsyncClient, url: str) -> str:
    """Fast extraction for Wikipedia via REST API."""
    try:
        title = url.split("/wiki/")[-1].split("#")[0]
        resp = await client.get(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}",
        )
        if resp.status_code == 200:
            return resp.json().get("extract", "")
    except Exception as e:
        logger.debug("Wikipedia extraction error for %s: %s", url, e)
    return ""

async def _extract_jina(client: httpx.AsyncClient, url: str) -> str:
    """Extract content using Jina Reader (returns Markdown)."""
    try:
        resp = await client.get(f"{JINA_READER_URL}{url}")
        if resp.status_code == 200:
            return resp.text.strip()
    except Exception as e:
        logger.debug("Jina extraction error for %s: %s", url, e)
    return ""

async def _extract_trafilatura(url: str) -> str:
    """Local fallback extraction using Trafilatura (blocking, so run in thread if needed, but it's fast)."""
    if not trafilatura:
        return ""
    try:
        # trafilatura.fetch_url is blocking
        loop = asyncio.get_event_loop()
        downloaded = await loop.run_in_executor(None, trafilatura.fetch_url, url)
        if downloaded:
            text = trafilatura.extract(downloaded)
            return text if text else ""
    except Exception as e:
        logger.debug("Trafilatura extraction error for %s: %s", url, e)
    return ""

async def _extract_single(client: httpx.AsyncClient, item: Dict) -> Dict:
    url = item.get("url", "")
    if not url:
        return item
    
    content = ""
    if "wikipedia.org" in url:
        content = await _extract_wikipedia(client, url)
        
    if not content:
        content = await _extract_jina(client, url)
        
    if not content:
        content = await _extract_trafilatura(url)
        
    if content:
        content = content[:MAX_CHARS]
        # Basic cleanup: remove excessive newlines
        content = re.sub(r'\n{3,}', '\n\n', content)
        
    item["content"] = content
    return item

async def extract_contents_async(ranked_urls: List[Dict], send_status=None) -> List[Dict]:
    """
    Given a list of ranked URL dictionaries, fetch the content for each concurrently.
    """
    if send_status:
        await send_status(f"Downloading {len(ranked_urls)} documents in parallel for analysis...")
        
    enriched = []
    async with httpx.AsyncClient(headers=HEADERS, timeout=TIMEOUT, follow_redirects=True) as client:
        tasks = [_extract_single(client, item) for item in ranked_urls]
        results = await asyncio.gather(*tasks)
        
        for res in results:
            if res.get("content"):
                enriched.append(res)
                
    logger.info("  📄 Extracted content for %d/%d sources", len(enriched), len(ranked_urls))
    return enriched
