"""
schema.org ClaimReview export (plan §10)
========================================
Emit each verdict as a standards-compliant ClaimReview JSON-LD object — the same
markup Google Fact Check Tools and the IFCN ecosystem consume — so TruthLens Forensics
verdicts are portable and machine-readable.
"""

from __future__ import annotations

from typing import Dict, Any, Optional

TOOL_NAME = "TruthLens Forensics"
TOOL_URL = "https://aitruthlens.app"


def _rating(score: Optional[float], label: str = "") -> Dict[str, Any]:
    """Map our 0-100 score (or label) → ClaimReview 1–5 rating + alternateName."""
    s = score if isinstance(score, (int, float)) else None
    lab = (label or "").strip().lower()

    if s is None:  # fall back to the label
        if any(k in lab for k in ("highly credible", "true")):
            s = 85
        elif any(k in lab for k in ("fake", "false")):
            s = 15
        elif "satire" in lab:
            s = 5
        else:
            s = 50

    if s >= 80:
        value, name = 5, "True"
    elif s >= 65:
        value, name = 4, "Mostly True"
    elif s >= 45:
        value, name = 3, "Mixture"
    elif s >= 25:
        value, name = 2, "Mostly False"
    else:
        value, name = 1, "False"
    if "satire" in lab:
        name = "Satire"
    return {"@type": "Rating", "ratingValue": value, "bestRating": 5, "worstRating": 1, "alternateName": name}


def to_claimreview(record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Build a ClaimReview JSON-LD from a verdict record. Accepts flexible keys:
      claim/title/claimReviewed, score/credibility_score/confidence,
      label/credibility_label/verdict, url/article_url, summary, date/analyzed_at, id.
    """
    claim = (record.get("claimReviewed") or record.get("claim")
             or record.get("title") or record.get("article_title") or "").strip()
    score = (record.get("score") if record.get("score") is not None
             else record.get("credibility_score", record.get("confidence")))
    label = (record.get("label") or record.get("credibility_label")
             or record.get("verdict") or "")
    url = record.get("url") or record.get("article_url") or ""
    date = record.get("date") or record.get("analyzed_at") or ""
    summary = record.get("summary") or record.get("verdict_summary") or ""

    cr: Dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "ClaimReview",
        "claimReviewed": claim or "(claim unavailable)",
        "author": {"@type": "Organization", "name": TOOL_NAME, "url": TOOL_URL},
        "reviewRating": _rating(score, str(label)),
    }
    if date:
        cr["datePublished"] = date
    if summary:
        cr["reviewBody"] = summary
    if record.get("id") or record.get("analysis_id"):
        cr["identifier"] = str(record.get("id") or record.get("analysis_id"))
    item: Dict[str, Any] = {"@type": "Claim"}
    if url:
        item["appearance"] = {"@type": "CreativeWork", "url": url}
    cr["itemReviewed"] = item
    return cr
