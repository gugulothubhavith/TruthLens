"""
CriticAgent — Agent 5 of Multi-Agent Deep Research (NEW)
==========================================================
The "brain" of the iterative loop. Evaluates whether the current
evidence is sufficient to make a confident verdict, or whether
the system needs to loop back and research more.

Performs 4 checks:
  1. Coverage Check — enough total sources?
  2. Balance Check — evidence from both sides?
  3. Authority Check — any high-authority sources?
  4. Gap Detection — what sub-questions remain?

Zero LLM. Pure algorithmic evaluation.
"""

import re
import logging
from typing import List, Dict, Tuple

logger = logging.getLogger("TruthLensAI.CriticAgent")

# Minimum thresholds for "good enough" research
MIN_RELEVANT_SOURCES = 5
MIN_HIGH_AUTHORITY_SOURCES = 2
HIGH_AUTHORITY_THRESHOLD = 0.80
MIN_CONFIDENCE_TO_STOP = 0.40  # If weighted ratio is very clear, stop early


def _coverage_check(evidence_chain: List[Dict], stats: Dict) -> Tuple[bool, str]:
    """Check if we have enough sources to be confident."""
    relevant = [e for e in evidence_chain if not e.get("is_irrelevant", False)]
    total_relevant = len(relevant)
    
    if total_relevant >= MIN_RELEVANT_SOURCES:
        return True, f"Coverage OK: {total_relevant} relevant sources found"
    
    gap = MIN_RELEVANT_SOURCES - total_relevant
    return False, f"Coverage GAP: Only {total_relevant} relevant sources. Need {gap} more."


def _balance_check(stats: Dict) -> Tuple[bool, str]:
    """Check if evidence is balanced (not completely one-sided)."""
    supports = stats.get("supports", 0)
    contradicts = stats.get("contradicts", 0)
    
    # If we have both supporting AND contradicting evidence, we have balance
    if supports > 0 and contradicts > 0:
        return True, f"Balance OK: {supports} support vs {contradicts} contradict"
    
    # If we only have one side, the evidence is one-sided
    if supports > 0 and contradicts == 0:
        return False, f"Balance GAP: {supports} supporting sources but 0 contradicting. Need counter-evidence."
    
    if contradicts > 0 and supports == 0:
        return False, f"Balance GAP: {contradicts} contradicting sources but 0 supporting. Need supporting evidence."
    
    return False, "Balance GAP: No relevant evidence found at all."


def _authority_check(evidence_chain: List[Dict]) -> Tuple[bool, str]:
    """Check if we have at least one high-authority source."""
    relevant = [e for e in evidence_chain if not e.get("is_irrelevant", False)]
    
    high_authority = [
        e for e in relevant
        if e.get("domain_authority", 0) >= HIGH_AUTHORITY_THRESHOLD
    ]
    
    if len(high_authority) >= MIN_HIGH_AUTHORITY_SOURCES:
        domains = [e.get("domain", "unknown") for e in high_authority[:3]]
        return True, f"Authority OK: {len(high_authority)} high-authority sources ({', '.join(domains)})"
    
    return False, "Authority GAP: No high-authority sources (.gov, .edu, Reuters, BBC, etc.) found."


def _confidence_check(evidence_chain: List[Dict]) -> Tuple[bool, float, str]:
    """Check if the evidence is so overwhelming that we can stop early."""
    relevant = [e for e in evidence_chain if not e.get("is_irrelevant", False)]
    
    if not relevant:
        return False, 0.0, "No relevant evidence"
    
    # Compute a simple weighted ratio
    support_weight = 0.0
    contradict_weight = 0.0
    total_weight = 0.0
    
    for e in relevant:
        authority = e.get("domain_authority", 0.4)
        confidence = e.get("stance_confidence", 0.5)
        weight = authority * confidence
        
        if e.get("supports_claim"):
            support_weight += weight
        elif e.get("contradicts_claim"):
            contradict_weight += weight
        total_weight += weight
    
    if total_weight == 0:
        return False, 0.0, "No weighted evidence"
    
    ratio = abs(support_weight - contradict_weight) / total_weight
    
    if ratio >= MIN_CONFIDENCE_TO_STOP and len(relevant) >= 2:
        direction = "supporting" if support_weight > contradict_weight else "contradicting"
        return True, ratio, f"Strong signal: {direction} evidence is dominant (ratio: {ratio:.2f})"
    
    return False, ratio, f"Evidence ratio is ambiguous ({ratio:.2f})"


