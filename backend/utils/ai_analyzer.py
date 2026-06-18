"""
Gemini AI Analyzer Engine — V2 (Highly Advanced)
===================================================
The core intelligence module using Google Gemini for world-class fake news detection.

V2 Features:
  - Claim extraction with categorization (statistical, quote, event, scientific)
  - Deep tone & bias analysis with propaganda technique identification
  - Cross-reference synthesis: combines fact-check DB + web search + linguistic + domain trust
  - Multi-dimensional credibility scoring (source trust, content quality, claim verification, tone)
  - Student-friendly educational explanations
  - Confidence calibration with evidence weighting
  - Media literacy tips in every response
"""

import json
import logging
from typing import Optional
from dataclasses import dataclass, field

import google.generativeai as genai

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------
@dataclass
class ClaimAnalysis:
    """Analysis result for a single claim."""
    claim: str = ""
    category: str = ""            # "statistical" / "quote" / "event" / "scientific" / "opinion_presented_as_fact"
    verdict: str = ""             # "true" / "false" / "misleading" / "unverified" / "partially_true" / "out_of_context"
    confidence: float = 0.0       # 0.0 – 1.0
    explanation: str = ""
    evidence_for: list = field(default_factory=list)
    evidence_against: list = field(default_factory=list)
    verification_source: str = "" # "fact_check_db" / "web_search" / "ai_reasoning" / "none"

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
    """Deep analysis of the article's writing style and bias indicators."""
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
    """Multi-dimensional credibility scoring."""
    source_trust_score: float = 0.0       # How reliable is the source? (0-100)
    content_quality_score: float = 0.0    # How well-written and structured? (0-100)
    claim_verification_score: float = 0.0 # How well do claims check out? (0-100)
    tone_objectivity_score: float = 0.0   # How neutral/objective is the writing? (0-100)

    def to_dict(self) -> dict:
        return {
            "source_trust_score": round(self.source_trust_score, 1),
            "content_quality_score": round(self.content_quality_score, 1),
            "claim_verification_score": round(self.claim_verification_score, 1),
            "tone_objectivity_score": round(self.tone_objectivity_score, 1),
        }


@dataclass
class FullAnalysisResult:
    """Complete analysis result returned to the frontend."""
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
    media_literacy_tip: str = ""        # Educational tip for students
    share_verdict: str = ""             # "safe_to_share" / "share_with_caution" / "do_not_share"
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
# Gemini Configuration
# ---------------------------------------------------------------------------
def _configure_gemini(api_key: str):
    genai.configure(api_key=api_key)


def _get_model(model_name: str = "gemini-1.5-flash"):
    return genai.GenerativeModel(
        model_name=model_name,
        generation_config=genai.GenerationConfig(
            temperature=0.15,
            top_p=0.8,
            top_k=40,
            max_output_tokens=8192,
        ),
    )


# ---------------------------------------------------------------------------
# Step 1: Advanced Claim Extraction
# ---------------------------------------------------------------------------
_CLAIM_EXTRACTION_PROMPT = """You are a world-class fact-checking analyst working for an international verification organization. Your task is to extract KEY FACTUAL CLAIMS from a news article and categorize each one.

RULES:
1. Extract ONLY factual claims that can be independently verified.
2. Categorize each claim as one of: "statistical" (numbers, data), "quote" (attributed statements), "event" (something that happened), "scientific" (research findings), or "opinion_presented_as_fact" (subjective view stated as truth).
3. Extract 3–7 of the MOST IMPORTANT and MOST VERIFIABLE claims.
4. Prioritize claims that, if false, would make the entire article misleading.
5. For "quote" claims, include who said it.
6. Ignore metadata, author info, and publication details.

ARTICLE TEXT:
---
{article_text}
---

Return a JSON array where each element has "claim" (string) and "category" (string):
[
  {{"claim": "The unemployment rate rose to 8.5% in March 2024", "category": "statistical"}},
  {{"claim": "Senator X said 'We will not back down on this issue'", "category": "quote"}},
  {{"claim": "A magnitude 6.2 earthquake struck the coast of Japan yesterday", "category": "event"}}
]

Return ONLY the JSON array."""


