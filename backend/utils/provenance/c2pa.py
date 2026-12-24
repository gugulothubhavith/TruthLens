"""
C2PA / Content Credentials (plan §10)
=====================================
Provenance-first media authenticity. Detection works today (reuses the marker
scan in utils.forensics). Cryptographic C2PA manifest *signing/verification*
needs the c2pa SDK (c2pa-python / c2patool) — that hop is scaffolded.
"""

from __future__ import annotations

from typing import Dict, Any

from utils import forensics


def detect(image_bytes: bytes) -> Dict[str, Any]:
    """Detect C2PA Content Credentials + AI-generator markers in image bytes."""
    r = forensics.analyze_image_bytes(image_bytes)
    return {
        "has_content_credentials": r.get("has_content_credentials", False),
        "c2pa_signals": r.get("c2pa_signals", []),
        "ai_generator_signals": r.get("ai_generator_signals", []),
        "synthetic_likelihood": r.get("synthetic_likelihood"),
        "verdict": r.get("verdict"),
        "note": "Marker-based detection. Full C2PA manifest verification needs the c2pa SDK.",
    }


def c2pa_sdk_available() -> bool:
    try:
        import c2pa  # type: ignore  # noqa: F401
        return True
    except Exception:
        return False


def sign_verdict(verdict: Dict[str, Any]) -> Dict[str, Any]:
    """Scaffold: attach Content Credentials to a verdict artifact (needs the c2pa SDK)."""
    if not c2pa_sdk_available():
        return {"ok": False, "error": "c2pa SDK not installed (pip install c2pa-python). Signing scaffolded."}
    return {"ok": False, "error": "C2PA verdict signing scaffolded — wire the c2pa manifest builder for production."}
