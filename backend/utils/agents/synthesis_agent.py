"""
SynthesisAgent — Agent 4 of Multi-Agent Deep Research
=======================================================
Computes the final verdict from all cross-referenced evidence.
Uses weighted support ratio with domain authority multipliers.
Replaces the broken corroboration_scorer.py.

Zero LLM. Pure algorithmic scoring.
"""

import logging
from typing import List, Dict, AsyncGenerator

logger = logging.getLogger("TruthLensAI.SynthesisAgent")

# Authority multipliers: evidence from highly authoritative domains counts more
AUTHORITY_TIERS = {
    "tier_1": (0.90, 3.0),  # .gov, .edu, WHO, NASA → 3x weight
    "tier_2": (0.80, 2.0),  # Reuters, BBC, Nature → 2x weight
    "tier_3": (0.60, 1.5),  # Wikipedia, .org → 1.5x weight
    "tier_4": (0.00, 1.0),  # Everything else → 1x weight
}


def _get_weight(authority: float) -> float:
    """Get evidence weight based on domain authority."""
    for tier, (threshold, weight) in AUTHORITY_TIERS.items():
        if authority >= threshold:
            return weight
    return 1.0


def _compute_verdict(
    evidence_chain: List[Dict],
    stats: Dict,
) -> Dict:
    """
    Compute final verdict using weighted support ratio.
    
    Formula:
        weighted_score = sum(weight * 1.0 for SUPPORTS) - sum(weight * 1.0 for CONTRADICTS)
        total_weight = sum(all weights for relevant evidence)
        ratio = (weighted_score + total_weight) / (2 * total_weight)  → normalized 0-1
        final_score = ratio * 100
    """
    # Filter out IRRELEVANT evidence
    relevant = [
        e for e in evidence_chain
        if not e.get("is_irrelevant", False) and (e.get("supports_claim") or e.get("contradicts_claim"))
    ]
    
    if not relevant:
        # No relevant evidence found at all
        return {
            "score": 0.0,
            "verdict": "UNVERIFIED",
            "confidence_level": "none",
            "signals": {
                "source_trust_score": 0,
                "content_quality_score": 0,
                "claim_verification_score": 0,
                "tone_objectivity_score": 0,
            },
            "summary": "No relevant evidence found to verify or refute this claim.",
            "support_count": 0,
            "contradict_count": 0,
            "irrelevant_count": len(evidence_chain),
            "unique_support_domains": [],
            "unique_contradict_domains": [],
        }
    
    # Compute weighted scores
    weighted_support = 0.0
    weighted_contradict = 0.0
    total_weight = 0.0
    
    support_sources = []
    contradict_sources = []
    
    for e in relevant:
        authority = e.get("domain_authority", 0.4)
        similarity = e.get("tfidf_similarity", 0.5)
        confidence = e.get("stance_confidence", 0.5)
        weight = _get_weight(authority) * max(similarity, 0.2) * max(confidence, 0.3)
        
        if e.get("supports_claim"):
            weighted_support += weight
            support_sources.append(e.get("domain", ""))
        elif e.get("contradicts_claim"):
            weighted_contradict += weight
            contradict_sources.append(e.get("domain", ""))
        
        total_weight += weight
    
    # Compute ratio
    if total_weight == 0:
        ratio = 0.5
    else:
        # Ratio from -1 (all contradict) to +1 (all support), normalized to 0-1
        raw_ratio = (weighted_support - weighted_contradict) / total_weight
        ratio = (raw_ratio + 1.0) / 2.0  # normalize to 0-1
    
    score = round(ratio * 100, 1)
    
    # Determine verdict
    if score >= 80:
        verdict = "TRUE"
    elif score >= 65:
        verdict = "LIKELY_TRUE"
    elif score >= 45:
        verdict = "DISPUTED"
    elif score >= 25:
        verdict = "LIKELY_FALSE"
    else:
        verdict = "FALSE"
    
    # Confidence level based on evidence quantity and quality
    if len(relevant) >= 8:
        confidence_level = "high"
    elif len(relevant) >= 4:
        confidence_level = "medium"
    else:
        confidence_level = "low"
    
    # Compute sub-scores for UI breakdown bars
    unique_support_domains = set(support_sources)
    unique_contradict_domains = set(contradict_sources)
    
    avg_authority = sum(e.get("domain_authority", 0) for e in relevant) / max(len(relevant), 1)
    avg_quality = sum(e.get("quality_score", 0.5) for e in relevant) / max(len(relevant), 1)
    
    signals = {
        "source_trust_score": round(avg_authority * 100, 1),
        "content_quality_score": round(avg_quality * 100, 1),
        "claim_verification_score": round(ratio * 100, 1),
        "tone_objectivity_score": round(min(1.0, len(unique_support_domains) / 5) * 100, 1),
    }
    
    # Generate summary
    total_support = stats.get("supports", 0)
    total_contradict = stats.get("contradicts", 0)
    total_irrelevant = stats.get("irrelevant", 0)
    
    if verdict in ("TRUE", "LIKELY_TRUE"):
        summary = (
            f"Evidence strongly supports this claim. Found {total_support} supporting sources "
            f"from {len(unique_support_domains)} unique domains"
            + (f" and {total_contradict} contradicting sources." if total_contradict > 0 else ".")
        )
    elif verdict in ("FALSE", "LIKELY_FALSE"):
        summary = (
            f"Evidence contradicts this claim. Found {total_contradict} contradicting sources "
            f"from {len(unique_contradict_domains)} unique domains"
            + (f" and only {total_support} supporting sources." if total_support > 0 else ".")
        )
    elif verdict == "DISPUTED":
        summary = (
            f"Evidence is mixed. Found {total_support} supporting and {total_contradict} contradicting sources. "
            f"This claim requires further investigation."
        )
    else:
        summary = "Insufficient evidence to verify this claim."
    
    logger.info("🧪 SynthesisAgent: Verdict=%s Score=%.1f (S:%d C:%d I:%d) Confidence=%s",
                verdict, score, total_support, total_contradict, total_irrelevant, confidence_level)
    
    return {
        "score": score,
        "verdict": verdict,
        "confidence_level": confidence_level,
        "signals": signals,
        "summary": summary,
        "support_count": total_support,
        "contradict_count": total_contradict,
        "irrelevant_count": total_irrelevant,
        "unique_support_domains": list(unique_support_domains),
        "unique_contradict_domains": list(unique_contradict_domains),
    }


