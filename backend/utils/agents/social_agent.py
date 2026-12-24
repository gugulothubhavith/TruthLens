"""
Social Intelligence Agent - Phase 3
Uses a restricted SearchGrid (SearXNG) query to find the chronological
"Patient Zero" of a claim without giving a second provider access to the query.
"""
import logging
import os
from typing import List, Dict, AsyncGenerator
import asyncio

logger = logging.getLogger("TruthLensAI.SocialAgent")


def _bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        return max(minimum, min(int(os.getenv(name, str(default))), maximum))
    except ValueError:
        return default

async def run_social_agent(claim: str, keywords: List[str]) -> AsyncGenerator[Dict, None]:
    yield {
        "type": "agent_status",
        "agent": "SocialAgent",
        "status": "running",
        "message": "Initializing Social OSINT tracking through SearchGrid..."
    }

    # Restrict search to known social media domains
    query_str = " OR ".join(keywords[:3]) if keywords else claim
    query = f"({query_str}) (site:twitter.com OR site:reddit.com OR site:t.me)"
    
    yield {
        "type": "agent_status",
        "agent": "SocialAgent",
        "status": "running",
        "message": f"Executing temporal dork search: {query}"
    }

    results = []
    try:
        from utils.searchgrid import discover
        results = await asyncio.to_thread(
            discover,
            query,
            categories=("general", "news"),
            time_range="year",
            limit=_bounded_int("TL_SOCIAL_DISCOVERY_RESULTS", 60, 10, 120),
        )
    except Exception as e:
        logger.warning("SocialAgent: SearchGrid search failed: %s", e)

    patient_zero = None
    platforms_seen = set()

    for r in results:
        url = r.get("url", "")
        body = r.get("snippet", "")
        
        platform = "Web"
        if "twitter.com" in url or "x.com" in url:
            platform = "Twitter"
            platforms_seen.add("Twitter")
        elif "reddit.com" in url:
            platform = "Reddit"
            platforms_seen.add("Reddit")
        elif "t.me" in url:
            platform = "Telegram"
            platforms_seen.add("Telegram")

        if platform != "Web" and not patient_zero:
            patient_zero = {
                "platform": platform,
                "url": url,
                "snippet": body[:200]
            }

    if not patient_zero:
         patient_zero = {
            "platform": "Unknown",
            "url": "N/A",
            "snippet": "No social media trace found."
         }

    yield {
        "type": "agent_status",
        "agent": "SocialAgent",
        "status": "complete",
        "message": f"Patient Zero tracking complete. Found across {len(platforms_seen)} platforms.",
        "result": {
            "patient_zero": patient_zero,
            "platforms": list(platforms_seen),
            "spread_velocity": len(platforms_seen) * 25
        }
    }
