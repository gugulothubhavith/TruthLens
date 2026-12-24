"""
NVIDIA LLM Analyzer — claim extraction, tone analysis & final verdict
=====================================================================
The NVIDIA-only replacement for the old Gemini-based `ai_analyzer.py`.
All model calls go through `utils.nvidia_gateway` (NVIDIA NIM). Every function
has a pure-algorithmic fallback so the platform keeps working with NO API key
(graceful degradation — never a hard 500).

Pipeline stages served here:
  5. Claim Extraction & Categorization
  8. Deep Tone & Bias Analysis
  9. Final Multi-Dimensional Verdict Synthesis
"""

from __future__ import annotations

import re
import json
import logging
from typing import Optional
from dataclasses import dataclass, field

from utils import nvidia_gateway as nv
from utils import guardrails

logger = logging.getLogger("TruthLensAI.NvidiaLLM")


# ---------------------------------------------------------------------------
# Data Models  (kept identical to the previous ai_analyzer for compatibility)
# ---------------------------------------------------------------------------
@dataclass
class ClaimAnalysis:
    claim: str = ""
    category: str = ""
    verdict: str = ""
    confidence: float = 0.0
    explanation: str = ""
    evidence_for: list = field(default_factory=list)
    evidence_against: list = field(default_factory=list)
    verification_source: str = ""

    def to_dict(self) -> dict:
        return {
            "claim": self.claim,
            "category": self.category,
            "verdict": self.verdict,
            "confidence": round(self.confidence, 2),
            "explanation": self.explanation,
            "evidence_for": self.evidence_for,
            "evidence_against": self.evidence_against,
            "verification_source": self.verification_source,
        }


@dataclass
class ToneAnalysis:
    overall_tone: str = ""
    emotional_language_score: float = 0.0
    bias_direction: str = ""
    clickbait_score: float = 0.0
    writing_quality: str = ""
    propaganda_techniques: list = field(default_factory=list)
    manipulation_tactics: list = field(default_factory=list)
    missing_context: list = field(default_factory=list)
    logical_fallacies: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "overall_tone": self.overall_tone,
            "emotional_language_score": round(self.emotional_language_score, 2),
            "bias_direction": self.bias_direction,
            "clickbait_score": round(self.clickbait_score, 2),
            "writing_quality": self.writing_quality,
            "propaganda_techniques": self.propaganda_techniques,
            "manipulation_tactics": self.manipulation_tactics,
            "missing_context": self.missing_context,
            "logical_fallacies": self.logical_fallacies,
        }


@dataclass
class CredibilityBreakdown:
    source_trust_score: float = 0.0
    content_quality_score: float = 0.0
    claim_verification_score: float = 0.0
    tone_objectivity_score: float = 0.0

    def to_dict(self) -> dict:
        return {
            "source_trust_score": round(self.source_trust_score, 1),
            "content_quality_score": round(self.content_quality_score, 1),
            "claim_verification_score": round(self.claim_verification_score, 1),
            "tone_objectivity_score": round(self.tone_objectivity_score, 1),
        }


@dataclass
class FullAnalysisResult:
    success: bool = True
    credibility_score: float = 0.0
    credibility_label: str = ""
    credibility_breakdown: Optional[dict] = None
    summary: str = ""
    detailed_explanation: str = ""
    claims: list = field(default_factory=list)
    tone_analysis: Optional[dict] = None
    source_reliability: str = ""
    recommendation: str = ""
    media_literacy_tip: str = ""
    share_verdict: str = ""
    similar_debunked_articles: list = field(default_factory=list)
    error: str = ""

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "credibility_score": round(self.credibility_score, 1),
            "credibility_label": self.credibility_label,
            "credibility_breakdown": self.credibility_breakdown,
            "summary": self.summary,
            "detailed_explanation": self.detailed_explanation,
            "claims": [c.to_dict() if isinstance(c, ClaimAnalysis) else c for c in self.claims],
            "tone_analysis": self.tone_analysis,
            "source_reliability": self.source_reliability,
            "recommendation": self.recommendation,
            "media_literacy_tip": self.media_literacy_tip,
            "share_verdict": self.share_verdict,
            "similar_debunked_articles": self.similar_debunked_articles,
            "error": self.error,
        }


