"""
BrowserAgent — Playwright Headless Browser Scraper
==========================================================
A Playwright-based scraper for JavaScript-heavy sites that
standard HTTP scrapers (trafilatura) can't handle.

Used as a second-tier fallback when content extraction fails:
  Tier 1: trafilatura
  Tier 2: Playwright (this agent)

Features:
  - Launches headless Chromium via sync_playwright in a thread pool
  - Waits for JavaScript to render
  - Extracts rendered DOM text

Zero API keys. Runs locally.

NOTE: Uses sync_playwright inside run_in_executor to avoid the
Windows asyncio NotImplementedError with create_subprocess_exec
inside uvicorn's event loop.
"""

import re
import logging
import asyncio
from typing import Optional

logger = logging.getLogger("TruthLensAI.BrowserAgent")

# Resource types to block for faster page loading
BLOCKED_RESOURCE_TYPES = [
    "image", "media", "font", "stylesheet",
]


def _check_playwright() -> bool:
    """Check if Playwright is available."""
    try:
        from playwright.sync_api import sync_playwright
        return True
    except ImportError:
        return False


_playwright_checked = None  # None = untested


def _sync_extract(url: str, timeout_ms: int = 15000) -> Optional[str]:
    """
    Run Playwright synchronously (called from a thread pool).
    This avoids the Windows asyncio subprocess issue entirely.
    """
    global _playwright_checked
    
    try:
        from playwright.sync_api import sync_playwright
        
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                ]
            )
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                viewport={"width": 1280, "height": 720},
                java_script_enabled=True,
            )
            
            try:
                page = context.new_page()
                
                # Block heavy resources to speed up loading
                def handle_route(route):
                    if route.request.resource_type in BLOCKED_RESOURCE_TYPES:
                        route.abort()
                    else:
                        route.fallback()
                
                page.route("**/*", handle_route)
                
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                
                # Wait for content to render
                page.wait_for_timeout(2000)
                
                # Try to extract article content using smart selectors
                content = page.evaluate("""() => {
                    const selectors = [
                        'article', 'main', '[role="main"]',
                        '.post-content', '.article-body', '.entry-content',
                        '.story-body', '#article-body', '.content'
                    ];
                    for (const sel of selectors) {
                        const el = document.querySelector(sel);
                        if (el && el.innerText.length > 200) return el.innerText;
                    }
                    return document.body.innerText;
                }""")
                
                if content:
                    content = re.sub(r'\n{3,}', '\n\n', content)
                    content = re.sub(r'\t+', ' ', content)
                    content = content.strip()
                
                _playwright_checked = True
                logger.info("🌐 BrowserAgent: Extracted %d chars from %s", len(content) if content else 0, url)
                return content if content and len(content) > 100 else None
                
            finally:
                context.close()
                browser.close()
                
    except Exception as e:
        logger.debug("Playwright sync extraction failed for %s: %s", url, e)
        _playwright_checked = False
        return None


async def extract_with_playwright(url: str, timeout_ms: int = 15000) -> Optional[str]:
    """
    Extract page content using Playwright headless browser.

    Runs in a thread pool to avoid Windows asyncio subprocess issues
    with uvicorn's event loop (NotImplementedError on create_subprocess_exec).

    Args:
        url: The URL to scrape
        timeout_ms: Maximum time to wait for page load

    Returns:
        Extracted text content, or None if failed
    """
    global _playwright_checked

    if not _check_playwright():
        logger.debug("Playwright not installed. Skipping browser extraction.")
        return None

    # If we already know Playwright can't launch, skip
    if _playwright_checked is False:
        return None

    try:
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, _sync_extract, url, timeout_ms)
        return result
    except Exception as e:
        logger.debug("Playwright thread extraction failed for %s: %s", url, e)
        return None