def extract_claims(article_text: str, api_key: str) -> list[dict]:
    """Extract and categorize key verifiable claims from the article."""
    _configure_gemini(api_key)
    model = _get_model()

    prompt = _CLAIM_EXTRACTION_PROMPT.format(article_text=article_text[:10000])

    try:
        response = model.generate_content(prompt)
        text = response.text.strip()

        if text.startswith("```"):
            text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

        claims = json.loads(text)
        if isinstance(claims, list):
            logger.info("Extracted %d categorized claims", len(claims))
            return claims[:7]
    except Exception as exc:
        logger.warning("Claim extraction failed: %s", exc)

    return []


# ---------------------------------------------------------------------------
# Step 2: Deep Tone & Bias Analysis
# ---------------------------------------------------------------------------
_TONE_ANALYSIS_PROMPT = """You are a media literacy professor and propaganda detection expert. Perform a DEEP analysis of this article's writing style, bias, and manipulation tactics.

Evaluate ALL of these dimensions:

1. **overall_tone**: "neutral" / "sensationalist" / "clickbait" / "biased" / "satirical" / "investigative" / "opinion_editorial" / "propaganda"
2. **emotional_language_score**: 0.0 (neutral) to 1.0 (extremely emotional). Scan for loaded words, exclamation marks, superlatives, fear-mongering, outrage bait.
3. **bias_direction**: "far-left" / "left" / "center-left" / "center" / "center-right" / "right" / "far-right" / "unclear"
4. **clickbait_score**: 0.0 to 1.0. Check for curiosity gaps, exaggeration, misleading framing, sensational headlines.
5. **writing_quality**: "professional_journalism" / "editorial" / "amateur_blog" / "ai_generated" / "press_release" / "academic" / "tabloid"
6. **propaganda_techniques**: List all detected propaganda techniques from this set: "appeal to fear", "appeal to authority", "bandwagon", "cherry picking", "false dilemma", "ad hominem", "loaded language", "straw man", "whataboutism", "appeal to emotion", "red herring", "slippery slope", "transfer", "glittering generalities", "plain folks", "testimonial"
7. **manipulation_tactics**: List any manipulation tactics: "outrage bait", "fear mongering", "us vs them framing", "dehumanization", "false equivalence", "gish gallop", "moving goalposts", "sealioning"
8. **missing_context**: What important context is MISSING from this article that would change the reader's interpretation? List 0-3 items.
9. **logical_fallacies**: List any logical fallacies found.

ARTICLE TITLE: {title}

ARTICLE TEXT (first 5000 chars):
---
{article_text}
---

Return ONLY a valid JSON object with exactly these keys. No other text."""


def analyze_tone(article_text: str, title: str, api_key: str) -> ToneAnalysis:
    """Deep tone, bias, and manipulation analysis using Gemini."""
    _configure_gemini(api_key)
    model = _get_model()

    prompt = _TONE_ANALYSIS_PROMPT.format(
        title=title or "Unknown",
        article_text=article_text[:5000],
    )

    try:
        response = model.generate_content(prompt)
        text = response.text.strip()

        if text.startswith("```"):
            text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

        data = json.loads(text)
        return ToneAnalysis(
            overall_tone=data.get("overall_tone", "unclear"),
            emotional_language_score=float(data.get("emotional_language_score", 0.5)),
            bias_direction=data.get("bias_direction", "unclear"),
            clickbait_score=float(data.get("clickbait_score", 0.0)),
            writing_quality=data.get("writing_quality", "mixed"),
            propaganda_techniques=data.get("propaganda_techniques", []),
            manipulation_tactics=data.get("manipulation_tactics", []),
            missing_context=data.get("missing_context", []),
            logical_fallacies=data.get("logical_fallacies", []),
        )
    except Exception as exc:
        logger.warning("Tone analysis failed: %s", exc)
        return ToneAnalysis(overall_tone="analysis_failed")


