"""
Tavily Web Search Client
=========================
Performs AI-optimized web searches using the Tavily API to find corroborating
or contradicting evidence for claims extracted from news articles.

Tavily is specifically designed for AI agents – instead of returning raw links,
it extracts and returns the relevant text from search results, making it
perfect for feeding into an LLM for verification.

API Docs: https://docs.tavily.com/
"""

import logging
from typing import Optional
from dataclasses import dataclass, field

import requests

logger = logging.getLogger(__name__)

_TAVILY_SEARCH_URL = "https://api.tavily.com/search"


@dataclass
class SearchSource:
    """A single source found during web search."""
    title: str = ""
    url: str = ""
    content: str = ""        # Extracted relevant text from the source
    relevance_score: float = 0.0
    domain: str = ""

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "content": self.content,
            "relevance_score": round(self.relevance_score, 3),
            "domain": self.domain,
        }


@dataclass
class WebSearchResult:
    """Aggregated web search result for a claim."""
    query: str = ""
    answer: str = ""             # Tavily's AI-generated answer summary
    sources: list = field(default_factory=list)
    total_sources: int = 0
    search_depth: str = ""       # "basic" or "advanced"
    error: str = ""

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "answer": self.answer,
            "sources": [s.to_dict() if isinstance(s, SearchSource) else s for s in self.sources],
            "total_sources": self.total_sources,
            "search_depth": self.search_depth,
            "error": self.error,
        }

    def get_context_for_llm(self) -> str:
        """
        Format the search results into a single text block optimized
        for feeding into an LLM for analysis.
        """
        if not self.sources and not self.answer:
            return f"No web search results found for: '{self.query}'"

        parts = [f"=== Web Search Results for: '{self.query}' ===\n"]

        if self.answer:
            parts.append(f"AI Summary: {self.answer}\n")

        for i, source in enumerate(self.sources, 1):
            src = source if isinstance(source, SearchSource) else SearchSource(**source)
            parts.append(f"--- Source {i}: {src.title} ({src.domain}) ---")
            parts.append(f"URL: {src.url}")
            parts.append(f"Content: {src.content}\n")

        return "\n".join(parts)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def search_web(
    query: str,
    api_key: str,
    search_depth: str = "advanced",
    max_results: int = 5,
    include_answer: bool = True,
    topic: str = "news",
) -> WebSearchResult:
    """
    Search the web for evidence related to a claim using Tavily.

    Args:
        query: The claim or question to search for.
        api_key: Tavily API key.
        search_depth: "basic" (faster) or "advanced" (deeper, more accurate).
        max_results: Max number of source results.
        include_answer: Whether to include Tavily's AI answer summary.
        topic: "general" or "news" (optimizes search for news content).

    Returns:
        WebSearchResult with sources and optional AI answer.
    """
    if not api_key:
        return WebSearchResult(
            query=query,
            error="Tavily API key is not configured. Skipping web search verification.",
        )

    try:
        payload = {
            "api_key": api_key,
            "query": query,
            "search_depth": search_depth,
            "max_results": max_results,
            "include_answer": include_answer,
            "topic": topic,
        }

        response = requests.post(_TAVILY_SEARCH_URL, json=payload, timeout=30)
        response.raise_for_status()
        data = response.json()

        sources: list[SearchSource] = []
        for result in data.get("results", []):
            url = result.get("url", "")
            domain = ""
            if url:
                from urllib.parse import urlparse
                domain = urlparse(url).netloc

            sources.append(SearchSource(
                title=result.get("title", ""),
                url=url,
                content=result.get("content", ""),
                relevance_score=result.get("score", 0.0),
                domain=domain,
            ))

        return WebSearchResult(
            query=query,
            answer=data.get("answer", ""),
            sources=sources,
            total_sources=len(sources),
            search_depth=search_depth,
        )

    except requests.HTTPError as exc:
        logger.error("Tavily API HTTP error: %s", exc)
        return WebSearchResult(query=query, error=f"Web search request failed: {exc}")
    except Exception as exc:
        logger.error("Tavily API error: %s", exc)
        return WebSearchResult(query=query, error=f"Unexpected error: {exc}")


def verify_claims(
    claims: list[str],
    api_key: str,
    search_depth: str = "basic",
) -> list[WebSearchResult]:
    """
    Perform web searches for multiple claims.
    Uses "basic" depth by default to conserve API quota.
    """
    results = []
    for claim in claims:
        # Prefix the query for better fact-checking results
        verification_query = f"Is it true that {claim}"
        result = search_web(
            query=verification_query,
            api_key=api_key,
            search_depth=search_depth,
            max_results=3,
            include_answer=True,
            topic="news",
        )
        results.append(result)
    return results