# ---------------------------------------------------------------------------
# Stage 5 — Claim Extraction
# ---------------------------------------------------------------------------
_CLAIM_EXTRACTION_PROMPT = """You are a world-class fact-checking analyst working for an international verification organization. Extract KEY FACTUAL CLAIMS from a news article and categorize each one.

RULES:
1. Extract ONLY factual claims that can be independently verified.
2. Categorize each as one of: "statistical", "quote", "event", "scientific", or "opinion_presented_as_fact".
3. Extract 3-7 of the MOST IMPORTANT and MOST VERIFIABLE claims.
4. Prioritize claims that, if false, would make the entire article misleading.
5. For "quote" claims, include who said it.

ARTICLE TEXT:
---
{article_text}
---

Return ONLY a JSON array. Each element has "claim" (string) and "category" (string). No other text."""


def extract_claims(article_text: str, api_key: Optional[str] = None) -> list[dict]:
    """Extract & categorize verifiable claims. `api_key` is accepted for
    backward-compat but ignored — the gateway reads NVIDIA_API_KEY from env."""
    article_text = guardrails.neutralize_untrusted(article_text)
    prompt = _CLAIM_EXTRACTION_PROMPT.format(article_text=article_text[:10000])
    data = nv.chat_json(
        [
            {"role": "system", "content": "You extract verifiable factual claims and return strict JSON."},
            {"role": "user", "content": prompt},
        ],
        model="GENERAL",
        temperature=0.1,
        max_tokens=1200,
    )
    if isinstance(data, list):
        logger.info("Extracted %d categorized claims (NVIDIA).", len(data))
        return data[:7]
    if isinstance(data, dict) and isinstance(data.get("claims"), list):
        return data["claims"][:7]

    # Fallback: heuristic sentence-based claim extraction (no LLM).
    return _extract_claims_algorithmic(article_text)


def _extract_claims_algorithmic(article_text: str) -> list[dict]:
    sentences = re.split(r"(?<=[.!?])\s+", article_text.strip())
    claims: list[dict] = []
    for s in sentences:
        s = s.strip()
        if not (40 <= len(s) <= 240):
            continue
        category = "statistical" if re.search(r"\d", s) else "event"
        if '"' in s or "said" in s.lower() or "according to" in s.lower():
            category = "quote"
        claims.append({"claim": s, "category": category})
        if len(claims) >= 5:
            break
    logger.info("Extracted %d claims (algorithmic fallback).", len(claims))
    return claims


# ---------------------------------------------------------------------------
# Stage 8 — Tone & Bias Analysis
# ---------------------------------------------------------------------------
_TONE_ANALYSIS_PROMPT = """You are a media literacy professor and propaganda detection expert. Perform a DEEP analysis of this article's writing style, bias, and manipulation tactics.

Evaluate ALL of these dimensions and return them as JSON keys:
1. overall_tone: "neutral" / "sensationalist" / "clickbait" / "biased" / "satirical" / "investigative" / "opinion_editorial" / "propaganda"
2. emotional_language_score: 0.0 (neutral) to 1.0 (extremely emotional)
3. bias_direction: "far-left" / "left" / "center-left" / "center" / "center-right" / "right" / "far-right" / "unclear"
4. clickbait_score: 0.0 to 1.0
5. writing_quality: "professional_journalism" / "editorial" / "amateur_blog" / "ai_generated" / "press_release" / "academic" / "tabloid"
6. propaganda_techniques: array of detected techniques (appeal to fear, bandwagon, false dilemma, ad hominem, loaded language, etc.)
7. manipulation_tactics: array (outrage bait, fear mongering, us vs them framing, false equivalence, etc.)
8. missing_context: array of 0-3 important missing context items
9. logical_fallacies: array of any logical fallacies found

ARTICLE TITLE: {title}

ARTICLE TEXT (first 5000 chars):
---
{article_text}
---

Return ONLY a valid JSON object with exactly these keys."""