# ---------------------------------------------------------------------------
# Step 3: Final Verdict Synthesis (Multi-Dimensional)
# ---------------------------------------------------------------------------
_FINAL_VERDICT_PROMPT = """You are the chief fact-checking analyst for "TruthLens AI", a world-renowned AI-powered misinformation detection platform built for students. Your analysis must be THOROUGH, EVIDENCE-BASED, and EDUCATIONAL.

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

=== GOOGLE FACT CHECK DATABASE RESULTS ===
{fact_check_results}

=== LIVE WEB SEARCH EVIDENCE (Tavily) ===
{web_search_results}

=== AI TONE & BIAS ANALYSIS ===
{tone_analysis}

=== LINGUISTIC ANALYSIS (NLP) ===
{linguistic_analysis}

=== YOUR TASK ===
Synthesize ALL of the above evidence into a final, comprehensive credibility assessment. You MUST produce a JSON response with these exact keys:

{{
  "credibility_score": <0-100 integer. 90-100 = gold standard journalism. 70-89 = generally reliable. 50-69 = questionable, needs verification. 25-49 = likely misleading/fake. 0-24 = confirmed misinformation or satire>,
  "credibility_label": "<Highly Credible / Likely Credible / Questionable / Likely Fake / Fake / Satire>",
  "credibility_breakdown": {{
    "source_trust_score": <0-100. Based on source credibility DB + domain analysis>,
    "content_quality_score": <0-100. Based on writing quality, readability, structure>,
    "claim_verification_score": <0-100. Based on how well claims checked out against fact-check DB and web search>,
    "tone_objectivity_score": <0-100. Based on tone analysis – penalize propaganda, emotional language, clickbait>
  }},
  "summary": "<3-4 sentence summary written FOR A STUDENT. Use simple, clear language. State the verdict upfront, then explain WHY with specific evidence. Be direct.>",
  "detailed_explanation": "<6-8 sentence detailed explanation. Cover: (1) source reliability, (2) claim verification results, (3) tone/bias red flags, (4) what evidence supports/contradicts the article. Be specific – cite which fact-checkers, which web sources.>",
  "claims_analysis": [
    {{
      "claim": "<the claim text>",
      "category": "<statistical / quote / event / scientific / opinion_presented_as_fact>",
      "verdict": "<true / false / misleading / unverified / partially_true / out_of_context>",
      "confidence": <0.0-1.0>,
      "explanation": "<2-3 sentence reasoning with specific evidence>",
      "evidence_for": ["<source or fact that supports this claim>"],
      "evidence_against": ["<source or fact that contradicts this claim>"],
      "verification_source": "<fact_check_db / web_search / ai_reasoning / none>"
    }}
  ],
  "source_reliability": "<gold_standard / established / generally_reliable / mixed / unreliable / known_misinformation / satire / unknown>",
  "recommendation": "<Specific actionable advice. E.g., 'This article from Reuters is reliable and can be cited in academic work.' or 'DO NOT share this article. The claims have been debunked by Snopes and PolitiFact. Instead, read the AP News coverage of this topic.'>",
  "media_literacy_tip": "<One educational tip for the student. E.g., 'Always check if an article cites named sources. Phrases like \"experts say\" without naming anyone are a red flag.' or 'Look for the article date – old news recycled as current events is a common misinformation tactic.'>",
  "share_verdict": "<safe_to_share / share_with_context / do_not_share>",
  "similar_debunked_articles": ["<If any similar debunked claims were found in the fact-check DB, list the URLs or descriptions here>"]
}}

CRITICAL RULES:
- Be HONEST and EVIDENCE-BASED. Do not inflate or deflate scores without justification.
- If evidence is insufficient, say so. Don't guess.
- The student's education depends on your accuracy.
- Return ONLY the JSON object. No markdown, no commentary."""


