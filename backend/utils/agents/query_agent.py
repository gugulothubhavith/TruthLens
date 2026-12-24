"""
QueryExpansionAgent — Agent 1 of Multi-Agent Deep Research
============================================================
Decomposes a claim into its core components and generates
adversarial search queries (both supporting AND debunking).
Uses YAKE keywords + synonym expansion + adversarial prefixes.
Zero LLM. Pure algorithmic NLP.
"""

import re
import logging
from typing import List, Dict, AsyncGenerator

import yake

logger = logging.getLogger("TruthLensAI.QueryAgent")

# Adversarial query templates
SUPPORT_TEMPLATES = [
    "{claim}",
    "{keywords} confirmed verified",
    "{keywords} evidence proof",
    "{keywords} scientific study",
    "{keywords} official statement",
]

DEBUNK_TEMPLATES = [
    "{claim} false debunked",
    "{claim} hoax myth",
    "{keywords} fake misinformation",
    "{keywords} fact check",
    "{keywords} snopes politifact",
    "{keywords} not true false claim",
]

NEUTRAL_TEMPLATES = [
    "{keywords} explained",
    "{keywords} what is",
    "{keywords} history facts",
]

# Synonym expansions for common fact-check terms
SYNONYM_MAP = {
    "cure": ["treatment", "remedy", "heal"],
    "cause": ["trigger", "lead to", "result in"],
    "prove": ["evidence", "demonstrate", "confirm"],
    "fake": ["fabricated", "hoax", "misinformation"],
    "true": ["verified", "confirmed", "factual"],
    "false": ["debunked", "incorrect", "misinformation"],
    "vaccine": ["vaccination", "immunization"],
    "covid": ["covid-19", "coronavirus", "sars-cov-2"],
    "climate": ["global warming", "climate change"],
    "moon": ["lunar", "moon surface"],
    "earth": ["planet earth", "globe"],
}


def _extract_keywords(text: str, top_n: int = 8) -> List[str]:
    """Extract keywords using YAKE algorithm."""
    if not text:
        return []
    try:
        kw_extractor = yake.KeywordExtractor(
            lan="en", n=2, dedupLim=0.7, top=top_n, features=None
        )
        keywords = kw_extractor.extract_keywords(text)
        return [kw for kw, score in keywords]
    except Exception as e:
        logger.debug("YAKE error: %s", e)
        # Fallback: extract significant words
        words = re.findall(r'\b[a-zA-Z]{4,}\b', text.lower())
        unique = list(dict.fromkeys(words))  # preserve order, remove dupes
        return unique[:top_n]


def _expand_synonyms(keywords: List[str]) -> List[str]:
    """Add synonyms for known terms."""
    expanded = set(keywords)
    for kw in keywords:
        kw_lower = kw.lower()
        for term, synonyms in SYNONYM_MAP.items():
            if term in kw_lower:
                expanded.update(synonyms)
    return list(expanded)


def _decompose_claim(claim: str) -> Dict:
    """
    Break a claim into its semantic components.
    Returns subject, predicate, object approximation.
    """
    claim_lower = claim.lower().strip().rstrip(".")
    
    # Try to extract subject and predicate
    # Simple heuristic: split on common verb patterns
    parts = {
        "full_claim": claim,
        "subject": "",
        "predicate": "",
        "object_claim": "",
    }
    
    # Find the main verb phrase
    verb_patterns = [
        r"(.+?)\s+(is|are|was|were|has|have|had|does|do|did|can|could|will|would|should|made of|composed of|causes?|cures?|proves?|confirms?|landed|discovered|invented|created)\s+(.+)",
    ]
    
    for pattern in verb_patterns:
        match = re.match(pattern, claim_lower, re.IGNORECASE)
        if match:
            parts["subject"] = match.group(1).strip()
            parts["predicate"] = match.group(2).strip()
            parts["object_claim"] = match.group(3).strip()
            break
    
    return parts