def analyze_tone(article_text: str, title: str, api_key: Optional[str] = None) -> ToneAnalysis:
    """Deep tone, bias & manipulation analysis (NVIDIA, with neutral fallback)."""
    article_text = guardrails.neutralize_untrusted(article_text)
    prompt = _TONE_ANALYSIS_PROMPT.format(
        title=title or "Unknown",
        article_text=article_text[:5000],
    )
    data = nv.chat_json(
        [
            {"role": "system", "content": "You analyze media tone/bias and return strict JSON."},
            {"role": "user", "content": prompt},
        ],
        model="GENERAL",
        temperature=0.15,
        max_tokens=900,
    )
    if isinstance(data, dict):
        return ToneAnalysis(
            overall_tone=data.get("overall_tone", "unclear"),
            emotional_language_score=float(data.get("emotional_language_score", 0.5) or 0.0),
            bias_direction=data.get("bias_direction", "unclear"),
            clickbait_score=float(data.get("clickbait_score", 0.0) or 0.0),
            writing_quality=data.get("writing_quality", "mixed"),
            propaganda_techniques=data.get("propaganda_techniques", []) or [],
            manipulation_tactics=data.get("manipulation_tactics", []) or [],
            missing_context=data.get("missing_context", []) or [],
            logical_fallacies=data.get("logical_fallacies", []) or [],
        )

    logger.info("Tone analysis: using algorithmic fallback (no NVIDIA).")
    return ToneAnalysis(overall_tone="unclear", writing_quality="mixed", bias_direction="unclear")


# ---------------------------------------------------------------------------
# Stage 9 — Final Verdict Synthesis
# ---------------------------------------------------------------------------
_FINAL_VERDICT_PROMPT = """You are the chief fact-checking analyst for "TruthLens Forensics", an evidence-intelligence platform built for students. Your analysis must be THOROUGH, EVIDENCE-BASED, and EDUCATIONAL.

You have been provided with ALL available evidence:

=== ARTICLE INFO ===
Title: {title}
Source Domain: {source_domain}
Author: {author}
Text (first 4000 chars): {article_text}

=== SOURCE CREDIBILITY DATABASE ===
{source_credibility}

=== DOMAIN SECURITY ANALYSIS ===
{domain_analysis}

=== EXTRACTED CLAIMS ===
{claims_text}

=== FACT-CHECK DATABASE RESULTS ===
{fact_check_results}

=== LIVE WEB SEARCH EVIDENCE (multi-agent deep research) ===
{web_search_results}

=== AI TONE & BIAS ANALYSIS ===
{tone_analysis}

=== LINGUISTIC ANALYSIS (NLP) ===
{linguistic_analysis}

=== YOUR TASK ===
Synthesize ALL of the above into a final credibility assessment. Produce a JSON object with these exact keys:
{{
  "credibility_score": <0-100 integer>,
  "credibility_label": "<Highly Credible / Likely Credible / Questionable / Likely Fake / Fake / Satire>",
  "credibility_breakdown": {{
    "source_trust_score": <0-100>,
    "content_quality_score": <0-100>,
    "claim_verification_score": <0-100>,
    "tone_objectivity_score": <0-100>
  }},
  "summary": "<3-4 sentence summary FOR A STUDENT. Verdict first, then why, with specific evidence.>",
  "detailed_explanation": "<6-8 sentences citing which sources/fact-checkers support or contradict.>",
  "claims_analysis": [
    {{"claim": "...", "category": "...", "verdict": "<true/false/misleading/unverified/partially_true/out_of_context>", "confidence": <0.0-1.0>, "explanation": "...", "evidence_for": ["..."], "evidence_against": ["..."], "verification_source": "<fact_check_db/web_search/ai_reasoning/none>"}}
  ],
  "source_reliability": "<gold_standard/established/generally_reliable/mixed/unreliable/known_misinformation/satire/unknown>",
  "recommendation": "<specific actionable advice>",
  "media_literacy_tip": "<one educational tip>",
  "share_verdict": "<safe_to_share / share_with_context / do_not_share>",
  "similar_debunked_articles": ["<urls or descriptions if any>"]
}}

CRITICAL RULES:
- Be HONEST and EVIDENCE-BASED. Do not inflate or deflate scores without justification.
- If evidence is insufficient, say so.
- Return ONLY the JSON object. No markdown, no commentary."""


