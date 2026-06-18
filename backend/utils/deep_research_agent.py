"""
Deep Research Agent v4.0 — Autonomous Iterative Multi-Agent Orchestrator
==========================================================================
AGI-level deep research with 6 advanced features:

  1. ITERATIVE REASONING LOOPS — Autonomous re-search until confident
  2. PLAYWRIGHT BROWSER — JS-heavy site scraping (via ScraperAgent fallback)
  3. VECTOR RAG — ChromaDB semantic retrieval of relevant passages
  4. MULTI-MODAL VISION — OpenCV + Tesseract chart/graph analysis
  5. ACTOR/CRITIC — CriticAgent evaluates evidence quality per iteration
  6. INLINE CITATIONS — Every claim in the summary has [1] [2] references

Architecture:
  LOOP (max 3 iterations):
    1. QueryAgent → generates queries (uses Critic feedback on iteration 2+)
    2. ScraperAgent → searches & scrapes (with Playwright fallback)
    3. RAGAgent → chunks, embeds, retrieves relevant passages (ChromaDB)
    4. VisionAgent → analyzes charts/graphs in scraped content (OpenCV)
    5. CrossRefAgent → semantic stance detection (TF-IDF)
    6. CriticAgent → evaluates: enough evidence? Loop or stop?
  THEN:
    7. SynthesisAgent → final verdict with inline citations

Zero external API keys. Zero LLM dependency. Pure algorithmic NLP.
Streams live SSE events from each agent to the frontend.
"""

import time
import logging
from typing import Dict, AsyncGenerator
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

logger = logging.getLogger("TruthLensAI.DeepResearchAgent")

MAX_ITERATIONS = 3  # Maximum research loop iterations


