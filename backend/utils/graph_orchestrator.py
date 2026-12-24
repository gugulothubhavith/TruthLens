import asyncio
import time
import logging
from typing import TypedDict, List, Dict, Any, Optional
from langgraph.graph import StateGraph, END

logger = logging.getLogger("TruthLensAI.GraphOrchestrator")

class ResearchState(TypedDict):
    claim: str
    iteration: int
    max_iterations: int
    feedback: str
    
    all_evidence: List[Dict]
    all_documents: List[Dict]
    all_queries_used: List[str]
    all_stats: Dict[str, int]
    all_critic_feedback: List[str]
    all_vision_analysis: List[Dict]
    keywords: List[str]
    total_searched: int
    rag_used: bool
    
    current_queries: List[Dict]
    current_documents: List[Dict]
    current_rag_documents: List[Dict]
    patient_zero_data: Optional[Dict]
    
    decision: str
    report: Optional[Dict]
    
    start_time: float
    event_queue: Any

def empty_report(claim: str, elapsed: float, total_searched: int = 0) -> Dict:
    return {
        "claim": claim,
        "verdict": "UNVERIFIED",
        "confidence": 0.0,
        "confidence_level": "none",
        "research_depth": "DEEP_MULTI_AGENT_v5_GRAPH",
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

async def init_node(state: ResearchState):
    queue = state["event_queue"]
    iteration = state["iteration"]
    max_iters = state["max_iterations"]
    
    await queue.put({
        "type": "agent_status",
        "agent": "OrchestratorAgent",
        "status": "running",
        "message": f"Orchestrating iteration {iteration}/{max_iters}..."
    })
    
    await queue.put({
        "type": "iteration_start",
        "iteration": iteration,
        "max_iterations": max_iters,
        "message": f"Research iteration {iteration}/{max_iters}" + (
            " (initial research)" if iteration == 1 else " (deepening research based on Critic feedback)"
        ),
    })
    
    feedback = state["all_critic_feedback"][-1] if state["all_critic_feedback"] else ""
    return {"feedback": feedback}

async def query_node(state: ResearchState):
    from utils.agents.query_agent import run_query_agent
    queue = state["event_queue"]
    
    queries = []
    iter_keywords = []
    
    query_agent_start = time.time()
    async for event in run_query_agent(
        state["claim"],
        feedback=state["feedback"],
        previous_queries=state["all_queries_used"],
        iteration=state["iteration"]
    ):
        if event.get("type") == "agent_status" and event.get("status") == "complete":
            duration = time.time() - query_agent_start
            event["message"] = f"{event.get('message', 'Completed')} (took {duration:.2f}s)"
            event["duration_seconds"] = round(duration, 2)
            
            result = event.get("result", {})
            queries = result.get("queries", [])
            iter_keywords = result.get("keywords", [])
            
        await queue.put(event)
        
    new_keywords = state["keywords"] if state["keywords"] else iter_keywords
    all_queries = state["all_queries_used"] + [q["query"] for q in queries]
    
    return {
        "current_queries": queries,
        "keywords": new_keywords,
        "all_queries_used": all_queries
    }

async def scraper_node(state: ResearchState):
    from utils.agents.scraper_agent import run_scraper_agent
    queue = state["event_queue"]
    
    queries = state.get("current_queries", [])
    if not queries:
        return {"current_documents": []}
        
    documents = []
    iter_searched = 0
    
    scraper_agent_start = time.time()
    async for event in run_scraper_agent(queries, state["keywords"]):
        if event.get("type") == "agent_status" and event.get("status") == "complete":
            duration = time.time() - scraper_agent_start
            event["message"] = f"{event.get('message', 'Completed')} (took {duration:.2f}s)"
            event["duration_seconds"] = round(duration, 2)
            
            result = event.get("result", {})
            documents = result.get("documents", [])
            iter_searched = result.get("total_searched", 0)
            
        await queue.put(event)
        
    return {
        "current_documents": documents,
        "all_documents": state["all_documents"] + documents,
        "total_searched": state["total_searched"] + iter_searched
    }

async def social_node(state: ResearchState):
    queue = state["event_queue"]
    
    try:
        from utils.agents.social_agent import run_social_agent
        patient_zero_data = None
        
        social_agent_start = time.time()
        async for event in run_social_agent(state["claim"], state["keywords"]):
            if event.get("type") == "agent_status" and event.get("status") == "complete":
                duration = time.time() - social_agent_start
                event["message"] = f"{event.get('message', 'Completed')} (took {duration:.2f}s)"
                event["duration_seconds"] = round(duration, 2)
                
                result = event.get("result", {})
                patient_zero_data = result
                
            await queue.put(event)
            
        return {"patient_zero_data": patient_zero_data}
    except ImportError:
        logger.warning("SocialAgent: Could not import social agent.")
        return {}

async def rag_node(state: ResearchState):
    queue = state["event_queue"]
    docs = state.get("current_documents", [])
    all_docs = state.get("all_documents", [])
    
    if len(all_docs) < 2:
        return {"current_rag_documents": docs}
        
    rag_documents = docs
    rag_used = state["rag_used"]
    
    # 1. Standard RAG Agent
    try:
        from utils.agents.rag_agent import run_rag_agent
        rag_agent_start = time.time()
        async for event in run_rag_agent(state["claim"], all_docs, state["keywords"]):
            if event.get("type") == "agent_status" and event.get("status") == "complete":
                duration = time.time() - rag_agent_start
                event["message"] = f"{event.get('message', 'Completed')} (took {duration:.2f}s)"
                event["duration_seconds"] = round(duration, 2)
                
                result = event.get("result", {})
                rag_documents = result.get("documents", docs)
                if result.get("rag_used", False):
                    rag_used = True
                    
            await queue.put(event)
    except ImportError:
        logger.info("RAGAgent: Could not import rag agent.")

    # 2. GraphRAG Agent
    try:
        from utils.agents.graphrag_agent import run_graphrag_agent
        graphrag_agent_start = time.time()
        async for event in run_graphrag_agent(state["claim"], rag_documents, state["keywords"]):
            if event.get("type") == "agent_status" and event.get("status") == "complete":
                duration = time.time() - graphrag_agent_start
                event["message"] = f"{event.get('message', 'Completed')} (took {duration:.2f}s)"
                event["duration_seconds"] = round(duration, 2)
                
                result = event.get("result", {})
                rag_documents = result.get("documents", rag_documents)
                    
            await queue.put(event)
            
        return {"current_rag_documents": rag_documents, "rag_used": rag_used}
    except ImportError:
        logger.info("GraphRAGAgent: neo4j or spacy not available. Using raw documents.")
        return {"current_rag_documents": rag_documents}

async def vision_node(state: ResearchState):
    queue = state["event_queue"]
    
    if state["iteration"] == 1:
        try:
            from utils.agents.vision_agent import run_vision_agent
            await queue.put({
                "type": "agent_status",
                "agent": "VisionAgent",
                "status": "running",
                "message": "Analyzing charts and graphs in scraped content..."
            })
            
            vision_agent_start = time.time()
            vision_results = await run_vision_agent(state["current_documents"])
            vision_agent_duration = time.time() - vision_agent_start
            
            await queue.put({
                "type": "agent_status",
                "agent": "VisionAgent",
                "status": "complete",
                "message": (f"Analyzed {len(vision_results)} charts/graphs" if vision_results else "No charts detected") + f" (took {vision_agent_duration:.2f}s)",
                "duration_seconds": round(vision_agent_duration, 2),
            })
            return {"all_vision_analysis": state["all_vision_analysis"] + vision_results}
        except ImportError:
            pass
    return {}

async def crossref_node(state: ResearchState):
    from utils.agents.cross_reference_agent import run_cross_reference_agent
    queue = state["event_queue"]
    
    evidence_chain = []
    iter_stats = {}
    
    crossref_agent_start = time.time()
    async for event in run_cross_reference_agent(state["claim"], state.get("current_rag_documents", []), state["keywords"]):
        if event.get("type") == "agent_status" and event.get("status") == "complete":
            duration = time.time() - crossref_agent_start
            event["message"] = f"{event.get('message', 'Completed')} (took {duration:.2f}s)"
            event["duration_seconds"] = round(duration, 2)
            
            result = event.get("result", {})
            evidence_chain = result.get("evidence_chain", [])
            iter_stats = result.get("stats", {})
            
        await queue.put(event)
        
    new_stats = {
        "supports": state["all_stats"].get("supports", 0) + iter_stats.get("supports", 0),
        "contradicts": state["all_stats"].get("contradicts", 0) + iter_stats.get("contradicts", 0),
        "irrelevant": state["all_stats"].get("irrelevant", 0) + iter_stats.get("irrelevant", 0),
    }
        
    return {
        "all_evidence": state["all_evidence"] + evidence_chain,
        "all_stats": new_stats
    }

async def critic_node(state: ResearchState):
    from utils.agents.critic_agent import run_critic_agent
    queue = state["event_queue"]
    
    if state["iteration"] == 1 and not state.get("current_queries"):
        return {"decision": "COMPLETE"}
        
    if not state.get("current_queries"):
        return {"decision": "COMPLETE"}
        
    await queue.put({
        "type": "agent_status",
        "agent": "CriticAgent",
        "status": "running",
        "message": f"Evaluating research quality (iteration {state['iteration']})..."
    })
    
    critic_agent_start = time.time()
    critic_result = await run_critic_agent(
        claim=state["claim"],
        evidence_chain=state["all_evidence"],
        stats=state["all_stats"],
        iteration=state["iteration"],
        max_iterations=state["max_iterations"],
    )
    critic_agent_duration = time.time() - critic_agent_start
    
    decision = critic_result["decision"]
    critic_reason = critic_result["reason"]
    
    await queue.put({
        "type": "critic_evaluation",
        "iteration": state["iteration"],
        "decision": decision,
        "reason": critic_reason,
        "checks": critic_result["checks"],
        "gaps": critic_result["gaps"],
    })
    
    await queue.put({
        "type": "agent_status",
        "agent": "CriticAgent",
        "status": "complete",
        "message": f"Decision: {decision} — {critic_reason} (took {critic_agent_duration:.2f}s)",
        "duration_seconds": round(critic_agent_duration, 2),
    })
    
    return {
        "decision": decision,
        "all_critic_feedback": state["all_critic_feedback"] + [critic_result["feedback"]],
        "iteration": state["iteration"] + 1 if decision == "NEEDS_MORE_RESEARCH" else state["iteration"]
    }

async def synthesis_node(state: ResearchState):
    from utils.agents.synthesis_agent import run_synthesis_agent
    queue = state["event_queue"]
    
    seen_evidence = set()
    unique_evidence = []
    for e in state["all_evidence"]:
        key = (e.get("source_url", ""), e.get("relevant_quote", "")[:100])
        if key not in seen_evidence:
            seen_evidence.add(key)
            unique_evidence.append(e)
            
    unique_evidence.sort(
        key=lambda x: (
            x.get("domain_authority", 0) *
            x.get("tfidf_similarity", 0) *
            x.get("stance_confidence", 0)
        ),
        reverse=True,
    )
    unique_evidence = unique_evidence[:20]
    
    research_time = time.time() - state["start_time"]
    report = None
    
    synthesis_agent_start = time.time()
    async for event in run_synthesis_agent(
        state["claim"], unique_evidence, state["all_stats"], state["keywords"], 
        state["total_searched"], research_time,
        iterations=state["iteration"],
        rag_used=state["rag_used"],
        vision_analysis=state["all_vision_analysis"],
        critic_feedback=state["all_critic_feedback"],
    ):
        if event.get("type") == "agent_status" and event.get("status") == "complete":
            duration = time.time() - synthesis_agent_start
            event["message"] = f"{event.get('message', 'Completed')} (took {duration:.2f}s)"
            event["duration_seconds"] = round(duration, 2)
            report = event.get("result", {})
            
        await queue.put(event)
        
    if report is None:
        report = empty_report(state["claim"], time.time() - state["start_time"], state["total_searched"])
        
    try:
        from utils.ledger import append_to_ledger
        append_to_ledger(report, state.get("patient_zero_data"))
    except Exception as e:
        logger.error(f"Failed to append to ledger: {e}")
        
    await queue.put({
        "type": "agent_status",
        "agent": "OrchestratorAgent",
        "status": "complete",
        "message": "Orchestration finished successfully."
    })
        
    await queue.put({"type": "complete", "report": report})
    
    return {"report": report}

def route_decision(state: ResearchState):
    if state["decision"] == "COMPLETE":
        return "synthesis"
    return "init"

graph_builder = StateGraph(ResearchState)

graph_builder.add_node("init", init_node)
graph_builder.add_node("query", query_node)
graph_builder.add_node("scraper", scraper_node)
graph_builder.add_node("social", social_node)
graph_builder.add_node("rag", rag_node)
graph_builder.add_node("vision", vision_node)
graph_builder.add_node("crossref", crossref_node)
graph_builder.add_node("critic", critic_node)
graph_builder.add_node("synthesis", synthesis_node)

graph_builder.set_entry_point("init")
graph_builder.add_edge("init", "query")
graph_builder.add_edge("query", "scraper")
graph_builder.add_edge("scraper", "social")
graph_builder.add_edge("social", "rag")
graph_builder.add_edge("rag", "vision")
graph_builder.add_edge("vision", "crossref")
graph_builder.add_edge("crossref", "critic")
graph_builder.add_conditional_edges("critic", route_decision, {"synthesis": "synthesis", "init": "init"})
graph_builder.add_edge("synthesis", END)

deep_research_graph = graph_builder.compile()
