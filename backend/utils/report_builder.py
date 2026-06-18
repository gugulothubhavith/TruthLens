"""
Report Builder — Layer 7 of Deep Research Agent
=================================================
Formats the final JSON research report.
"""

import logging
from typing import List, Dict

logger = logging.getLogger("TruthLensAI.ReportBuilder")

def build_report(
    claim: str, 
    verdict_data: Dict, 
    evidence_chain: List[Dict], 
    fact_check_matches: List[Dict], 
    keywords: List[str], 
    time_taken: float,
    total_searched: int
) -> Dict:
    """Builds the final report JSON structure."""
    
    report = {
        "claim": claim,
        "verdict": verdict_data.get("verdict", "UNVERIFIED"),
        "confidence": verdict_data.get("score", 0.0),
        "research_depth": "DEEP",
        "keywords_extracted": keywords,
        "sources_searched": total_searched,
        "sources_analyzed": len(evidence_chain),
        "fact_checks_found": len(fact_check_matches),
        "research_time_seconds": round(time_taken, 2),
        "score_breakdown": verdict_data.get("signals", {}),
        "evidence_chain": evidence_chain,
        "fact_check_matches": fact_check_matches,
        "contradictions": [e for e in evidence_chain if e.get("contradicts_claim")],
    }
    
    logger.info("  📝 Report built successfully for claim.")
    return report
