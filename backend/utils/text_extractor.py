"""
Advanced Article Text Extractor
================================
A multi-engine extraction pipeline that intelligently retrieves clean article
text from any news URL. It uses a primary engine (Trafilatura) with an
automatic fallback to a secondary engine (BeautifulSoup + heuristic scoring).

Features:
  - Multi-engine extraction with automatic fallback
  - Smart metadata extraction (title, author, date, language, source domain)
  - User-Agent rotation to bypass basic bot-protection
  - Content quality scoring to validate extraction results
  - Automatic encoding detection and normalization
"""

import re
import random
import logging
from urllib.parse import urlparse
from dataclasses import dataclass, field
from typing import Optional

import requests
import trafilatura
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# User-Agent pool – rotated on every request to reduce bot-detection risk
# ---------------------------------------------------------------------------
_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.5; rv:126.0) Gecko/20100101 Firefox/126.0",
]

# Tags that almost never contain article body text
_NOISE_TAGS = [
    "script", "style", "nav", "header", "footer", "aside", "form",
    "iframe", "noscript", "svg", "button", "input", "select", "textarea",
    "figure", "figcaption", "video", "audio", "canvas", "map",
]

# Minimum number of words for a result to be considered valid
_MIN_WORD_COUNT = 80


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------
@dataclass
class ExtractionResult:
    """Structured result returned by the extractor."""
    success: bool
    url: str
    source_domain: str = ""
    title: str = ""
    author: str = ""
    publish_date: str = ""
    language: str = ""
    text: str = ""
    word_count: int = 0
    extraction_engine: str = ""
    quality_score: float = 0.0  # 0.0 – 1.0
    error: str = ""
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "url": self.url,
            "source_domain": self.source_domain,
            "title": self.title,
            "author": self.author,
            "publish_date": self.publish_date,
            "language": self.language,
            "text": self.text,
            "word_count": self.word_count,
            "extraction_engine": self.extraction_engine,
            "quality_score": round(self.quality_score, 2),
            "error": self.error,
            "metadata": self.metadata,
        }


# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------
def _get_headers() -> dict:
    """Return HTTP headers with a randomly selected User-Agent."""
    return {
        "User-Agent": random.choice(_USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "DNT": "1",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
    }


def _fetch_html(url: str, timeout: int = 15) -> Optional[str]:
    """Download the raw HTML of a page with spoofed headers."""
    try:
        response = requests.get(url, headers=_get_headers(), timeout=timeout, allow_redirects=True)
        response.raise_for_status()
        response.encoding = response.apparent_encoding  # auto-detect encoding
        return response.text
    except requests.RequestException as exc:
        logger.warning("Failed to fetch URL %s: %s", url, exc)
        return None


def _compute_quality_score(text: str, title: str) -> float:
    """
    Heuristic quality score (0.0 – 1.0) for the extracted content.
    Factors: word count, sentence count, avg sentence length, presence of
    title words in body, paragraph structure.
    """
    if not text:
        return 0.0

    words = text.split()
    word_count = len(words)
    sentences = [s.strip() for s in re.split(r'[.!?]+', text) if s.strip()]
    sentence_count = len(sentences)

    score = 0.0

    # --- Word count contribution (max 0.30) ---
    if word_count >= 500:
        score += 0.30
    elif word_count >= 200:
        score += 0.20
    elif word_count >= _MIN_WORD_COUNT:
        score += 0.10

    # --- Sentence structure (max 0.25) ---
    if sentence_count >= 5:
        avg_len = word_count / max(sentence_count, 1)
        if 10 <= avg_len <= 35:
            score += 0.25
        elif 5 <= avg_len < 10 or 35 < avg_len <= 50:
            score += 0.15
        else:
            score += 0.05

    # --- Paragraph structure (max 0.20) ---
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    if len(paragraphs) >= 3:
        score += 0.20
    elif len(paragraphs) >= 2:
        score += 0.10

    # --- Title relevance (max 0.15) ---
    if title:
        title_words = set(title.lower().split())
        body_words = set(text[:500].lower().split())
        overlap = title_words & body_words
        if len(overlap) >= 2:
            score += 0.15
        elif len(overlap) >= 1:
            score += 0.08

    # --- Low noise indicator (max 0.10) ---
    noise_patterns = [r'cookie', r'subscribe', r'sign\s?up', r'advertisement', r'sponsored']
    noise_hits = sum(1 for p in noise_patterns if re.search(p, text[:300], re.IGNORECASE))
    if noise_hits == 0:
        score += 0.10
    elif noise_hits <= 1:
        score += 0.05

    return min(score, 1.0)


def _clean_text(text: str) -> str:
    """Normalize whitespace and remove residual artifacts."""
    # Collapse multiple blank lines
    text = re.sub(r'\n{3,}', '\n\n', text)
    # Remove leading/trailing whitespace on each line
    lines = [line.strip() for line in text.splitlines()]
    text = "\n".join(lines)
    # Remove common social media share artifacts
    text = re.sub(r'Share\s*(on\s*)?(Facebook|Twitter|LinkedIn|WhatsApp|Email|Reddit)[\s.,]*', '', text, flags=re.IGNORECASE)
    # Remove "Read more" / "Also read" lines
    text = re.sub(r'^(Read\s+more|Also\s+read|Related\s+stories?)[:\s].*$', '', text, flags=re.MULTILINE | re.IGNORECASE)
    return text.strip()


# ---------------------------------------------------------------------------
# Engine 1 – Trafilatura (Primary)
# ---------------------------------------------------------------------------
def _extract_with_trafilatura(html: str, url: str) -> Optional[ExtractionResult]:
    """Use Trafilatura for high-accuracy content extraction."""
    try:
        text = trafilatura.extract(
            html,
            include_comments=False,
            include_tables=False,
            no_fallback=False,
            favor_precision=True,
            url=url,
        )
        if not text or len(text.split()) < _MIN_WORD_COUNT:
            return None

        metadata = trafilatura.extract(
            html,
            output_format="json",
            include_comments=False,
            url=url,
        )

        title, author, date, language = "", "", "", ""
        if metadata:
            import json
            try:
                meta_dict = json.loads(metadata)
                title = meta_dict.get("title", "")
                author = meta_dict.get("author", "")
                date = meta_dict.get("date", "")
                language = meta_dict.get("language", "")
            except (json.JSONDecodeError, TypeError):
                pass

        cleaned = _clean_text(text)
        domain = urlparse(url).netloc

        return ExtractionResult(
            success=True,
            url=url,
            source_domain=domain,
            title=title,
            author=author,
            publish_date=date,
            language=language,
            text=cleaned,
            word_count=len(cleaned.split()),
            extraction_engine="trafilatura",
            quality_score=_compute_quality_score(cleaned, title),
        )
    except Exception as exc:
        logger.warning("Trafilatura extraction failed: %s", exc)
        return None


# ---------------------------------------------------------------------------
# Engine 2 – BeautifulSoup Heuristic (Fallback)
# ---------------------------------------------------------------------------
def _extract_with_beautifulsoup(html: str, url: str) -> Optional[ExtractionResult]:
    """
    Fallback extractor using BeautifulSoup.
    Strategy: remove noise tags, then find the densest text container.
    """
    try:
        soup = BeautifulSoup(html, "html.parser")

        # --- Extract metadata from <head> ---
        title = ""
        title_tag = soup.find("title")
        if title_tag:
            title = title_tag.get_text(strip=True)
        og_title = soup.find("meta", property="og:title")
        if og_title and og_title.get("content"):
            title = og_title["content"]

        author = ""
        author_meta = soup.find("meta", attrs={"name": "author"})
        if author_meta and author_meta.get("content"):
            author = author_meta["content"]

        date = ""
        for attr_name in ["article:published_time", "datePublished", "date"]:
            date_meta = soup.find("meta", attrs={"property": attr_name}) or soup.find("meta", attrs={"name": attr_name})
            if date_meta and date_meta.get("content"):
                date = date_meta["content"]
                break

        # --- Strip noise tags ---
        for tag_name in _NOISE_TAGS:
            for tag in soup.find_all(tag_name):
                tag.decompose()

        # --- Find the best content container ---
        # Score each <div> / <article> / <section> by text density
        candidates = soup.find_all(["article", "div", "section", "main"])
        best_text = ""
        best_score = 0

        for container in candidates:
            paragraphs = container.find_all("p")
            text_parts = [p.get_text(strip=True) for p in paragraphs if len(p.get_text(strip=True)) > 30]
            combined = "\n\n".join(text_parts)
            word_count = len(combined.split())

            # Score = word count (favoring longer, well-structured content)
            score = word_count
            # Bonus for <article> tags (semantic HTML)
            if container.name == "article":
                score *= 1.5
            if container.name == "main":
                score *= 1.3

            if score > best_score:
                best_score = score
                best_text = combined

        if not best_text or len(best_text.split()) < _MIN_WORD_COUNT:
            return None

        cleaned = _clean_text(best_text)
        domain = urlparse(url).netloc

        return ExtractionResult(
            success=True,
            url=url,
            source_domain=domain,
            title=title,
            author=author,
            publish_date=date,
            language="",
            text=cleaned,
            word_count=len(cleaned.split()),
            extraction_engine="beautifulsoup_heuristic",
            quality_score=_compute_quality_score(cleaned, title),
        )
    except Exception as exc:
        logger.warning("BeautifulSoup extraction failed: %s", exc)
        return None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def extract_article(url: str) -> ExtractionResult:
    """
    Extract clean article text from a news URL.

    Uses a multi-engine pipeline:
      1. Fetch the raw HTML with spoofed headers.
      2. Try Trafilatura (ML-based, high accuracy).
      3. If that fails or returns low-quality text, fall back to
         BeautifulSoup with heuristic scoring.
      4. Return a structured ExtractionResult with metadata and quality score.
    """
    domain = urlparse(url).netloc
    logger.info("Starting extraction for: %s", url)

    # Step 1 – Fetch HTML
    html = _fetch_html(url)
    if not html:
        return ExtractionResult(
            success=False,
            url=url,
            source_domain=domain,
            error="Failed to download the webpage. The URL may be invalid or the site is blocking requests.",
            extraction_engine="none",
        )

    # Step 2 – Primary engine: Trafilatura
    result = _extract_with_trafilatura(html, url)
    if result and result.quality_score >= 0.40:
        logger.info("Trafilatura succeeded (quality=%.2f, words=%d)", result.quality_score, result.word_count)
        return result

    # Step 3 – Fallback engine: BeautifulSoup
    logger.info("Trafilatura insufficient, falling back to BeautifulSoup...")
    fallback = _extract_with_beautifulsoup(html, url)
    if fallback and fallback.quality_score >= 0.25:
        logger.info("BeautifulSoup succeeded (quality=%.2f, words=%d)", fallback.quality_score, fallback.word_count)
        return fallback

    # Step 4 – Return whichever had the better score, if any
    if result and fallback:
        winner = result if result.quality_score >= fallback.quality_score else fallback
        logger.info("Returning best-effort result from %s (quality=%.2f)", winner.extraction_engine, winner.quality_score)
        return winner
    if result:
        return result
    if fallback:
        return fallback

    return ExtractionResult(
        success=False,
        url=url,
        source_domain=domain,
        error="Both extraction engines failed to retrieve meaningful article content.",
        extraction_engine="none",
    )


def extract_from_text(raw_text: str) -> ExtractionResult:
    """
    Create an ExtractionResult from raw text that a user pastes directly
    (instead of providing a URL).
    """
    cleaned = _clean_text(raw_text)
    word_count = len(cleaned.split())

    if word_count < 20:
        return ExtractionResult(
            success=False,
            url="direct_text_input",
            error="The provided text is too short to analyze. Please provide at least a paragraph.",
            extraction_engine="direct_input",
        )

    return ExtractionResult(
        success=True,
        url="direct_text_input",
        source_domain="user_provided",
        title="",
        text=cleaned,
        word_count=word_count,
        extraction_engine="direct_input",
        quality_score=_compute_quality_score(cleaned, ""),
    )
