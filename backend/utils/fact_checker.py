"""
Google Fact Check Tools API Client
====================================
Queries Google's Fact Check database to find existing fact-checker reviews
for claims extracted from news articles. This is the first line of defense –
if Snopes, PolitiFact, or Reuters have already rated a claim, we use that
data directly instead of doing expensive web searches.

API Docs: https://developers.google.com/fact-check/tools/api/reference/rest
"""

import logging
from typing import Optional
from dataclasses import dataclass, field

import requests

logger = logging.getLogger(__name__)

_FACT_CHECK_API_URL = "https://factchecktools.googleapis.com/v1alpha1/claims:search"


@dataclass
class ClaimReview:
    """A single fact-check review from an established publisher."""
    claim_text: str = ""
    claimant: str = ""
    publisher_name: str = ""
    publisher_site: str = ""
    review_url: str = ""
    rating_text: str = ""          # e.g. "Mostly False", "True", "Pants on Fire"
    rating_value: Optional[int] = None   # numeric rating if available (1-5 scale)
    language: str = ""
    review_date: str = ""

    def to_dict(self) -> dict:
        return {
            "claim_text": self.claim_text,
            "claimant": self.claimant,
            "publisher_name": self.publisher_name,
            "publisher_site": self.publisher_site,
            "review_url": self.review_url,
            "rating_text": self.rating_text,
            "rating_value": self.rating_value,
            "language": self.language,
            "review_date": self.review_date,
        }


@dataclass
class FactCheckResult:
    """Aggregated fact-check results for a query."""
    query: str = ""
    total_reviews_found: int = 0
    reviews: list = field(default_factory=list)
    has_existing_factcheck: bool = False
    dominant_verdict: str = ""     # Most common rating across reviews
    confidence: str = ""           # "high" / "medium" / "low"
    error: str = ""

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "total_reviews_found": self.total_reviews_found,
            "reviews": [r.to_dict() if isinstance(r, ClaimReview) else r for r in self.reviews],
            "has_existing_factcheck": self.has_existing_factcheck,
            "dominant_verdict": self.dominant_verdict,
            "confidence": self.confidence,
            "error": self.error,
        }


# ---------------------------------------------------------------------------
# Verdict classification helpers
# ---------------------------------------------------------------------------

# Map common textual ratings to a normalized category
_VERDICT_MAP = {
    # FALSE family
    "false": "false", "pants on fire": "false", "incorrect": "false",
    "wrong": "false", "fake": "false", "fabricated": "false",
    "not true": "false", "no evidence": "false", "debunked": "false",
    # MOSTLY FALSE
    "mostly false": "mostly_false", "mostly incorrect": "mostly_false",
    "barely true": "mostly_false",
    # MIXED / HALF TRUE
    "half true": "mixed", "mixed": "mixed", "partially true": "mixed",
    "partly false": "mixed", "misleading": "mixed", "out of context": "mixed",
    "needs context": "mixed", "exaggerated": "mixed",
    # MOSTLY TRUE
    "mostly true": "mostly_true", "mostly correct": "mostly_true",
    # TRUE
    "true": "true", "correct": "true", "accurate": "true", "confirmed": "true",
    # UNRATED
    "unrated": "unrated", "unverifiable": "unrated",
}


def _normalize_rating(raw_rating: str) -> str:
    """Map a raw textual rating to a normalized verdict."""
    lower = raw_rating.lower().strip()
    for keyword, verdict in _VERDICT_MAP.items():
        if keyword in lower:
            return verdict
    return "unrated"


def _determine_dominant_verdict(reviews: list[ClaimReview]) -> tuple[str, str]:
    """
    Determine the most common verdict and a confidence level.
    Returns (dominant_verdict, confidence).
    """
    if not reviews:
        return ("no_data", "low")

    verdicts = [_normalize_rating(r.rating_text) for r in reviews if r.rating_text]
    if not verdicts:
        return ("no_data", "low")

    # Count occurrences
    counts: dict[str, int] = {}
    for v in verdicts:
        counts[v] = counts.get(v, 0) + 1

    dominant = max(counts, key=counts.get)  # type: ignore
    dominant_count = counts[dominant]
    total = len(verdicts)

    # Confidence: how unified the fact-checkers are
    ratio = dominant_count / total
    if ratio >= 0.75 and total >= 2:
        confidence = "high"
    elif ratio >= 0.50:
        confidence = "medium"
    else:
        confidence = "low"

    return (dominant, confidence)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def search_fact_checks(query: str, api_key: str, language: str = "en", max_results: int = 10) -> FactCheckResult:
    """
    Search the Google Fact Check database for existing reviews of a claim.

    Args:
        query: The claim text to search for.
        api_key: Google Cloud API key with Fact Check Tools API enabled.
        language: Language code (default "en").
        max_results: Max number of results to return.

    Returns:
        FactCheckResult with all matching reviews.
    """
    if not api_key:
        return FactCheckResult(
            query=query,
            error="Google Fact Check API key is not configured. Skipping database lookup.",
        )

    try:
        params = {
            "query": query,
            "key": api_key,
            "languageCode": language,
            "pageSize": min(max_results, 20),
        }

        response = requests.get(_FACT_CHECK_API_URL, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()

        claims = data.get("claims", [])
        if not claims:
            return FactCheckResult(
                query=query,
                total_reviews_found=0,
                has_existing_factcheck=False,
                dominant_verdict="no_data",
                confidence="low",
            )

        reviews: list[ClaimReview] = []
        for claim in claims:
            claim_text = claim.get("text", "")
            claimant = claim.get("claimant", "")

            for review in claim.get("claimReview", []):
                publisher = review.get("publisher", {})
                rating = review.get("textualRating", "")

                reviews.append(ClaimReview(
                    claim_text=claim_text,
                    claimant=claimant,
                    publisher_name=publisher.get("name", ""),
                    publisher_site=publisher.get("site", ""),
                    review_url=review.get("url", ""),
                    rating_text=rating,
                    language=review.get("languageCode", language),
                    review_date=review.get("reviewDate", ""),
                ))

        dominant, confidence = _determine_dominant_verdict(reviews)

        return FactCheckResult(
            query=query,
            total_reviews_found=len(reviews),
            reviews=reviews,
            has_existing_factcheck=True,
            dominant_verdict=dominant,
            confidence=confidence,
        )

    except requests.HTTPError as exc:
        logger.error("Fact Check API HTTP error: %s", exc)
        return FactCheckResult(query=query, error=f"API request failed: {exc}")
    except Exception as exc:
        logger.error("Fact Check API error: %s", exc)
        return FactCheckResult(query=query, error=f"Unexpected error: {exc}")


def check_multiple_claims(claims: list[str], api_key: str) -> list[FactCheckResult]:
    """
    Check a list of claims against the Google Fact Check database.
    Returns a list of FactCheckResults, one per claim.
    """
    results = []
    for claim in claims:
        result = search_fact_checks(claim, api_key)
        results.append(result)
    return results