def _generate_feedback(
    claim: str,
    evidence_chain: List[Dict],
    stats: Dict,
    coverage_ok: bool,
    balance_ok: bool,
    authority_ok: bool,
    coverage_msg: str,
    balance_msg: str,
    authority_msg: str,
) -> str:
    """Generate specific feedback for the QueryAgent to use in the next iteration."""
    feedback_parts = []
    
    if not coverage_ok:
        feedback_parts.append("Need more sources. Try different search terms.")
    
    if not balance_ok:
        supports = stats.get("supports", 0)
        contradicts = stats.get("contradicts", 0)
        if supports > 0 and contradicts == 0:
            feedback_parts.append(
                "All current evidence SUPPORTS the claim. "
                "Search specifically for DEBUNKING or CONTRADICTING evidence. "
                "Try adding terms like 'false', 'debunked', 'myth', 'incorrect'."
            )
        elif contradicts > 0 and supports == 0:
            feedback_parts.append(
                "All current evidence CONTRADICTS the claim. "
                "Search specifically for SUPPORTING evidence. "
                "Try adding terms like 'confirmed', 'verified', 'true', 'evidence'."
            )
    
    if not authority_ok:
        feedback_parts.append(
            "Need high-authority sources. Try searching on .gov, .edu, "
            "Reuters, BBC, AP News, or fact-checking sites like Snopes or PolitiFact."
        )
    
    if not feedback_parts:
        feedback_parts.append("Try different angles and phrasings of the claim.")
    
    return " | ".join(feedback_parts)


def _detect_knowledge_gaps(claim: str, evidence_chain: List[Dict]) -> List[str]:
    """Identify specific sub-questions that remain unanswered."""
    gaps = []
    
    # Extract claim components
    claim_lower = claim.lower()
    
    # Check for temporal claims
    time_words = ["when", "recently", "last week", "yesterday", "today", "this year", "2024", "2025", "2026"]
    has_time_context = any(tw in claim_lower for tw in time_words)
    
    if has_time_context:
        # Check if any evidence has dates
        has_dated_evidence = any(
            re.search(r'\d{4}', e.get("relevant_quote", ""))
            for e in evidence_chain if not e.get("is_irrelevant")
        )
        if not has_dated_evidence:
            gaps.append("No date-stamped evidence found for this time-sensitive claim")
    
    # Check for named entities in the claim that aren't covered
    # Simple heuristic: capitalized words that aren't common
    claim_entities = set(re.findall(r'\b[A-Z][a-z]{2,}\b', claim))
    common_words = {"The", "This", "That", "There", "These", "Those", "When", "Where", "What", "Who", "How", "Not"}
    claim_entities -= common_words
    
    if claim_entities:
        covered_entities = set()
        for e in evidence_chain:
            quote = e.get("relevant_quote", "")
            for entity in claim_entities:
                if entity.lower() in quote.lower():
                    covered_entities.add(entity)
        
        uncovered = claim_entities - covered_entities
        if uncovered:
            gaps.append(f"No evidence found specifically about: {', '.join(uncovered)}")
    
    return gaps