def generate_final_verdict(
    article_text: str,
    title: str,
    source_domain: str,
    author: str,
    claims: list,
    fact_check_results: list,
    web_search_results: list,
    tone_analysis: dict,
    source_credibility: dict,
    domain_analysis: dict,
    linguistic_analysis: dict,
    api_key: Optional[str] = None,
) -> FullAnalysisResult:
    """Synthesize all evidence into a final verdict (NVIDIA, with algorithmic fallback)."""
    article_text = guardrails.neutralize_untrusted(article_text)
    # ---- format evidence blocks ----
    if claims:
        parts = []
        for i, c in enumerate(claims, 1):
            ctext = c.get("claim", c) if isinstance(c, dict) else str(c)
            cat = c.get("category", "general") if isinstance(c, dict) else "general"
            parts.append(f"  {i}. [{cat}] {ctext}")
        claims_text = "\n".join(parts)
    else:
        claims_text = "  No specific claims could be extracted."

    fc_text = json.dumps(fact_check_results, indent=2)[:2500] if fact_check_results else "  No fact-check database results."
    ws_text = json.dumps(web_search_results, indent=2)[:3500] if web_search_results else "  No web search evidence."
    ws_text = guardrails.neutralize_untrusted(ws_text)
    src_text = json.dumps(source_credibility, indent=2) if source_credibility else "  Source not in credibility database."
    dom_text = json.dumps(domain_analysis, indent=2) if domain_analysis else "  Domain analysis not available."
    tone_text = json.dumps(tone_analysis, indent=2) if tone_analysis else "  Tone analysis not available."
    ling_text = json.dumps(linguistic_analysis, indent=2) if linguistic_analysis else "  Linguistic analysis not available."

    prompt = _FINAL_VERDICT_PROMPT.format(
        title=title or "Unknown",
        source_domain=source_domain or "Unknown",
        author=author or "Unknown",
        article_text=article_text[:4000],
        source_credibility=src_text,
        domain_analysis=dom_text,
        claims_text=claims_text,
        fact_check_results=fc_text,
        web_search_results=ws_text,
        tone_analysis=tone_text,
        linguistic_analysis=ling_text,
    )

    data = nv.chat_json(
        [
            {"role": "system", "content": "You are a rigorous, evidence-based fact-checking analyst. Return strict JSON only."},
            {"role": "user", "content": prompt},
        ],
        model="GENERAL",          # reliable structured JSON; switch to REASONER once a thinking-parser is added
        temperature=0.15,
        max_tokens=2200,
    )

    if isinstance(data, dict):
        claims_analysis = []
        for ca in data.get("claims_analysis", []) or []:
            claims_analysis.append(ClaimAnalysis(
                claim=ca.get("claim", ""),
                category=ca.get("category", "general"),
                verdict=ca.get("verdict", "unverified"),
                confidence=float(ca.get("confidence", 0.5) or 0.0),
                explanation=ca.get("explanation", ""),
                evidence_for=ca.get("evidence_for", []) or [],
                evidence_against=ca.get("evidence_against", []) or [],
                verification_source=ca.get("verification_source", "ai_reasoning"),
            ))
        bd = data.get("credibility_breakdown", {}) or {}
        breakdown = CredibilityBreakdown(
            source_trust_score=float(bd.get("source_trust_score", 50) or 50),
            content_quality_score=float(bd.get("content_quality_score", 50) or 50),
            claim_verification_score=float(bd.get("claim_verification_score", 50) or 50),
            tone_objectivity_score=float(bd.get("tone_objectivity_score", 50) or 50),
        )
        return FullAnalysisResult(
            success=True,
            credibility_score=float(data.get("credibility_score", 50) or 50),
            credibility_label=data.get("credibility_label", "Questionable"),
            credibility_breakdown=breakdown.to_dict(),
            summary=data.get("summary", ""),
            detailed_explanation=data.get("detailed_explanation", ""),
            claims=claims_analysis,
            tone_analysis=tone_analysis,
            source_reliability=data.get("source_reliability", "unknown"),
            recommendation=data.get("recommendation", ""),
            media_literacy_tip=data.get("media_literacy_tip", ""),
            share_verdict=data.get("share_verdict", "share_with_caution"),
            similar_debunked_articles=data.get("similar_debunked_articles", []) or [],
        )

    logger.info("Final verdict: using algorithmic fallback (no NVIDIA).")
    return _verdict_algorithmic(
        title, source_domain, claims, fact_check_results, web_search_results,
        tone_analysis, source_credibility, domain_analysis, linguistic_analysis,
    )


