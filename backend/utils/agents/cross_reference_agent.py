"""
CrossReferenceAgent — Agent 3 of Multi-Agent Deep Research
============================================================
The core intelligence engine. Determines if evidence supports or
contradicts a claim using TF-IDF semantic similarity analysis.

Key Innovation: Instead of checking for the word "false", this agent
compares the SEMANTIC MEANING of the claim vs the evidence.
If evidence discusses the same topic but with different key terms,
it's a CONTRADICTION. If matching terms → SUPPORT. If different
topic entirely → IRRELEVANT.

Zero LLM. Pure algorithmic NLP.
"""

import re
import logging
import math
from typing import List, Dict, Tuple, AsyncGenerator
from collections import Counter

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from nltk.tokenize import sent_tokenize
from textblob import TextBlob

logger = logging.getLogger("TruthLensAI.CrossRefAgent")

# Stop words to ignore when comparing semantic content
STOP_WORDS = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "shall", "can", "need", "dare", "ought",
    "used", "to", "of", "in", "for", "on", "with", "at", "by", "from",
    "as", "into", "through", "during", "before", "after", "above", "below",
    "between", "out", "off", "over", "under", "again", "further", "then",
    "once", "that", "this", "these", "those", "it", "its", "he", "she",
    "they", "them", "their", "we", "our", "you", "your", "and", "but",
    "or", "nor", "not", "so", "very", "just", "about", "also", "than",
    "more", "most", "other", "some", "such", "no", "only", "same",
    "how", "what", "which", "who", "whom", "when", "where", "why",
    "all", "each", "every", "both", "few", "many", "several", "much",
    "according", "said", "says", "told", "new", "like", "well",
}


def _extract_content_words(text: str) -> List[str]:
    """Extract meaningful content words from text (no stop words)."""
    words = re.findall(r'\b[a-zA-Z]{3,}\b', text.lower())
    return [w for w in words if w not in STOP_WORDS]


def _extract_key_terms(text: str, top_n: int = 15) -> List[str]:
    """Extract the most important terms from a text using term frequency."""
    words = _extract_content_words(text)
    if not words:
        return []
    counter = Counter(words)
    # Return the most frequent meaningful words
    return [word for word, count in counter.most_common(top_n)]


def _topic_overlap(claim_terms: List[str], evidence_terms: List[str]) -> float:
    """
    Compute topic overlap between claim and evidence.
    Returns 0.0 (completely different topic) to 1.0 (exact same topic).
    """
    if not claim_terms or not evidence_terms:
        return 0.0
    
    claim_set = set(claim_terms)
    evidence_set = set(evidence_terms)
    
    intersection = claim_set & evidence_set
    union = claim_set | evidence_set
    
    # Jaccard similarity
    return len(intersection) / max(len(union), 1)