async def run_deep_research_stream(claim: str) -> AsyncGenerator[Dict, None]:
    """
    Main entry point for deep research on a single claim.
    Orchestrates all agents in an iterative reasoning loop.
    Yields live SSE events.
    """
    import os
    start_time = time.time()
    has_nvidia = bool(os.getenv("NVIDIA_API_KEY"))
    mode_str = "Nvidia NIM Agentic Mode (Llama 3.3)" if has_nvidia else "Algorithmic NLP Mode (No API Key)"
    logger.info("🚀 DEEP RESEARCH v5.0 starting for: '%s' [%s]", claim, mode_str)
    
    yield {
        "type": "status",
        "message": f"Initializing Multi-Agent Deep Research v5.0 ({mode_str})..."
    }
    
    # Accumulated state across iterations
    all_evidence = []
    all_documents = []
    all_queries_used = []
    all_stats = {"supports": 0, "contradicts": 0, "irrelevant": 0}
    all_critic_feedback = []
    all_vision_analysis = []
    keywords = []
    total_searched = 0
    rag_used = False
    
    # ═══════════════════════════════════════════════════════════════
    # ITERATIVE REASONING LOOP
    # ═══════════════════════════════════════════════════════════════
    for iteration in range(1, MAX_ITERATIONS + 1):
        logger.info("🔄 === ITERATION %d/%d ===", iteration, MAX_ITERATIONS)
        
        yield {
            "type": "iteration_start",
            "iteration": iteration,
            "max_iterations": MAX_ITERATIONS,
            "message": f"Research iteration {iteration}/{MAX_ITERATIONS}" + (
                " (initial research)" if iteration == 1 else " (deepening research based on Critic feedback)"
            ),
        }
        
        # Get feedback from previous iteration (empty on iteration 1)
        feedback = all_critic_feedback[-1] if all_critic_feedback else ""
        
        # ═══════════════════════════════════════════════════════
        # AGENT 1: QueryExpansionAgent
        # ═══════════════════════════════════════════════════════
        from utils.agents.query_agent import run_query_agent
        
        queries = []
        iter_keywords = []
        
        query_agent_start = time.time()
        async for event in run_query_agent(
            claim,
            feedback=feedback,
            previous_queries=all_queries_used,
            iteration=iteration,
        ):
            if event.get("type") == "agent_status" and event.get("status") == "complete":
                duration = time.time() - query_agent_start
                event["message"] = f"{event.get('message', 'Completed')} (took {duration:.2f}s)"
                event["duration_seconds"] = round(duration, 2)
            yield event
            
            if event.get("type") == "agent_status" and event.get("status") == "complete":
                result = event.get("result", {})
                queries = result.get("queries", [])
                iter_keywords = result.get("keywords", [])
                if not keywords:
                    keywords = iter_keywords
        
        if not queries:
            if iteration == 1:
                # First iteration with no queries = total failure
                yield {
                    "type": "complete",
                    "report": _empty_report(claim, time.time() - start_time)
                }
                return
            else:
                # Later iterations: no new queries, break the loop
                break
        
        # Track used queries
        all_queries_used.extend(q["query"] for q in queries)
        
        # ═══════════════════════════════════════════════════════
        # AGENT 2: ScraperAgent (with Playwright fallback)
        # ═══════════════════════════════════════════════════════
        from utils.agents.scraper_agent import run_scraper_agent
        
        documents = []
        iter_searched = 0
        
        scraper_agent_start = time.time()
        async for event in run_scraper_agent(queries, keywords):
            if event.get("type") == "agent_status" and event.get("status") == "complete":
                duration = time.time() - scraper_agent_start
                event["message"] = f"{event.get('message', 'Completed')} (took {duration:.2f}s)"
                event["duration_seconds"] = round(duration, 2)
            yield event
            
            if event.get("type") == "agent_status" and event.get("status") == "complete":
                result = event.get("result", {})
                documents = result.get("documents", [])
                iter_searched = result.get("total_searched", 0)
        
        total_searched += iter_searched
        
        if not documents:
            if iteration == 1:
                yield {
                    "type": "complete",
                    "report": _empty_report(claim, time.time() - start_time, total_searched)
                }
                return
            else:
                break
        
        all_documents.extend(documents)
        
        # ═══════════════════════════════════════════════════════
        # AGENT 2.5: RAGAgent (Vector Retrieval)
        # ═══════════════════════════════════════════════════════
        # Only run RAG if we have enough documents to benefit from it
        rag_documents = documents  # Default: use raw documents
        
        if len(all_documents) >= 5:
            try:
                from utils.agents.rag_agent import run_rag_agent
                
                rag_agent_start = time.time()
                async for event in run_rag_agent(claim, all_documents, keywords):
                    if event.get("type") == "agent_status" and event.get("status") == "complete":
                        duration = time.time() - rag_agent_start
                        event["message"] = f"{event.get('message', 'Completed')} (took {duration:.2f}s)"
                        event["duration_seconds"] = round(duration, 2)
                    yield event
                    
                    if event.get("type") == "agent_status" and event.get("status") == "complete":
                        result = event.get("result", {})
                        rag_documents = result.get("documents", documents)
                        if result.get("rag_used", False):
                            rag_used = True
            except ImportError:
                logger.info("📚 RAGAgent: chromadb not available. Using raw documents.")
        
        # ═══════════════════════════════════════════════════════
        # AGENT 2.7: VisionAgent (Image/Chart Analysis)
        # ═══════════════════════════════════════════════════════
        if iteration == 1:  # Only run vision on first iteration
            try:
                from utils.agents.vision_agent import run_vision_agent
                
                yield {
                    "type": "agent_status",
                    "agent": "VisionAgent",
                    "status": "running",
                    "message": "Analyzing charts and graphs in scraped content..."
                }
                
                vision_agent_start = time.time()
                vision_results = await run_vision_agent(documents)
                all_vision_analysis.extend(vision_results)
                vision_agent_duration = time.time() - vision_agent_start
                
                yield {
                    "type": "agent_status",
                    "agent": "VisionAgent",
                    "status": "complete",
                    "message": (f"Analyzed {len(vision_results)} charts/graphs" if vision_results else "No charts detected") + f" (took {vision_agent_duration:.2f}s)",
                    "duration_seconds": round(vision_agent_duration, 2),
                }
            except ImportError:
                logger.info("🖼️ VisionAgent: opencv/pytesseract not available. Skipping vision analysis.")
        
        # ═══════════════════════════════════════════════════════
        # AGENT 3: CrossReferenceAgent
        # ═══════════════════════════════════════════════════════
        from utils.agents.cross_reference_agent import run_cross_reference_agent
        
        evidence_chain = []
        iter_stats = {}
        
        crossref_agent_start = time.time()
        async for event in run_cross_reference_agent(claim, rag_documents, keywords):
            if event.get("type") == "agent_status" and event.get("status") == "complete":
                duration = time.time() - crossref_agent_start
                event["message"] = f"{event.get('message', 'Completed')} (took {duration:.2f}s)"
                event["duration_seconds"] = round(duration, 2)
            yield event
            
            if event.get("type") == "agent_status" and event.get("status") == "complete":
                result = event.get("result", {})
                evidence_chain = result.get("evidence_chain", [])
                iter_stats = result.get("stats", {})
        
        # Accumulate evidence across iterations
        all_evidence.extend(evidence_chain)
        all_stats["supports"] += iter_stats.get("supports", 0)
        all_stats["contradicts"] += iter_stats.get("contradicts", 0)
        all_stats["irrelevant"] += iter_stats.get("irrelevant", 0)
        
        # ═══════════════════════════════════════════════════════
        # AGENT 5: CriticAgent (Actor/Critic Self-Correction)
        # ═══════════════════════════════════════════════════════
        from utils.agents.critic_agent import run_critic_agent
        
        yield {
            "type": "agent_status",
            "agent": "CriticAgent",
            "status": "running",
            "message": f"Evaluating research quality (iteration {iteration})..."
        }
        
        critic_agent_start = time.time()
        critic_result = await run_critic_agent(
            claim=claim,
            evidence_chain=all_evidence,
            stats=all_stats,
            iteration=iteration,
            max_iterations=MAX_ITERATIONS,
        )
        critic_agent_duration = time.time() - critic_agent_start
        
        decision = critic_result["decision"]
        critic_reason = critic_result["reason"]
        
        yield {
            "type": "critic_evaluation",
            "iteration": iteration,
            "decision": decision,
            "reason": critic_reason,
            "checks": critic_result["checks"],
            "gaps": critic_result["gaps"],
        }
        
        yield {
            "type": "agent_status",
            "agent": "CriticAgent",
            "status": "complete",
            "message": f"Decision: {decision} — {critic_reason} (took {critic_agent_duration:.2f}s)",
            "duration_seconds": round(critic_agent_duration, 2),
        }
        
        if decision == "COMPLETE":
            logger.info("🧠 CriticAgent says COMPLETE at iteration %d", iteration)
            break
        else:
            # Store feedback for next iteration
            all_critic_feedback.append(critic_result["feedback"])
            logger.info("🧠 CriticAgent says NEEDS_MORE_RESEARCH. Feedback: %s", critic_result["feedback"])
    
    # ═══════════════════════════════════════════════════════════════
    # AGENT 4: SynthesisAgent (with Inline Citations)
    # ═══════════════════════════════════════════════════════════════
    from utils.agents.synthesis_agent import run_synthesis_agent
    
    # Deduplicate evidence by URL+quote
    seen_evidence = set()
    unique_evidence = []
    for e in all_evidence:
        key = (e.get("source_url", ""), e.get("relevant_quote", "")[:100])
        if key not in seen_evidence:
            seen_evidence.add(key)
            unique_evidence.append(e)
    
    # Sort by quality: high authority + high similarity first
    unique_evidence.sort(
        key=lambda x: (
            x.get("domain_authority", 0) *
            x.get("tfidf_similarity", 0) *
            x.get("stance_confidence", 0)
        ),
        reverse=True,
    )
    unique_evidence = unique_evidence[:20]  # Cap at top 20
    
    research_time = time.time() - start_time
    report = None
    
    synthesis_agent_start = time.time()
    async for event in run_synthesis_agent(
        claim, unique_evidence, all_stats, keywords, total_searched, research_time,
        iterations=iteration,
        rag_used=rag_used,
        vision_analysis=all_vision_analysis,
        critic_feedback=all_critic_feedback,
    ):
        if event.get("type") == "agent_status" and event.get("status") == "complete":
            duration = time.time() - synthesis_agent_start
            event["message"] = f"{event.get('message', 'Completed')} (took {duration:.2f}s)"
            event["duration_seconds"] = round(duration, 2)
        yield event
        
        if event.get("type") == "agent_status" and event.get("status") == "complete":
            report = event.get("result", {})
    
    if report is None:
        report = _empty_report(claim, time.time() - start_time, total_searched)
    
    logger.info(
        "🏁 DEEP RESEARCH v4.0 completed in %.1fs. Verdict: %s (%.1f/100) | "
        "%d iterations | %d citations | RAG: %s | Vision: %d charts",
        report.get("research_time_seconds", 0),
        report.get("verdict", "?"),
        report.get("confidence", 0),
        report.get("iterations", 1),
        len(report.get("citations", [])),
        "Yes" if rag_used else "No",
        len(all_vision_analysis),
    )
    
    yield {"type": "complete", "report": report}