async def run_query_agent(
    claim: str,
    feedback: str = "",
    previous_queries: List[str] = None,
    iteration: int = 1,
) -> AsyncGenerator[Dict, None]:
    """
    Main entry point. Generates search queries and yields SSE events.
    Returns the final list of queries via the last event.
    
    Args:
        claim: The claim to verify
        feedback: Critic's feedback from previous iteration (if looping)
        previous_queries: Queries already used in prior iterations (to avoid repeats)
        iteration: Current iteration number (1-based)
    """
    logger.info("🔍 QueryAgent: Starting query expansion (iteration %d) for: '%s'", iteration, claim)
    
    yield {
        "type": "agent_status",
        "agent": "QueryAgent",
        "status": "running",
        "message": f"{'Decomposing claim and extracting keywords...' if iteration == 1 else f'Iteration {iteration}: Generating targeted queries from Critic feedback...'}"
    }
    
    # Step 1: Decompose the claim
    decomposition = _decompose_claim(claim)
    
    # Step 2: Extract keywords
    keywords = _extract_keywords(claim, top_n=8)
    
    # Step 3: Expand with synonyms
    expanded = _expand_synonyms(keywords)
    keywords_str = " ".join(keywords[:5])
    expanded_str = " ".join(expanded[:6])
    
    yield {
        "type": "agent_status",
        "agent": "QueryAgent",
        "status": "running",
        "message": f"Extracted {len(keywords)} keywords, expanded to {len(expanded)} with synonyms"
    }
    
    # Step 4: Generate queries
    all_queries = []
    prev_set = set(q.lower().strip() for q in (previous_queries or []))
    
    from utils.agents.llm_utils import get_nvidia_client, DEFAULT_MODEL
    client = get_nvidia_client()
    
    if client:
        try:
            logger.info("🔍 QueryAgent: Running Nvidia NIM Query Expansion")
            system_prompt = (
                "You are an expert query expansion agent for a multi-agent deep research fact-checking system.\n"
                "Your goal is to verify a claim by generating targeted, adversarial, and high-quality search queries.\n"
                "You must output ONLY a valid JSON array of objects, where each object has keys:\n"
                "  - 'query': the query string\n"
                "  - 'type': 'support' (queries verifying or proving the claim), "
                "  'debunk' (queries looking for refutations, snopes, fact checks, hoaxes), "
                "  or 'neutral' (looking for general context, definitions, statistics).\n"
                "Generate between 5 and 10 queries.\n"
                "Do NOT repeat any of the previously used queries.\n"
                "Return ONLY the JSON array. Do not wrap it in markdown code blocks."
            )
            
            user_prompt = f"Claim to verify: '{claim}'\n"
            if feedback and iteration > 1:
                user_prompt += f"Critic feedback / research gaps to address: '{feedback}'\n"
            if previous_queries:
                user_prompt += f"Previously used queries (do not repeat): {previous_queries}\n"
            
            import asyncio
            completion = await asyncio.to_thread(
                client.chat.completions.create,
                model=DEFAULT_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.2,
                max_tokens=1000
            )
            response_text = completion.choices[0].message.content.strip()
            
            # Clean markdown code fences if present
            if response_text.startswith("```"):
                response_text = response_text.split("\n", 1)[1] if "\n" in response_text else response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            import json
            parsed = json.loads(response_text)
            if isinstance(parsed, list):
                for item in parsed:
                    if "query" in item and "type" in item:
                        all_queries.append({
                            "query": item["query"],
                            "type": item["type"]
                        })
        except Exception as e:
            logger.error("🔍 QueryAgent: Nvidia NIM failed, falling back to algorithmic. Error: %s", e)
            all_queries = []

    if not all_queries:
        # Algorithmic Mode Fallback
        if feedback and iteration > 1:
            # ══════════════════════════════════════════════════════════
            # FEEDBACK-DRIVEN QUERY GENERATION (Iterations 2+)
            # ══════════════════════════════════════════════════════════
            # The Critic told us what's missing. Generate targeted queries.
            
            feedback_lower = feedback.lower()
            
            if "contradict" in feedback_lower or "debunk" in feedback_lower:
                # Need more debunking evidence
                debunk_focused = [
                    f"{claim} false debunked fact check",
                    f"{keywords_str} hoax misinformation snopes",
                    f"{keywords_str} myth incorrect false claim",
                    f'"{keywords_str}" site:snopes.com OR site:politifact.com',
                    f"{keywords_str} experts disagree disproven",
                ]
                for q in debunk_focused:
                    all_queries.append({"query": q, "type": "debunk"})
            
            if "support" in feedback_lower or "confirm" in feedback_lower:
                # Need more supporting evidence
                support_focused = [
                    f"{claim} confirmed verified evidence",
                    f"{keywords_str} official statement confirmed",
                    f"{keywords_str} scientific evidence proof",
                    f'"{keywords_str}" site:reuters.com OR site:apnews.com',
                    f"{keywords_str} research study confirms",
                ]
                for q in support_focused:
                    all_queries.append({"query": q, "type": "support"})
            
            if "authority" in feedback_lower or "gov" in feedback_lower or "edu" in feedback_lower:
                # Need high-authority sources
                authority_focused = [
                    f"{keywords_str} site:gov",
                    f"{keywords_str} site:edu research",
                    f"{keywords_str} site:who.int OR site:cdc.gov",
                    f"{keywords_str} site:bbc.com OR site:reuters.com",
                    f"{keywords_str} peer reviewed journal",
                ]
                for q in authority_focused:
                    all_queries.append({"query": q, "type": "neutral"})
            
            # Always add a few re-phrased general queries
            all_queries.append({"query": f"is it true that {claim}", "type": "neutral"})
            all_queries.append({"query": f"fact check {keywords_str}", "type": "debunk"})
            
        else:
            # ══════════════════════════════════════════════════════════
            # STANDARD QUERY GENERATION (Iteration 1)
            # ══════════════════════════════════════════════════════════
            
            # Supporting queries
            for template in SUPPORT_TEMPLATES:
                q = template.format(claim=claim, keywords=keywords_str)
                all_queries.append({"query": q, "type": "support"})
            
            # Debunking queries (CRITICAL for accuracy)
            for template in DEBUNK_TEMPLATES:
                q = template.format(claim=claim, keywords=keywords_str)
                all_queries.append({"query": q, "type": "debunk"})
            
            # Neutral/context queries
            for template in NEUTRAL_TEMPLATES:
                q = template.format(keywords=expanded_str)
                all_queries.append({"query": q, "type": "neutral"})
    
    # Deduplicate AND remove queries used in previous iterations
    seen = set()
    unique_queries = []
    for qobj in all_queries:
        q_norm = qobj["query"].lower().strip()
        if q_norm not in seen and q_norm not in prev_set:
            seen.add(q_norm)
            unique_queries.append(qobj)
    
    # Stream each generated query
    for qobj in unique_queries:
        yield {
            "type": "query_generated",
            "query": qobj["query"],
            "query_type": qobj["type"],
        }
    
    logger.info("🔍 QueryAgent: Generated %d unique queries (%d support, %d debunk, %d neutral)",
                len(unique_queries),
                sum(1 for q in unique_queries if q["type"] == "support"),
                sum(1 for q in unique_queries if q["type"] == "debunk"),
                sum(1 for q in unique_queries if q["type"] == "neutral"))
    
    yield {
        "type": "agent_status",
        "agent": "QueryAgent",
        "status": "complete",
        "message": f"Generated {len(unique_queries)} adversarial search queries (iteration {iteration})",
        "result": {
            "queries": unique_queries,
            "keywords": keywords,
            "expanded_keywords": list(expanded),
            "decomposition": decomposition,
        }
    }