def generate_final_verdict(
    article_text: str,
    title: str,
    source_domain: str,
    author: str,
    claims: list[dict],
    fact_check_results: list[dict],
    web_search_results: list[dict],
    tone_analysis: dict,
    source_credibility: dict,
    domain_analysis: dict,
    linguistic_analysis: dict,
    api_key: str,
) -> FullAnalysisResult:
    """
    Synthesize ALL evidence into a final multi-dimensional credibility verdict.
    """
    _configure_gemini(api_key)
    model = _get_model("gemini-1.5-flash")

    # Format claims
    if claims:
        claims_parts = []
        for i, c in enumerate(claims, 1):
            claim_text = c.get("claim", c) if isinstance(c, dict) else str(c)
            category = c.get("category", "general") if isinstance(c, dict) else "general"
            claims_parts.append(f"  {i}. [{category}] {claim_text}")
        claims_text = "\n".join(claims_parts)
    else:
        claims_text = "  No specific claims could be extracted."

    # Format fact-check results
    fc_parts = []
    for fc in fact_check_results:
        if fc.get("has_existing_factcheck"):
            fc_parts.append(f"  Query: '{fc.get('query', '')}'")
            fc_parts.append(f"  Dominant Verdict: {fc.get('dominant_verdict', 'unknown')} (Confidence: {fc.get('confidence', 'low')})")
            for review in fc.get("reviews", [])[:3]:
                fc_parts.append(f"    - {review.get('publisher_name', 'Unknown')}: \"{review.get('rating_text', 'N/A')}\" ({review.get('review_url', '')})")
            fc_parts.append("")
        else:
            fc_parts.append(f"  Query: '{fc.get('query', '')}' — No existing fact-checks found.")
    fact_check_text = "\n".join(fc_parts) if fc_parts else "  No fact-check database results available."

    # Format web search results
    ws_parts = []
    for ws in web_search_results:
        if ws.get("answer"):
            ws_parts.append(f"  Query: '{ws.get('query', '')}'")
            ws_parts.append(f"  AI Answer: {ws.get('answer', '')}")
            for src in ws.get("sources", [])[:2]:
                ws_parts.append(f"    - {src.get('title', '')} ({src.get('domain', '')}): {src.get('content', '')[:200]}")
            ws_parts.append("")
        elif ws.get("error"):
            ws_parts.append(f"  Query: '{ws.get('query', '')}' — Error: {ws.get('error')}")
    web_search_text = "\n".join(ws_parts) if ws_parts else "  No web search results available."

    # Format source credibility
    src_cred_text = json.dumps(source_credibility, indent=2) if source_credibility else "  Source not found in credibility database."

    # Format domain analysis
    domain_text = json.dumps(domain_analysis, indent=2) if domain_analysis else "  Domain analysis not available."

    # Format tone
    tone_text = json.dumps(tone_analysis, indent=2) if tone_analysis else "  Tone analysis not available."

    # Format linguistic
    ling_text = json.dumps(linguistic_analysis, indent=2) if linguistic_analysis else "  Linguistic analysis not available."

    prompt = _FINAL_VERDICT_PROMPT.format(
        title=title or "Unknown",
        source_domain=source_domain or "Unknown",
        author=author or "Unknown",
        article_text=article_text[:4000],
        source_credibility=src_cred_text,
        domain_analysis=domain_text,
        claims_text=claims_text,
        fact_check_results=fact_check_text,
        web_search_results=web_search_text,
        tone_analysis=tone_text,
        linguistic_analysis=ling_text,
    )

    try:
        response = model.generate_content(prompt)
        text = response.text.strip()

        if text.startswith("```"):
            text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

        data = json.loads(text)

        # Parse claims analysis
        claims_analysis = []
        for ca in data.get("claims_analysis", []):
            claims_analysis.append(ClaimAnalysis(
                claim=ca.get("claim", ""),
                category=ca.get("category", "general"),
                verdict=ca.get("verdict", "unverified"),
                confidence=float(ca.get("confidence", 0.5)),
                explanation=ca.get("explanation", ""),
                evidence_for=ca.get("evidence_for", []),
                evidence_against=ca.get("evidence_against", []),
                verification_source=ca.get("verification_source", "ai_reasoning"),
            ))

        # Parse credibility breakdown
        breakdown_data = data.get("credibility_breakdown", {})
        breakdown = CredibilityBreakdown(
            source_trust_score=float(breakdown_data.get("source_trust_score", 50)),
            content_quality_score=float(breakdown_data.get("content_quality_score", 50)),
            claim_verification_score=float(breakdown_data.get("claim_verification_score", 50)),
            tone_objectivity_score=float(breakdown_data.get("tone_objectivity_score", 50)),
        )

        return FullAnalysisResult(
            success=True,
            credibility_score=float(data.get("credibility_score", 50)),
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
            similar_debunked_articles=data.get("similar_debunked_articles", []),
        )

    except Exception as exc:
        logger.error("Final verdict generation failed: %s", exc)
        return FullAnalysisResult(
            success=False,
            error=f"AI analysis failed: {str(exc)}. Please try again.",
        )