async def run_critic_agent(
    claim: str,
    evidence_chain: List[Dict],
    stats: Dict,
    iteration: int,
    max_iterations: int,
) -> Dict:
    """
    Evaluate current research quality and decide whether to continue.
    
    Returns:
        {
            "decision": "COMPLETE" | "NEEDS_MORE_RESEARCH",
            "feedback": str (for QueryAgent if looping),
            "checks": {coverage, balance, authority, confidence},
            "gaps": [str],
            "reason": str,
        }
    """
    logger.info("🧠 CriticAgent: Evaluating research quality (iteration %d/%d)", iteration, max_iterations)
    
    from utils.agents.llm_utils import get_nvidia_client, DEFAULT_MODEL
    client = get_nvidia_client()
    
    if client:
        try:
            logger.info("🧠 CriticAgent: Running Nvidia NIM Quality Critique")
            system_prompt = (
                "You are an expert fact-checking research critic. Your job is to evaluate whether a deep research system "
                "has gathered enough balanced, reliable, and authoritative evidence to conclude a verdict on a claim, "
                "or if it needs to run another iteration of research.\n"
                "You must output ONLY a valid JSON object with the following keys:\n"
                "  - 'decision': 'COMPLETE' or 'NEEDS_MORE_RESEARCH'\n"
                "  - 'reason': a short, high-level summary of your decision.\n"
                "  - 'feedback': if decision is 'NEEDS_MORE_RESEARCH', write specific instructions for the search query generator agent "
                "  (e.g., 'All current evidence supports the claim. Search specifically for opposing viewpoints or search .gov websites.'). "
                "  If COMPLETE, write an empty string.\n"
                "  - 'gaps': a list of specific unanswered sub-questions or missing dimensions (e.g. ['missing dated evidence', 'lacks peer-reviewed studies']).\n"
                "  - 'checks': a dictionary with keys 'coverage', 'balance', 'authority', 'confidence', each containing "
                "  {'passed': boolean, 'message': 'explanation'}.\n"
                "Guidelines:\n"
                "  - COMPLETE if we have a strong consensus from high-authority sources (e.g. .gov, .edu, tier-1 news, fact-checking orgs).\n"
                "  - NEEDS_MORE_RESEARCH if current evidence is one-sided but unverified, lacks authority, or has critical knowledge gaps.\n"
                "  - If this is iteration 3 (max iterations), you must force COMPLETE.\n"
                "Return ONLY the raw JSON object. Do not wrap it in markdown code blocks."
            )
            
            # Format evidence list for prompt context
            ev_list = []
            for idx, e in enumerate(evidence_chain, 1):
                ev_list.append(
                    f"Evidence {idx}:\n"
                    f"  Source: {e.get('source_name')} ({e.get('domain')})\n"
                    f"  Authority: {e.get('domain_authority')}\n"
                    f"  Stance: {e.get('stance')} (Confidence: {e.get('stance_confidence')})\n"
                    f"  Quote: \"{e.get('relevant_quote')}\"\n"
                )
            evidence_text = "\n".join(ev_list) if ev_list else "No evidence found yet."
            
            user_prompt = (
                f"Claim: '{claim}'\n"
                f"Current Research Iteration: {iteration}/{max_iterations}\n"
                f"Iteration Stats: {stats}\n\n"
                f"Gathered Evidence:\n{evidence_text}\n"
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
                max_tokens=800
            )
            response_text = completion.choices[0].message.content.strip()
            if response_text.startswith("```"):
                response_text = response_text.split("\n", 1)[1] if "\n" in response_text else response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            import json
            parsed = json.loads(response_text)
            
            # Normalize and validate keys to prevent KeyError in deep_research_agent
            if "decision" not in parsed:
                parsed["decision"] = "COMPLETE" if iteration >= max_iterations else "NEEDS_MORE_RESEARCH"
            if "feedback" not in parsed:
                parsed["feedback"] = ""
            if "reason" not in parsed:
                parsed["reason"] = "Nvidia NIM evaluation."
            if "gaps" not in parsed:
                parsed["gaps"] = _detect_knowledge_gaps(claim, evidence_chain)
            elif not isinstance(parsed["gaps"], list):
                parsed["gaps"] = [str(parsed["gaps"])] if parsed["gaps"] else []

            if "checks" not in parsed or not isinstance(parsed["checks"], dict):
                coverage_ok, coverage_msg = _coverage_check(evidence_chain, stats)
                balance_ok, balance_msg = _balance_check(stats)
                authority_ok, authority_msg = _authority_check(evidence_chain)
                confidence_ok, confidence_ratio, confidence_msg = _confidence_check(evidence_chain)
                parsed["checks"] = {
                    "coverage": {"passed": coverage_ok, "message": coverage_msg},
                    "balance": {"passed": balance_ok, "message": balance_msg},
                    "authority": {"passed": authority_ok, "message": authority_msg},
                    "confidence": {"passed": confidence_ok, "ratio": confidence_ratio, "message": confidence_msg},
                }
            
            # If max iterations reached, enforce COMPLETE regardless of LLM decision
            if iteration >= max_iterations:
                parsed["decision"] = "COMPLETE"
                parsed["reason"] = f"Max iterations ({max_iterations}) reached. " + parsed.get("reason", "")
            
            logger.info("🧠 CriticAgent: Nvidia NIM decision: %s", parsed.get("decision"))
            return parsed
        except Exception as e:
            logger.error("🧠 CriticAgent: Nvidia NIM failed, falling back to algorithmic. Error: %s", e)
    
    # Run all 4 checks
    coverage_ok, coverage_msg = _coverage_check(evidence_chain, stats)
    balance_ok, balance_msg = _balance_check(stats)
    authority_ok, authority_msg = _authority_check(evidence_chain)
    confidence_ok, confidence_ratio, confidence_msg = _confidence_check(evidence_chain)
    
    # Detect knowledge gaps
    gaps = _detect_knowledge_gaps(claim, evidence_chain)
    
    checks = {
        "coverage": {"passed": coverage_ok, "message": coverage_msg},
        "balance": {"passed": balance_ok, "message": balance_msg},
        "authority": {"passed": authority_ok, "message": authority_msg},
        "confidence": {"passed": confidence_ok, "ratio": confidence_ratio, "message": confidence_msg},
    }
    
    # Decision logic
    all_passed = coverage_ok and balance_ok and authority_ok
    
    # If it's the last iteration, always complete
    if iteration >= max_iterations:
        logger.info("🧠 CriticAgent: Max iterations reached. Forcing COMPLETE.")
        return {
            "decision": "COMPLETE",
            "feedback": "",
            "checks": checks,
            "gaps": gaps,
            "reason": f"Maximum iterations ({max_iterations}) reached. Proceeding with current evidence.",
        }
    
    # If confidence is very high AND we have enough sources, stop early
    if confidence_ok and coverage_ok:
        logger.info("🧠 CriticAgent: High confidence + good coverage. COMPLETE.")
        return {
            "decision": "COMPLETE",
            "feedback": "",
            "checks": checks,
            "gaps": gaps,
            "reason": f"High confidence ({confidence_ratio:.2f}) with sufficient coverage. Research is conclusive.",
        }
    
    # If all checks pass, we're done
    if all_passed:
        logger.info("🧠 CriticAgent: All checks passed. COMPLETE.")
        return {
            "decision": "COMPLETE",
            "feedback": "",
            "checks": checks,
            "gaps": gaps,
            "reason": "All quality checks passed. Evidence is sufficient.",
        }
    
    # Otherwise, loop back
    feedback = _generate_feedback(
        claim, evidence_chain, stats,
        coverage_ok, balance_ok, authority_ok,
        coverage_msg, balance_msg, authority_msg,
    )
    
    failed = [name for name, check in checks.items() if not check["passed"]]
    reason = f"Failed checks: {', '.join(failed)}. Looping for more evidence."
    
    logger.info("🧠 CriticAgent: NEEDS_MORE_RESEARCH. Failed: %s", ", ".join(failed))
    
    return {
        "decision": "NEEDS_MORE_RESEARCH",
        "feedback": feedback,
        "checks": checks,
        "gaps": gaps,
        "reason": reason,
    }
