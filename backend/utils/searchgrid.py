"""TruthLens SearchGrid client for the private SearXNG JSON API.

The adapter keeps SearXNG isolated behind a small, typed-ish boundary: callers
receive normalised, deduplicated, HTTP(S)-only discovery results and never need
to know which metasearch engine returned a source.  SearXNG is the sole
discovery boundary; if it is unavailable, callers receive no search results
rather than silently sending queries to a different provider.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Iterable, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests

from .cache import TTLCache

logger = logging.getLogger("TruthLensAI.SearchGrid")

_TRACKING_PARAMS = {
    "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "ref_src",
    "source", "src", "spm",
}


def _bounded_int(value: Optional[str], default: int, minimum: int, maximum: int) -> int:
    try:
        return max(minimum, min(int(value or default), maximum))
    except (TypeError, ValueError):
        return default


def _bounded_float(value: Optional[str], default: float, minimum: float, maximum: float) -> float:
    try:
        return max(minimum, min(float(value or default), maximum))
    except (TypeError, ValueError):
        return default


_CACHE = TTLCache(
    ttl=_bounded_int(os.getenv("TL_SEARCHGRID_CACHE_TTL"), 900, 1, 86_400),
    maxsize=_bounded_int(os.getenv("TL_SEARCHGRID_CACHE_SIZE"), 512, 1, 10_000),
)


def _truthy(value: Optional[str], default: bool = True) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def canonical_url(value: str) -> str:
    """Return a display-safe canonical URL, or an empty string for invalid URLs."""
    try:
        parts = urlsplit((value or "").strip())
    except ValueError:
        return ""
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        return ""
    query = urlencode(
        [
            (key, item)
            for key, item in parse_qsl(parts.query, keep_blank_values=True)
            if not key.lower().startswith("utm_") and key.lower() not in _TRACKING_PARAMS
        ],
        doseq=True,
    )
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", query, ""))


def _domain(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def _clean_text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


@dataclass(frozen=True)
class SearchGridConfig:
    base_url: str
    timeout_seconds: float
    max_results: int
    enabled: bool
    max_pages: int = 3
    parallel_queries: int = 6
    max_results_per_domain: int = 3
    case_engines: str = "bing,mwmbl"
    case_research_engines: str = "bing,mwmbl,openalex"

    @classmethod
    def from_environment(cls) -> "SearchGridConfig":
        base = os.getenv("TL_SEARCHGRID_URL", "http://localhost:8081").strip().rstrip("/")
        return cls(
            base_url=base,
            timeout_seconds=_bounded_float(os.getenv("TL_SEARCHGRID_TIMEOUT"), 12.0, 1.0, 30.0),
            max_results=_bounded_int(os.getenv("TL_SEARCHGRID_MAX_RESULTS"), 60, 1, 120),
            enabled=_truthy(os.getenv("TL_SEARCHGRID_ENABLED"), default=True),
            max_pages=_bounded_int(os.getenv("TL_SEARCHGRID_MAX_PAGES"), 3, 1, 4),
            parallel_queries=_bounded_int(os.getenv("TL_SEARCHGRID_PARALLEL_QUERIES"), 6, 1, 16),
            max_results_per_domain=_bounded_int(
                os.getenv("TL_SEARCHGRID_MAX_RESULTS_PER_DOMAIN"), 3, 1, 8
            ),
            case_engines=os.getenv("TL_SEARCHGRID_CASE_ENGINES", "bing,mwmbl").strip(),
            case_research_engines=os.getenv("TL_SEARCHGRID_CASE_RESEARCH_ENGINES", "bing,mwmbl,openalex").strip(),
        )


class SearchGridClient:
    """Small, dependency-light client for a private SearXNG service."""

    def __init__(self, config: Optional[SearchGridConfig] = None, session: Optional[requests.Session] = None):
        self.config = config or SearchGridConfig.from_environment()
        self._provided_session = session
        self._thread_local = threading.local()
        self._health_lock = threading.Lock()
        self._health = ("unavailable", float("-inf"))

    def _session(self) -> requests.Session:
        """Use one requests session per worker thread for safe agent fan-out."""
        if self._provided_session is not None:
            return self._provided_session
        session = getattr(self._thread_local, "session", None)
        if session is None:
            session = requests.Session()
            self._thread_local.session = session
        return session

    def status(self) -> dict[str, Any]:
        return {
            "name": "SearchGrid",
            "provider": "SearXNG",
            "enabled": self.config.enabled,
            "base_url": self.config.base_url if self.config.enabled else None,
            "max_results": self.config.max_results,
            "max_pages": self.config.max_pages,
            "parallel_queries": self.config.parallel_queries,
            "max_results_per_domain": self.config.max_results_per_domain,
            "cache": _CACHE.stats(),
        }

    def readiness(self) -> str:
        if not self.config.enabled:
            return "disabled"
        with self._health_lock:
            state, checked_at = self._health
            if time.monotonic() - checked_at < 15:
                return state
            try:
                response = self._session().get(f"{self.config.base_url}/healthz", timeout=1, allow_redirects=False)
                state = "online" if response.status_code == 200 else "unavailable"
            except requests.RequestException:
                state = "unavailable"
            self._health = (state, time.monotonic())
            return state

    def _observe_page(self, params: dict[str, str], page: int) -> tuple[str, list[dict[str, Any]]]:
        """Keep empty results distinguishable from failed or incomplete searches."""
        try:
            response = self._session().get(
                f"{self.config.base_url}/search",
                params={**params, "pageno": str(page)},
                headers={"Accept": "application/json", "User-Agent": "TruthLens-SearchGrid/1.0"},
                timeout=self.config.timeout_seconds,
                allow_redirects=False,
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                return "invalid_response", []
            results = [item for item in payload["results"] if isinstance(item, dict)]
            if payload.get("unresponsive_engines"):
                return ("partial" if results else "unavailable"), results
            return ("ok" if results else "no_matches"), results
        except requests.Timeout:
            return "timeout", []
        except requests.HTTPError as exc:
            status_code = exc.response.status_code if exc.response is not None else 0
            return ("rate_limited" if status_code == 429 else "unavailable"), []
        except (requests.RequestException, ValueError):
            return "unavailable", []

    def _fetch_page(self, params: dict[str, str], page: int) -> list[dict[str, Any]]:
        return self._observe_page(params, page)[1]

    def search_observed(
        self, query: str, *, categories: str = "general,news", page: int = 1, limit: int | None = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Case-scoped discovery without the shared legacy result cache."""
        query = _clean_text(query, 450)
        if not self.config.enabled or not query:
            return "disabled" if query else "skipped", []
        params = {"q": query, "format": "json", "language": "all", "safesearch": "1"}
        engines = self.config.case_research_engines if "science" in categories.split(",") else self.config.case_engines
        if engines:
            # SearXNG combines explicit engines and category defaults when both are present.
            params["engines"] = engines
        else:
            params["categories"] = categories
        state, raw = self._observe_page(params, page)
        normalised = self._normalise_results(raw, limit, max_per_domain=None)
        return ("no_matches" if state == "ok" and not normalised else state), normalised

    def search(
        self,
        query: str,
        *,
        categories: Iterable[str] = ("general", "news"),
        language: str = "en",
        time_range: Optional[str] = None,
        limit: Optional[int] = None,
        pages: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        query = _clean_text(query, 500)
        if not query or not self.config.enabled:
            return []

        safe_categories = tuple(
            category for category in categories if category in {"general", "news", "science", "images", "videos", "files"}
        ) or ("general",)
        safe_language = language if language.replace("-", "").isalnum() and len(language) <= 12 else "en"
        safe_range = time_range if time_range in {"day", "week", "month", "year"} else None
        result_limit = max(1, min(limit or self.config.max_results, self.config.max_results))
        page_count = max(1, min(pages or self.config.max_pages, self.config.max_pages))
        cache_key = (
            query, safe_categories, safe_language, safe_range, result_limit, page_count,
            self.config.max_results_per_domain, self.config.base_url,
        )
        cached = _CACHE.get(cache_key)
        if cached is not None:
            return cached

        params: dict[str, str] = {
            "q": query,
            "format": "json",
            "categories": ",".join(safe_categories),
            "language": safe_language,
            "safesearch": "1",
        }
        if safe_range:
            params["time_range"] = safe_range

        started = time.monotonic()
        # SearXNG fans a request out to its selected engines.  Fetching a small,
        # bounded number of pages in parallel gives the research agents broader
        # coverage without allowing unbounded query amplification.
        if page_count == 1:
            raw_results = self._fetch_page(params, 1)
        else:
            page_results: dict[int, list[dict[str, Any]]] = {}
            with ThreadPoolExecutor(max_workers=page_count, thread_name_prefix="searchgrid-page") as pool:
                futures = {pool.submit(self._fetch_page, params, page): page for page in range(1, page_count + 1)}
                for future in as_completed(futures):
                    page_results[futures[future]] = future.result()
            raw_results = [result for page in range(1, page_count + 1) for result in page_results.get(page, [])]

        if not raw_results:
            logger.info("SearchGrid returned no results across %d page(s)", page_count)
            return []

        results = self._normalise_results(
            raw_results,
            result_limit,
            max_per_domain=self.config.max_results_per_domain,
        )
        _CACHE.set(cache_key, results)
        logger.info(
            "SearchGrid returned %s domain-diverse results across %d page(s) in %.2fs",
            len(results), page_count, time.monotonic() - started,
        )
        return results

    def search_many(
        self,
        queries: Iterable[str],
        **kwargs: Any,
    ) -> list[list[dict[str, Any]]]:
        """Run distinct evidence queries concurrently through the same service.

        The method preserves the caller's input order. Duplicate or empty
        queries share a single request/result, protecting upstream engines from
        accidental fan-out while still making deep research substantially more
        comprehensive than a serial search loop.
        """
        cleaned_queries = [_clean_text(query, 500) for query in queries]
        unique_queries = list(dict.fromkeys(query for query in cleaned_queries if query))
        if not unique_queries or not self.config.enabled:
            return [[] for _ in cleaned_queries]

        results_by_query: dict[str, list[dict[str, Any]]] = {}
        worker_count = min(self.config.parallel_queries, len(unique_queries))
        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="searchgrid-query") as pool:
            futures = {pool.submit(self.search, query, **kwargs): query for query in unique_queries}
            for future in as_completed(futures):
                results_by_query[futures[future]] = future.result()
        return [results_by_query.get(query, []) if query else [] for query in cleaned_queries]

    @staticmethod
    def _normalise_results(
        raw_results: Iterable[dict[str, Any]],
        limit: int | None,
        *,
        max_per_domain: int | None = 3,
    ) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        per_domain: dict[str, int] = {}

        for raw in raw_results:
            url = canonical_url(str(raw.get("url", "")))
            domain = _domain(url)
            if not url or not domain or url in seen_urls:
                continue
            if max_per_domain is not None and per_domain.get(domain, 0) >= max_per_domain:
                continue
            seen_urls.add(url)
            per_domain[domain] = per_domain.get(domain, 0) + 1
            engines = raw.get("engines") or []
            output.append(
                {
                    "title": _clean_text(raw.get("title"), 300) or domain,
                    "url": url,
                    "snippet": _clean_text(raw.get("content"), 1000),
                    "domain": domain,
                    "engines": [str(engine) for engine in engines[:5]],
                    "category": _clean_text(raw.get("category"), 40),
                    "published_date": _clean_text(raw.get("publishedDate"), 64),
                    # Preserve safe, relevant SearXNG media fields so image and
                    # video search can feed forensic workflows without another
                    # discovery service.
                    "image_url": canonical_url(str(raw.get("img_src", ""))),
                    "thumbnail_url": canonical_url(
                        str(raw.get("thumbnail_src") or raw.get("thumbnail") or "")
                    ),
                    "iframe_url": canonical_url(str(raw.get("iframe_src", ""))),
                    "audio_url": canonical_url(str(raw.get("audio_src", ""))),
                    "discovery_source": "searchgrid",
                }
            )
            if limit is not None and len(output) >= limit:
                break
        return output


_client: Optional[SearchGridClient] = None


def get_client() -> SearchGridClient:
    global _client
    if _client is None:
        _client = SearchGridClient()
    return _client


def discover(query: str, **kwargs: Any) -> list[dict[str, Any]]:
    """Convenience entry point used by the research pipeline and API."""
    return get_client().search(query, **kwargs)


def discover_many(queries: Iterable[str], **kwargs: Any) -> list[list[dict[str, Any]]]:
    """Bounded parallel convenience entry point for multi-agent research."""
    return get_client().search_many(queries, **kwargs)


def status() -> dict[str, Any]:
    return get_client().status()