def _empty_report(claim: str, elapsed: float, total_searched: int = 0) -> Dict:
    """Generate empty report when no evidence is found."""
    return {
        "claim": claim,
        "verdict": "UNVERIFIED",
        "confidence": 0.0,
        "confidence_level": "none",
        "research_depth": "DEEP_MULTI_AGENT_v4",
        "keywords_extracted": [],
        "sources_searched": total_searched,
        "sources_analyzed": 0,
        "fact_checks_found": 0,
        "research_time_seconds": round(elapsed, 2),
        "iterations": 0,
        "rag_used": False,
        "vision_analysis": [],
        "critic_feedback": [],
        "citations": [],
        "score_breakdown": {
            "source_trust_score": 0,
            "content_quality_score": 0,
            "claim_verification_score": 0,
            "tone_objectivity_score": 0,
        },
        "evidence_chain": [],
        "fact_check_matches": [],
        "contradictions": [],
        "supports": [],
        "verdict_summary": "No evidence found to verify or refute this claim.",
        "recommendation": "Could not find relevant sources. Try rephrasing the claim.",
        "support_count": 0,
        "contradict_count": 0,
        "irrelevant_count": 0,
        "unique_support_domains": [],
        "unique_contradict_domains": [],
    }


async def run_deep_research(claim: str) -> Dict:
    """Non-streaming wrapper for legacy code."""
    report = None
    async for event in run_deep_research_stream(claim):
        if event["type"] == "complete":
            report = event["report"]
    return report or _empty_report(claim, 0)