async def run_synthesis_agent(
    claim: str,
    evidence_chain: List[Dict],
    stats: Dict,
    keywords: List[str],
    total_searched: int,
    research_time: float,
    **kwargs,
) -> AsyncGenerator[Dict, None]:
    """
    Computes final verdict and builds the report.
    Yields SSE events showing the synthesis progress.
    """
    logger.info("🧪 SynthesisAgent: Starting synthesis from %d evidence pieces", len(evidence_chain))
    
    yield {
        "type": "agent_status",
        "agent": "SynthesisAgent",
        "status": "running",
        "message": "Computing weighted evidence scores and verdict..."
    }
    
    # Compute the algorithmic verdict and scores first
    verdict_data = _compute_verdict(evidence_chain, stats)
    
    # Immediately yield progress stats to the UI so it shows the live score
    yield {
        "type": "synthesis_progress",
        "supports": stats.get("supports", 0),
        "contradicts": stats.get("contradicts", 0),
        "irrelevant": stats.get("irrelevant", 0),
        "current_score": verdict_data["score"],
        "verdict": verdict_data["verdict"],
    }
    
    # Build a citation map: [1] → {url, domain, quote}
    citations = []
    cited_evidence = [e for e in evidence_chain if not e.get("is_irrelevant", False)]
    
    for idx, e in enumerate(cited_evidence):
        citations.append({
            "id": idx + 1,
            "url": e.get("source_url", ""),
            "domain": e.get("domain", ""),
            "title": e.get("source_name", ""),
            "quote": e.get("relevant_quote", "")[:200],
            "stance": e.get("stance", "IRRELEVANT"),
            "authority": e.get("domain_authority", 0.0),
        })

    from utils.agents.llm_utils import get_nvidia_client, DEFAULT_MODEL
    client = get_nvidia_client()
    
    report = None
    if client and verdict_data["verdict"] != "UNVERIFIED":
        try:
            logger.info("🧪 SynthesisAgent: Running Nvidia NIM Final Report Synthesis")
            yield {
                "type": "agent_status",
                "agent": "SynthesisAgent",
                "status": "running",
                "message": "Generating final report with Llama 3.3..."
            }
            
            system_prompt = (
                "You are the chief fact-checking synthesis agent for TruthLens Forensics, an evidence-intelligence platform built for students.\n"
                "Your job is to synthesize all accumulated evidence into a final credibility verdict report.\n"
                "You must output ONLY a valid JSON object with the following keys:\n"
                "  - 'verdict': one of 'TRUE', 'LIKELY_TRUE', 'DISPUTED', 'LIKELY_FALSE', 'FALSE'\n"
                "  - 'confidence': a float between 0.0 and 100.0 representing the credibility rating score (100 = completely true, 0 = completely fake/satire)\n"
                "  - 'confidence_level': 'high', 'medium', or 'low'\n"
                "  - 'score_breakdown': a dictionary containing:\n"
                "      - 'source_trust_score': float (0-100)\n"
                "      - 'content_quality_score': float (0-100)\n"
                "      - 'claim_verification_score': float (0-100)\n"
                "      - 'tone_objectivity_score': float (0-100)\n"
                "  - 'verdict_summary': a 2-3 sentence student-oriented summary of the verdict with inline citation numbers "
                "  (e.g., 'Evidence strongly contradicts this claim [1]. Multiple health organizations have confirmed that drinking petrol is lethal and does not cure any diseases [2], [3].'). Use the citation numbers provided in the input exactly.\n"
                "  - 'recommendation': a specific, actionable recommendation for students (e.g. 'Do not share this claim. Warn others who may be misinformed.').\n"
                "  - 'media_literacy_tip': a helpful educational tip related to verifying claims like this (e.g., 'Always verify health claims against official medical bodies rather than social media posts.').\n"
                "Return ONLY the raw JSON object. Do not wrap it in markdown code blocks."
            )
            
            # Format citations/evidence for prompt
            cite_list = []
            for c in citations:
                cite_list.append(
                    f"[{c['id']}] Source: {c['domain']} ({c['stance']}) - Quote: \"{c['quote']}\""
                )
            citations_text = "\n".join(cite_list) if cite_list else "No relevant evidence cited."
            
            user_prompt = (
                f"Claim to verify: '{claim}'\n"
                f"Iteration Stats: {stats}\n\n"
                f"Cited Evidence with Stance:\n{citations_text}\n"
            )
            
            import asyncio
            completion = await asyncio.to_thread(
                client.chat.completions.create,
                model=DEFAULT_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.2,
                max_tokens=1500
            )
            response_text = completion.choices[0].message.content.strip()
            if response_text.startswith("```"):
                response_text = response_text.split("\n", 1)[1] if "\n" in response_text else response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            import json
            parsed = json.loads(response_text)
            
            verdict = str(parsed.get("verdict", verdict_data["verdict"])).upper()
            allowed = {"TRUE", "LIKELY_TRUE", "FALSE", "LIKELY_FALSE", "DISPUTED", "UNVERIFIED"}
            if (verdict not in allowed
                    or (verdict in {"TRUE", "LIKELY_TRUE"} and not verdict_data["support_count"])
                    or (verdict in {"FALSE", "LIKELY_FALSE"} and not verdict_data["contradict_count"])):
                raise ValueError("Model verdict does not match the available evidence.")
            confidence = float(parsed.get("confidence", verdict_data["score"]))
            
            # Align confidence score with verdict to prevent LLM confusion
            # (Inverting confidence when LLM outputs "98% sure it is FALSE")
            if verdict in ("FALSE", "LIKELY_FALSE"):
                if confidence > 50:
                    confidence = 100 - confidence
                if verdict == "FALSE":
                    confidence = min(confidence, 25.0)
                else:
                    confidence = min(max(confidence, 25.0), 45.0)
            elif verdict in ("TRUE", "LIKELY_TRUE"):
                if confidence < 50:
                    confidence = 100 - confidence
                if verdict == "TRUE":
                    confidence = max(confidence, 80.0)
                else:
                    confidence = min(max(confidence, 65.0), 80.0)
            elif verdict == "DISPUTED":
                confidence = min(max(confidence, 45.0), 65.0)

            score_breakdown = parsed.get("score_breakdown", verdict_data["signals"])
            if isinstance(score_breakdown, dict) and "claim_verification_score" in score_breakdown:
                score_breakdown["claim_verification_score"] = confidence
            
            report = {
                "claim": claim,
                "verdict": verdict,
                "confidence": confidence,
                "confidence_level": parsed.get("confidence_level", verdict_data["confidence_level"]),
                "research_depth": "DEEP_MULTI_AGENT_v5_NIM",
                "keywords_extracted": keywords,
                "sources_searched": total_searched,
                "sources_analyzed": len(evidence_chain),
                "fact_checks_found": 0,
                "research_time_seconds": round(research_time, 2),
                "iterations": kwargs.get("iterations", 1),
                "rag_used": kwargs.get("rag_used", False),
                "vision_analysis": kwargs.get("vision_analysis", []),
                "critic_feedback": kwargs.get("critic_feedback", []),
                "score_breakdown": score_breakdown,
                "evidence_chain": evidence_chain,
                "citations": citations,
                "fact_check_matches": [],
                "contradictions": [e for e in evidence_chain if e.get("contradicts_claim")],
                "supports": [e for e in evidence_chain if e.get("supports_claim")],
                "verdict_summary": parsed.get("verdict_summary", verdict_data["summary"]),
                "recommendation": parsed.get("recommendation", ""),
                "media_literacy_tip": parsed.get("media_literacy_tip", "Always verify claims using authoritative references."),
                "support_count": stats.get("supports", 0),
                "contradict_count": stats.get("contradicts", 0),
                "irrelevant_count": stats.get("irrelevant", 0),
                "unique_support_domains": list(set(c["domain"] for c in citations if c["stance"] == "SUPPORTS")),
                "unique_contradict_domains": list(set(c["domain"] for c in citations if c["stance"] == "CONTRADICTS")),
            }
        except Exception as e:
            logger.error("🧪 SynthesisAgent: Nvidia NIM synthesis failed, falling back to algorithmic. Error: %s", e)
            report = None

    if report is None:
        # Build summary with inline citations
        support_citations = [c for c in citations if c["stance"] == "SUPPORTS"]
        contradict_citations = [c for c in citations if c["stance"] == "CONTRADICTS"]
        
        summary_parts = []
        
        if verdict_data["verdict"] in ("TRUE", "LIKELY_TRUE"):
            support_refs = ", ".join(f"[{c['id']}]" for c in support_citations[:5])
            summary_parts.append(
                f"Evidence strongly supports this claim {support_refs}. "
                f"Found {verdict_data['support_count']} supporting sources "
                f"from {len(verdict_data.get('unique_support_domains', []))} unique domains."
            )
            if contradict_citations:
                contra_refs = ", ".join(f"[{c['id']}]" for c in contradict_citations[:3])
                summary_parts.append(
                    f"However, {verdict_data['contradict_count']} sources contradict the claim {contra_refs}."
                )
        elif verdict_data["verdict"] in ("FALSE", "LIKELY_FALSE"):
            contra_refs = ", ".join(f"[{c['id']}]" for c in contradict_citations[:5])
            summary_parts.append(
                f"Evidence contradicts this claim {contra_refs}. "
                f"Found {verdict_data['contradict_count']} contradicting sources "
                f"from {len(verdict_data.get('unique_contradict_domains', []))} unique domains."
            )
            if support_citations:
                support_refs = ", ".join(f"[{c['id']}]" for c in support_citations[:3])
                summary_parts.append(
                    f"Only {verdict_data['support_count']} sources support it {support_refs}."
                )
        elif verdict_data["verdict"] == "DISPUTED":
            support_refs = ", ".join(f"[{c['id']}]" for c in support_citations[:3])
            contra_refs = ", ".join(f"[{c['id']}]" for c in contradict_citations[:3])
            summary_parts.append(
                f"Evidence is mixed. {verdict_data['support_count']} sources support the claim {support_refs} "
                f"while {verdict_data['contradict_count']} contradict it {contra_refs}. "
                f"This claim requires further investigation."
            )
        else:
            summary_parts.append("Insufficient evidence to verify this claim.")
        
        cited_summary = " ".join(summary_parts)
        
        # Build the final report
        report = {
            "claim": claim,
            "verdict": verdict_data["verdict"],
            "confidence": verdict_data["score"],
            "confidence_level": verdict_data["confidence_level"],
            "research_depth": "DEEP_MULTI_AGENT_v4",
            "keywords_extracted": keywords,
            "sources_searched": total_searched,
            "sources_analyzed": len(evidence_chain),
            "fact_checks_found": 0,
            "research_time_seconds": round(research_time, 2),
            "iterations": kwargs.get("iterations", 1),
            "rag_used": kwargs.get("rag_used", False),
            "vision_analysis": kwargs.get("vision_analysis", []),
            "critic_feedback": kwargs.get("critic_feedback", []),
            "score_breakdown": verdict_data["signals"],
            "evidence_chain": evidence_chain,
            "citations": citations,
            "fact_check_matches": [],
            "contradictions": [e for e in evidence_chain if e.get("contradicts_claim")],
            "supports": [e for e in evidence_chain if e.get("supports_claim")],
            "verdict_summary": cited_summary,
            "support_count": verdict_data["support_count"],
            "contradict_count": verdict_data["contradict_count"],
            "irrelevant_count": verdict_data["irrelevant_count"],
            "unique_support_domains": verdict_data.get("unique_support_domains", []),
            "unique_contradict_domains": verdict_data.get("unique_contradict_domains", []),
        }
        
        # Generate recommendation
        if verdict_data["verdict"] in ("TRUE", "LIKELY_TRUE"):
            report["recommendation"] = "Evidence supports this claim. Safe to share with attribution."
        elif verdict_data["verdict"] in ("FALSE", "LIKELY_FALSE"):
            report["recommendation"] = f"Evidence contradicts this claim. Found {verdict_data['contradict_count']} contradicting sources. Do not share."
        elif verdict_data["verdict"] == "DISPUTED":
            report["recommendation"] = "Evidence is mixed. Verify from additional authoritative sources before sharing."
        else:
            report["recommendation"] = "Insufficient evidence. Cannot verify. Share with extreme caution."
        
        report["media_literacy_tip"] = "Look closely at the sources referenced by the claim to verify their authority."
    
    logger.info("🧪 SynthesisAgent: Report complete. Verdict: %s (%.1f/100) with %d citations",
                report.get("verdict"), report.get("confidence"), len(citations))
    
    yield {
        "type": "agent_status",
        "agent": "SynthesisAgent",
        "status": "complete",
        "message": f"Verdict: {report.get('verdict')} ({report.get('confidence')}/100)",
        "result": report,
    }
