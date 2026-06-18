"""
BrowserAgent — Playwright Headless Browser Scraper (NEW)
==========================================================
A Playwright-based scraper for JavaScript-heavy sites that
standard HTTP scrapers (trafilatura/Jina) can't handle.

Used as a 3rd-tier fallback when content extraction fails:
  Tier 1: Jina Reader API
  Tier 2: trafilatura
  Tier 3: Playwright (this agent)

Features:
  - Launches headless Chromium
  - Waits for JavaScript to render
  - Auto-dismisses cookie banners
  - Clicks "Read More" / "Show Full Article" buttons
  - Extracts rendered DOM text

Zero API keys. Runs locally.
"""

import re
import logging
import asyncio
from typing import Optional

logger = logging.getLogger("TruthLensAI.BrowserAgent")

# Common cookie banner selectors
COOKIE_SELECTORS = [
    "button:has-text('Accept')",
    "button:has-text('Accept All')",
    "button:has-text('Accept Cookies')",
    "button:has-text('I Agree')",
    "button:has-text('OK')",
    "button:has-text('Got it')",
    "button:has-text('Consent')",
    "[id*='cookie'] button",
    "[class*='cookie'] button",
    "[id*='consent'] button",
    "[class*='consent'] button",
    "[id*='gdpr'] button",
]

# "Read More" button selectors
READ_MORE_SELECTORS = [
    "button:has-text('Read More')",
    "button:has-text('Show More')",
    "button:has-text('Continue Reading')",
    "a:has-text('Read More')",
    "a:has-text('Continue Reading')",
    "[class*='read-more']",
    "[class*='show-more']",
]

# Elements to remove before extracting text
NOISE_SELECTORS = [
    "nav", "header", "footer",
    "[class*='sidebar']", "[class*='menu']",
    "[class*='cookie']", "[class*='banner']",
    "[class*='ad-']", "[class*='advertisement']",
    "[class*='social']", "[class*='share']",
    "[class*='comment']", "[class*='related']",
    "script", "style", "noscript",
]


def _check_playwright() -> bool:
    """Check if Playwright is available."""
    try:
        from playwright.async_api import async_playwright
        return True
    except ImportError:
        return False


async def extract_with_playwright(url: str, timeout_ms: int = 15000) -> Optional[str]:
    """
    Extract page content using Playwright headless browser.
    
    Args:
        url: The URL to scrape
        timeout_ms: Maximum time to wait for page load
    
    Returns:
        Extracted text content, or None if failed
    """
    if not _check_playwright():
        logger.debug("Playwright not installed. Skipping browser extraction.")
        return None
    
    try:
        from playwright.async_api import async_playwright
        
        async with async_playwright() as p:
            # Launch headless browser
            browser = await p.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                    "--disable-extensions",
                ]
            )
            
            context = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                viewport={"width": 1280, "height": 720},
            )
            
            page = await context.new_page()
            
            try:
                # Navigate to URL
                await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                
                # Wait a bit for JS to render
                await asyncio.sleep(2)
                
                # Try to dismiss cookie banners
                for selector in COOKIE_SELECTORS:
                    try:
                        btn = page.locator(selector).first
                        if await btn.is_visible(timeout=500):
                            await btn.click(timeout=1000)
                            await asyncio.sleep(0.5)
                            break
                    except Exception:
                        continue
                
                # Try to click "Read More" buttons
                for selector in READ_MORE_SELECTORS:
                    try:
                        btn = page.locator(selector).first
                        if await btn.is_visible(timeout=500):
                            await btn.click(timeout=1000)
                            await asyncio.sleep(1)
                            break
                    except Exception:
                        continue
                
                # Remove noise elements
                for selector in NOISE_SELECTORS:
                    try:
                        await page.evaluate(f"""
                            document.querySelectorAll('{selector}').forEach(el => el.remove());
                        """)
                    except Exception:
                        continue
                
                # Extract text from the main content area
                # Try common article selectors first
                article_selectors = [
                    "article",
                    "[role='main']",
                    "main",
                    ".article-content",
                    ".post-content",
                    ".entry-content",
                    ".story-body",
                    "#article-body",
                    ".content",
                ]
                
                content = ""
                for selector in article_selectors:
                    try:
                        element = page.locator(selector).first
                        if await element.is_visible(timeout=500):
                            content = await element.inner_text(timeout=2000)
                            if len(content) > 200:
                                break
                    except Exception:
                        continue
                
                # Fallback: get all body text
                if len(content) < 200:
                    try:
                        content = await page.locator("body").inner_text(timeout=3000)
                    except Exception:
                        content = ""
                
                # Clean up the text
                if content:
                    content = re.sub(r'\n{3,}', '\n\n', content)
                    content = re.sub(r'\t+', ' ', content)
                    content = content.strip()
                
                logger.info("🌐 BrowserAgent: Extracted %d chars from %s", len(content), url)
                return content if len(content) > 100 else None
                
            finally:
                await context.close()
                await browser.close()
                
    except Exception as e:
        logger.debug("Playwright extraction failed for %s: %s", url, e)
        return None