def _verdict_algorithmic(
    title, source_domain, claims, fact_check_results, web_search_results,
    tone_analysis, source_credibility, domain_analysis, linguistic_analysis,
) -> FullAnalysisResult:
    """Deterministic credibility estimate when no LLM is available."""
    score = 50.0

    # Source credibility DB (0-100).
    src_score = (source_credibility or {}).get("credibility_score")
    if isinstance(src_score, (int, float)):
        score = 0.45 * score + 0.55 * float(src_score)

    # Domain trust (0-1).
    trust = (domain_analysis or {}).get("overall_trust_score")
    if isinstance(trust, (int, float)):
        score += (float(trust) - 0.5) * 20.0

    # Linguistic red flags.
    ling = linguistic_analysis or {}
    clickbait = (ling.get("clickbait") or {}).get("clickbait_score")
    if isinstance(clickbait, (int, float)):
        score -= float(clickbait) * 15.0
    prop = (ling.get("propaganda") or {}).get("risk_level")
    if prop in ("high", "very_high"):
        score -= 10.0

    # Evidence stance from deep-research snippets.
    supports = contradicts = 0
    for ev in (web_search_results or []):
        snip = (ev.get("snippet") or "").upper()
        if "[SUPPORTS]" in snip:
            supports += 1
        elif "[CONTRADICTS]" in snip:
            contradicts += 1
    if supports or contradicts:
        ratio = (supports - contradicts) / max(supports + contradicts, 1)
        score += ratio * 18.0

    score = max(0.0, min(100.0, score))

    if score >= 80:
        label, share, rel = "Highly Credible", "safe_to_share", "established"
    elif score >= 65:
        label, share, rel = "Likely Credible", "share_with_context", "generally_reliable"
    elif score >= 45:
        label, share, rel = "Questionable", "share_with_context", "mixed"
    elif score >= 25:
        label, share, rel = "Likely Fake", "do_not_share", "unreliable"
    else:
        label, share, rel = "Fake", "do_not_share", "known_misinformation"

    breakdown = CredibilityBreakdown(
        source_trust_score=float(src_score) if isinstance(src_score, (int, float)) else score,
        content_quality_score=score,
        claim_verification_score=score,
        tone_objectivity_score=max(0.0, 100.0 - (float(clickbait) * 100.0 if isinstance(clickbait, (int, float)) else 40.0)),
    )

    claim_objs = []
    for c in (claims or [])[:5]:
        ctext = c.get("claim", c) if isinstance(c, dict) else str(c)
        cat = c.get("category", "general") if isinstance(c, dict) else "general"
        claim_objs.append(ClaimAnalysis(claim=ctext, category=cat, verdict="unverified",
                                        confidence=0.4, explanation="Evaluated without LLM (algorithmic mode).",
                                        verification_source="ai_reasoning"))

    return FullAnalysisResult(
        success=True,
        credibility_score=score,
        credibility_label=label,
        credibility_breakdown=breakdown.to_dict(),
        summary=(f"Algorithmic assessment: this content scores {score:.0f}/100 ({label}). "
                 f"Found {supports} supporting and {contradicts} contradicting sources in deep research."),
        detailed_explanation=("This verdict was computed without a language model (no NVIDIA_API_KEY set), "
                              "using source-credibility, domain-trust, linguistic and evidence signals. "
                              "Add NVIDIA_API_KEY for a richer, reasoned analysis."),
        claims=claim_objs,
        tone_analysis=tone_analysis,
        source_reliability=rel,
        recommendation=("Verify with additional authoritative sources before sharing."
                        if share != "safe_to_share" else "Appears reliable; still cross-check key claims."),
        media_literacy_tip="Check whether claims cite named, authoritative sources — vague attributions are a red flag.",
        share_verdict=share,
    )