def _semantic_stance(claim: str, evidence_text: str, claim_key_terms: List[str]) -> Tuple[str, float, str]:
    """
    Determine the semantic stance of evidence relative to the claim.
    
    Returns:
        stance: "SUPPORTS", "CONTRADICTS", or "IRRELEVANT"
        confidence: 0.0 to 1.0
        reason: Human-readable explanation
    """
    if not evidence_text or len(evidence_text.strip()) < 20:
        return "IRRELEVANT", 0.0, "Evidence text too short"
    
    evidence_key_terms = _extract_key_terms(evidence_text, top_n=20)
    
    # Step 1: Check topic relevance
    topic_score = _topic_overlap(claim_key_terms, evidence_key_terms)
    
    if topic_score < 0.05:
        return "IRRELEVANT", topic_score, "Evidence discusses a completely different topic"
    
    # Step 2: Compute TF-IDF cosine similarity
    try:
        vectorizer = TfidfVectorizer(stop_words='english', max_features=500)
        tfidf_matrix = vectorizer.fit_transform([claim, evidence_text])
        sim_score = float(cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:2])[0][0])
    except Exception:
        sim_score = topic_score
    
    # Step 3: Check for explicit contradiction markers
    evidence_lower = evidence_text.lower()
    
    # Strong contradiction signals
    contradiction_phrases = [
        "is not true", "is false", "is a myth", "is a hoax", "has been debunked",
        "no evidence", "no scientific evidence", "not supported by evidence",
        "misinformation", "disinformation", "conspiracy theory",
        "fact check: false", "rating: false", "verdict: false",
        "there is no", "does not", "cannot", "is incorrect",
        "has been disproven", "was debunked", "experts say no",
        "scientists disagree", "no proof", "unfounded", "baseless",
        "misleading", "inaccurate", "fabricated",
    ]
    
    # Strong support signals
    support_phrases = [
        "is true", "is correct", "has been confirmed", "is verified",
        "evidence shows", "evidence suggests", "studies confirm",
        "scientists confirm", "experts agree", "research shows",
        "fact check: true", "rating: true", "verdict: true",
        "successfully", "confirmed", "verified", "proven",
        "according to official", "officially announced",
    ]
    
    contradiction_hits = sum(1 for p in contradiction_phrases if p in evidence_lower)
    support_hits = sum(1 for p in support_phrases if p in evidence_lower)
    
    # Step 4: Semantic mismatch detection (the key innovation)
    # If the evidence talks about the same SUBJECT but describes it with
    # fundamentally different ATTRIBUTES, it's a semantic contradiction.
    # Example: Claim says "Moon made of cheese", evidence says "Moon made of rock"
    
    claim_content = set(_extract_content_words(claim))
    evidence_content = set(_extract_content_words(evidence_text[:2000]))
    
    # Find which claim terms are NOT present in evidence
    claim_unique = claim_content - evidence_content
    # Find which evidence terms replace claim terms (same topic, different details)
    evidence_unique = evidence_content - claim_content
    
    # If the topic overlaps but the core assertion terms differ significantly
    # AND the similarity is moderate (not high, not low) → semantic contradiction
    semantic_mismatch = len(claim_unique) / max(len(claim_content), 1)
    
    # Step 5: Determine final stance
    if contradiction_hits > support_hits and contradiction_hits >= 1:
        confidence = min(1.0, 0.5 + contradiction_hits * 0.15)
        return "CONTRADICTS", confidence, f"Found {contradiction_hits} explicit contradiction markers"
    
    if support_hits > contradiction_hits and support_hits >= 1:
        confidence = min(1.0, 0.5 + support_hits * 0.15)
        return "SUPPORTS", confidence, f"Found {support_hits} explicit support markers"
    
    # No explicit markers — use semantic analysis
    if topic_score >= 0.1 and sim_score >= 0.15:
        # Same topic with reasonable similarity
        if semantic_mismatch > 0.6:
            # Many claim terms are absent from evidence → likely contradiction
            return "CONTRADICTS", min(0.7, sim_score), f"Same topic but core claim terms absent from evidence (mismatch: {semantic_mismatch:.0%})"
        else:
            return "SUPPORTS", min(0.8, sim_score), f"Topic overlap with matching key terms (similarity: {sim_score:.0%})"
    
    if topic_score < 0.1:
        return "IRRELEVANT", topic_score, "Low topic relevance"
    
    # Borderline — default to neutral/irrelevant rather than false positive
    return "IRRELEVANT", sim_score, "Insufficient semantic signal to determine stance"


def _extract_best_quotes(claim: str, content: str, max_quotes: int = 3) -> List[Tuple[str, float]]:
    """Extract the most relevant sentences from content using TF-IDF."""
    if not content.strip():
        return []
    
    try:
        sentences = sent_tokenize(content)
    except Exception:
        sentences = [s.strip() for s in re.split(r'[.!?]+', content) if s.strip()]
    
    # Filter short/garbage sentences
    valid = [s for s in sentences if 8 <= len(s.split()) <= 60]
    if not valid:
        return []
    
    try:
        corpus = [claim] + valid
        vectorizer = TfidfVectorizer(stop_words='english', max_features=300)
        tfidf = vectorizer.fit_transform(corpus)
        scores = cosine_similarity(tfidf[0:1], tfidf[1:]).flatten()
        
        scored = [(valid[i], float(scores[i])) for i in range(len(valid))]
        scored.sort(key=lambda x: x[1], reverse=True)
        
        # Lower threshold to 0.05 (instead of 0.15) to allow LLM to handle vocabulary mismatches
        return [s for s in scored if s[1] > 0.05][:max_quotes]
    except Exception:
        return []


