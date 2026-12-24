"""
Universal Link & Social-Media Ingestion (plan §4B)
==================================================
Paste ANY link — a news article, an X/Twitter post, a Reddit thread, a
YouTube video, or a generic page — and this module detects the platform,
extracts the core claim/text, and normalizes it to a single `SocialClaim`
dict that the rest of the pipeline can analyze.

All network calls are user-initiated, best-effort, time-bounded, and fall back
to generic article extraction. No bulk scraping.
"""

from __future__ import annotations

import re
import logging
from typing import Dict
from urllib.parse import urlparse, quote

logger = logging.getLogger("TruthLensAI.LinkRouter")

_UA = "Mozilla/5.0 (compatible; AI-TruthLens/6.0; +https://build.nvidia.com)"
_TIMEOUT = 12


def detect_platform(url: str) -> str:
    """Classify a URL into a platform bucket (scheme-optional, exact host match)."""
    parsed = urlparse(url if "//" in url else "//" + url, scheme="https")
    host = (parsed.netloc or "").lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]

    def match(hosts):
        # exact host or a subdomain of it — never a loose substring
        return any(host == h or host.endswith("." + h) for h in hosts)

    if match(("x.com", "twitter.com", "t.co")):
        return "x_twitter"
    if match(("reddit.com", "redd.it")):
        return "reddit"
    if match(("youtube.com", "youtu.be")):
        return "youtube"
    if match(("tiktok.com",)):
        return "tiktok"
    if match(("instagram.com",)):
        return "instagram"
    if match(("facebook.com", "fb.com", "fb.watch")):
        return "facebook"
    if match(("linkedin.com",)):
        return "linkedin"
    if match(("threads.net",)):
        return "threads"
    if match(("bsky.app",)):
        return "bluesky"
    if "mastodon" in host or match(("mas.to",)):
        return "mastodon"
    return "news"  # default: treat as a news/generic article


def _strip_html(html: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", html or "", flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&quot;", '"', text)
    text = re.sub(r"&#39;|&apos;", "'", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"&nbsp;", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _blank(url: str, platform: str) -> Dict:
    return {
        "ok": False, "url": url, "platform": platform, "text": "", "title": "",
        "author": "", "posted_at": "", "media": [], "engagement": {}, "lang": "",
        "error": "",
    }


def _get_json(url: str):
    import requests
    r = requests.get(url, headers={"User-Agent": _UA, "Accept": "application/json"}, timeout=_TIMEOUT)
    r.raise_for_status()
    return r.json()


# ── per-platform extractors (best-effort) ──
def _extract_generic(url: str, platform: str = "news") -> Dict:
    out = _blank(url, platform)
    try:
        from utils.text_extractor import extract_article
        ex = extract_article(url)
        if getattr(ex, "success", False) and (ex.text or ex.title):
            out.update(ok=True, text=ex.text or "", title=ex.title or "",
                       author=getattr(ex, "author", "") or "",
                       source_domain=getattr(ex, "source_domain", "") or "",
                       posted_at=getattr(ex, "publish_date", "") or "")
            return out
        out["error"] = getattr(ex, "error", "extraction failed")
    except Exception as e:
        out["error"] = f"generic extraction error: {e}"
    return out


def _extract_twitter(url: str) -> Dict:
    out = _blank(url, "x_twitter")
    try:
        api = f"https://publish.twitter.com/oembed?url={quote(url, safe='')}&dnt=true&omit_script=true"
        data = _get_json(api)
        text = _strip_html(data.get("html", ""))
        if text:
            out.update(ok=True, text=text, title=text[:120],
                       author=data.get("author_name", ""))
            return out
    except Exception as e:
        out["error"] = f"twitter oembed failed: {e}"
    # fallback to generic
    g = _extract_generic(url, "x_twitter")
    return g if g["ok"] else out


def _extract_reddit(url: str) -> Dict:
    out = _blank(url, "reddit")
    try:
        json_url = url.split("?")[0].rstrip("/") + "/.json"
        data = _get_json(json_url)
        post = data[0]["data"]["children"][0]["data"]
        title = post.get("title", "")
        body = post.get("selftext", "") or ""
        text = (title + "\n\n" + body).strip()
        if text:
            out.update(ok=True, text=text, title=title,
                       author=post.get("author", ""),
                       engagement={"score": post.get("score", 0), "comments": post.get("num_comments", 0)})
            return out
    except Exception as e:
        out["error"] = f"reddit json failed: {e}"
    g = _extract_generic(url, "reddit")
    return g if g["ok"] else out


def _extract_youtube(url: str) -> Dict:
    out = _blank(url, "youtube")
    try:
        api = f"https://www.youtube.com/oembed?url={quote(url, safe='')}&format=json"
        data = _get_json(api)
        title = data.get("title", "")
        if title:
            out.update(ok=True, text=title, title=title, author=data.get("author_name", ""))
            return out
    except Exception as e:
        out["error"] = f"youtube oembed failed: {e}"
    g = _extract_generic(url, "youtube")
    return g if g["ok"] else out


def resolve_link(url: str) -> Dict:
    """
    Detect the platform and return a normalized SocialClaim dict:
      {ok, url, platform, text, title, author, posted_at, media, engagement, lang, error}
    Synchronous (network-bound) — call via asyncio.to_thread from async code.
    """
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    platform = detect_platform(url)
    logger.info("🔗 LinkRouter: resolving %s as '%s'", url, platform)

    dispatch = {
        "x_twitter": _extract_twitter,
        "reddit": _extract_reddit,
        "youtube": _extract_youtube,
    }
    try:
        extractor = dispatch.get(platform)
        result = extractor(url) if extractor else _extract_generic(url, platform)
    except Exception as e:
        result = _blank(url, platform)
        result["error"] = f"resolve error: {e}"
    return result
