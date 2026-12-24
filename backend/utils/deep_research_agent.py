"""
Deep Research Agent v5.0 — Autonomous Iterative Multi-Agent Orchestrator
==========================================================================
AGI-level deep research with 6 advanced features:

  1. ITERATIVE REASONING LOOPS — Autonomous re-search until confident
  2. PLAYWRIGHT BROWSER — JS-heavy site scraping (via ScraperAgent fallback)
  3. VECTOR RAG — ChromaDB semantic retrieval of relevant passages
  4. MULTI-MODAL VISION — OpenCV + Tesseract chart/graph analysis
  5. ACTOR/CRITIC — CriticAgent evaluates evidence quality per iteration
  6. INLINE CITATIONS — Every claim in the summary has [1] [2] references

Architecture (LangGraph Orchestrated):
  LOOP (max 3 iterations):
    1. query_node
    2. scraper_node
    3. rag_node
    4. vision_node
    5. crossref_node
    6. critic_node (Conditional routing)
  THEN:
    7. synthesis_node

Zero external API keys. Zero LLM dependency. Pure algorithmic NLP.
Streams live SSE events from each agent to the frontend via async queue.
"""

import time
import logging
import asyncio
from typing import Dict, AsyncGenerator
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

logger = logging.getLogger("TruthLensAI.DeepResearchAgent")

MAX_ITERATIONS = 3  # Maximum research loop iterations


async def run_deep_research_stream(claim: str) -> AsyncGenerator[Dict, None]:
    """
    Main entry point for deep research on a single claim.
    Orchestrates all agents using LangGraph StateGraph.
    Yields live SSE events via a shared async queue.
    """
    import os
    start_time = time.time()
    has_nvidia = bool(os.getenv("NVIDIA_API_KEY"))
    mode_str = "Nvidia NIM Agentic Mode (Llama 3.3)" if has_nvidia else "Algorithmic NLP Mode (No API Key)"
    logger.info("🚀 DEEP RESEARCH v5.0 (LangGraph) starting for: '%s' [%s]", claim, mode_str)
    
    yield {
        "type": "status",
        "message": f"Initializing Multi-Agent Deep Research v5.0 ({mode_str})..."
    }
    
    from utils.graph_orchestrator import deep_research_graph, ResearchState
    
    queue = asyncio.Queue()
    
    initial_state = ResearchState(
        claim=claim,
        iteration=1,
        max_iterations=MAX_ITERATIONS,
        feedback="",
        all_evidence=[],
        all_documents=[],
        all_queries_used=[],
        all_stats={"supports": 0, "contradicts": 0, "irrelevant": 0},
        all_critic_feedback=[],
        all_vision_analysis=[],
        keywords=[],
        total_searched=0,
        rag_used=False,
        current_queries=[],
        current_documents=[],
        current_rag_documents=[],
        decision="",
        report=None,
        start_time=start_time,
        event_queue=queue
    )
    
    async def run_graph():
        try:
            return await deep_research_graph.ainvoke(initial_state)
        finally:
            await queue.put(None)

    task = asyncio.create_task(run_graph())
    try:
        while True:
            event = await queue.get()
            if event is None:
                break
            yield event
        final_state = await task
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    report = final_state.get("report")
    if report:
        logger.info(
            "🏁 DEEP RESEARCH v5.0 (LangGraph) completed in %.1fs. Verdict: %s (%.1f/100) | "
            "%d iterations | %d citations | RAG: %s | Vision: %d charts",
            report.get("research_time_seconds", 0),
            report.get("verdict", "?"),
            report.get("confidence", 0),
            report.get("iterations", 1),
            len(report.get("citations", [])),
            "Yes" if final_state.get("rag_used") else "No",
            len(final_state.get("all_vision_analysis", [])),
        )


async def run_deep_research(claim: str) -> Dict:
    """Non-streaming wrapper, with a verdict cache so repeated claims are instant."""
    from utils.cache import verdict_cache
    from utils.graph_orchestrator import empty_report
    key = (claim or "").strip().lower()
    cached = verdict_cache.get(key)
    if cached is not None:
        try:
            from utils import observability as obs
            obs.incr("verdict_cache_hits")
        except Exception:
            pass
        return cached

    report = None
    async for event in run_deep_research_stream(claim):
        if event["type"] == "complete":
            report = event["report"]
    report = report or empty_report(claim, 0)

    # Cache only genuine verdicts (not empty/failed runs).
    if report and report.get("verdict") not in (None, "", "UNVERIFIED"):
        verdict_cache.set(key, report)
    return report