async def run_cross_reference_agent(
    claim: str,
    documents: List[Dict],
    keywords: List[str]
) -> AsyncGenerator[Dict, None]:
    """
    Analyzes each document against the claim using semantic stance detection.
    Yields SSE events for each piece of evidence analyzed.
    """
    logger.info("⚖️ CrossRefAgent: Analyzing %d documents against claim", len(documents))
    
    yield {
        "type": "agent_status",
        "agent": "CrossRefAgent",
        "status": "running",
        "message": f"Cross-referencing {len(documents)} documents against claim..."
    }
    
    # Pre-compute claim key terms
    claim_key_terms = _extract_key_terms(claim, top_n=15)
    
    evidence_chain = []
    stats = {"supports": 0, "contradicts": 0, "irrelevant": 0}
    from utils.agents.llm_utils import get_nvidia_client, DEFAULT_MODEL
    client = get_nvidia_client()
    import asyncio
    
    semaphore = asyncio.Semaphore(10)

    async def analyze_single_doc(idx, doc):
        async with semaphore:
            content = doc.get("content", "")
            if not content or len(content) < 50:
                return None

            # Extract best quotes from this document
            quotes = _extract_best_quotes(claim, content, max_quotes=2)
            if not quotes:
                return {"type": "skip", "doc": doc}

            analyzed = False
            evidence = None
            event = None

            if client:
                try:
                    snippet = "\n".join([q[0] for q in quotes])
                    system_prompt = (
                        "You are an expert fact-checking stance detector. Your job is to determine whether a given text snippet "
                        "SUPPORTS, CONTRADICTS, or is IRRELEVANT to a claim.\n"
                        "You must output ONLY a valid JSON object with the following keys:\n"
                        "  - 'stance': 'SUPPORTS', 'CONTRADICTS', or 'IRRELEVANT'\n"
                        "  - 'confidence': a float between 0.0 and 1.0 representing your confidence in this classification\n"
                        "  - 'reason': a short, one-sentence explanation of why the text supports, contradicts, or is irrelevant to the claim.\n"
                        "  - 'best_quote': the exact phrase or sentence from the text snippet that best demonstrates this stance (or empty string if irrelevant).\n"
                        "Return ONLY the raw JSON object. Do not wrap it in markdown code blocks."
                    )
                    user_prompt = (
                        f"Claim: '{claim}'\n"
                        f"Text snippet from source:\n\"\"\"\n{snippet}\n\"\"\""
                    )

                    # Make the blocking API call concurrent via a thread pool
                    completion = await asyncio.to_thread(
                        client.chat.completions.create,
                        model=DEFAULT_MODEL,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt}
                        ],
                        temperature=0.1,
                        max_tokens=400
                    )
                    response_text = completion.choices[0].message.content.strip()
                    if response_text.startswith("```"):
                        response_text = response_text.split("\n", 1)[1] if "\n" in response_text else response_text[3:]
                    if response_text.endswith("```"):
                        response_text = response_text[:-3]
                    response_text = response_text.strip()

                    import json
                    parsed = json.loads(response_text)

                    stance = parsed.get("stance", "IRRELEVANT")
                    confidence = parsed.get("confidence", 0.5)
                    reason = parsed.get("reason", "NIM analysis")
                    best_quote = parsed.get("best_quote", "")

                    if not best_quote and quotes:
                        best_quote = quotes[0][0]

                    quote_score = quotes[0][1]
                    sentiment = TextBlob(best_quote).sentiment.polarity

                    evidence = {
                        "source_name": doc.get("title") or doc.get("domain", ""),
                        "source_url": doc.get("url", ""),
                        "domain": doc.get("domain", ""),
                        "domain_authority": doc.get("authority", 0.4),
                        "quality_score": doc.get("quality_score", 0.5),
                        "bm25_score": round(doc.get("_rank_score", 0), 2),
                        "tfidf_similarity": round(quote_score, 3),
                        "relevant_quote": best_quote,
                        "supports_claim": stance == "SUPPORTS",
                        "contradicts_claim": stance == "CONTRADICTS",
                        "is_irrelevant": stance == "IRRELEVANT",
                        "stance": stance,
                        "stance_confidence": round(confidence, 2),
                        "stance_reason": reason,
                        "sentiment": round(sentiment, 2),
                    }

                    event = {
                        "type": "evidence_analyzed",
                        "source": doc.get("domain", ""),
                        "url": doc.get("url", ""),
                        "quote": best_quote[:200],
                        "stance": stance,
                        "similarity": round(quote_score, 2),
                        "confidence": round(confidence, 2),
                        "reason": reason,
                        "authority": doc.get("authority", 0.4),
                    }
                    analyzed = True
                except Exception as e:
                    logger.error("⚖️ CrossRefAgent: Nvidia NIM failed on document, falling back to algorithmic. Error: %s", e)
                    analyzed = False

        if not analyzed:
            # Algorithmic mode fallback
            best_evidence = None
            best_event = None
            
            for quote_text, quote_score in quotes:
                stance, confidence, reason = _semantic_stance(claim, quote_text, claim_key_terms)
                doc_stance, doc_confidence, doc_reason = _semantic_stance(claim, content[:3000], claim_key_terms)
                
                if doc_stance == "CONTRADICTS" and stance != "CONTRADICTS":
                    stance = "CONTRADICTS"
                    confidence = doc_confidence
                    reason = doc_reason
                
                sentiment = TextBlob(quote_text).sentiment.polarity
                
                ev = {
                    "source_name": doc.get("title") or doc.get("domain", ""),
                    "source_url": doc.get("url", ""),
                    "domain": doc.get("domain", ""),
                    "domain_authority": doc.get("authority", 0.4),
                    "quality_score": doc.get("quality_score", 0.5),
                    "bm25_score": round(doc.get("_rank_score", 0), 2),
                    "tfidf_similarity": round(quote_score, 3),
                    "relevant_quote": quote_text,
                    "supports_claim": stance == "SUPPORTS",
                    "contradicts_claim": stance == "CONTRADICTS",
                    "is_irrelevant": stance == "IRRELEVANT",
                    "stance": stance,
                    "stance_confidence": round(confidence, 2),
                    "stance_reason": reason,
                    "sentiment": round(sentiment, 2),
                }
                
                evt = {
                    "type": "evidence_analyzed",
                    "source": doc.get("domain", ""),
                    "url": doc.get("url", ""),
                    "quote": quote_text[:200],
                    "stance": stance,
                    "similarity": round(quote_score, 2),
                    "confidence": round(confidence, 2),
                    "reason": reason,
                    "authority": doc.get("authority", 0.4),
                }
                
                if not best_evidence or ev["stance"] != "IRRELEVANT":
                    best_evidence = ev
                    best_event = evt
            
            evidence = best_evidence
            event = best_event
            
        return {"type": "success", "evidence": evidence, "event": event, "doc": doc}

    # Queue all document analyses in parallel
    tasks = [analyze_single_doc(idx, doc) for idx, doc in enumerate(documents)]
    
    processed_count = 0
    for coro in asyncio.as_completed(tasks):
        res = await coro
        if not res:
            continue
        
        doc = res["doc"]
        if res["type"] == "skip":
            stats["irrelevant"] += 1
            continue
        
        evidence = res["evidence"]
        event = res["event"]
        
        if evidence and event:
            evidence_chain.append(evidence)
            stance = evidence["stance"]
            if stance == "SUPPORTS":
                stats["supports"] += 1
            elif stance == "CONTRADICTS":
                stats["contradicts"] += 1
            else:
                stats["irrelevant"] += 1
            
            yield event
            
        processed_count += 1
        yield {
            "type": "agent_status",
            "agent": "CrossRefAgent",
            "status": "running",
            "message": f"Analyzed {processed_count}/{len(documents)} documents. {stats['supports']} support, {stats['contradicts']} contradict, {stats['irrelevant']} irrelevant"
        }
    
    # Sort evidence: high authority + high similarity first
    evidence_chain.sort(
        key=lambda x: (x["domain_authority"] * x["tfidf_similarity"] * x["stance_confidence"]),
        reverse=True
    )
    
    # Keep top 30 most useful pieces
    evidence_chain = evidence_chain[:30]
    
    logger.info("⚖️ CrossRefAgent: Complete. %d supports, %d contradicts, %d irrelevant",
                stats["supports"], stats["contradicts"], stats["irrelevant"])
    
    yield {
        "type": "agent_status",
        "agent": "CrossRefAgent",
        "status": "complete",
        "message": f"Cross-referencing complete: {stats['supports']} support, {stats['contradicts']} contradict, {stats['irrelevant']} irrelevant",
        "result": {
            "evidence_chain": evidence_chain,
            "stats": stats,
        }
    }