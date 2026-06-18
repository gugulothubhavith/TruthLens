"""
TruthLens AI — Fake News Detector for Students
==============================================
An advanced AI-powered misinformation detection platform.

Architecture: 9-Stage Analysis Pipeline
  1. Article Text Extraction (Multi-engine with fallback)
  2. Source Credibility Database Lookup (200+ rated outlets)
  3. Domain Security & Trust Analysis (HTTPS, TLD, typosquatting)
  4. Linguistic Analysis (Readability, sentiment, clickbait, propaganda)
  5. Claim Extraction & Categorization (Gemini AI)
  6. Fact-Check via RSS (Snopes, PolitiFact, Reuters, AP, FullFact + 5 more — FREE)
  7. Live Web Verification (DuckDuckGo + Jina AI Reader — FREE, no key)
  8. Deep Tone & Bias Analysis (Gemini AI)
  9. Final Multi-Dimensional Verdict Synthesis (Gemini AI)

Endpoints:
  POST /api/analyze/url     — Analyze a news article by URL
  POST /api/analyze/text    — Analyze raw pasted text
  POST /api/analyze/batch   — Analyze multiple URLs at once
  GET  /api/health          — Service health check
  GET  /api/sources/lookup  — Look up a source in the credibility DB
  GET  /api/sources/stats   — Get source database statistics
  GET  /api/history         — Get analysis history (in-memory)

Run:
  uvicorn main:app --reload --port 8000
"""

import os
import time
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

from pathlib import Path

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from dotenv import load_dotenv

from utils.text_extractor import extract_article, extract_from_text
from utils.source_credibility import lookup_source, get_source_credibility_context, get_database_stats
from utils.domain_analyzer import analyze_domain
from utils.linguistic_analyzer import full_linguistic_analysis
from utils.free_factcheck import scan_factcheck_feeds
from utils.free_web_search import free_verify_claims
from utils.ai_analyzer import (
    extract_claims,
    analyze_tone,
    generate_final_verdict,
)
from utils.deep_research_agent import run_deep_research

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
# Tavily and Google Fact Check API keys removed — replaced with free alternatives

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("truthlens")

# Persisted analysis history (survives server restarts)
HISTORY_FILE = Path(__file__).resolve().parent / "analysis_history.json"
_analysis_history: list[dict] = []
_MAX_HISTORY = 100

if HISTORY_FILE.exists():
    try:
        import json
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            _analysis_history = json.load(f)
            logger.info(f"Loaded {len(_analysis_history)} historical analyses from disk.")
    except Exception as e:
        logger.error(f"Error loading history file: {e}")


# ---------------------------------------------------------------------------
# FastAPI App
# ---------------------------------------------------------------------------
app = FastAPI(
    title="TruthLens AI — Fake News Detector API",
    description=(
        "An advanced AI-powered misinformation detection platform for students. "
        "Combines source credibility databases, NLP linguistic analysis, domain security scanning, "
        "Google Fact Check database, live web verification, and Gemini AI reasoning to produce "
        "comprehensive, evidence-based credibility reports."
    ),
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve the frontend static files
_FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
if _FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(_FRONTEND_DIR)), name="static")


# ---------------------------------------------------------------------------
# Request / Response Models
# ---------------------------------------------------------------------------
class AnalyzeURLRequest(BaseModel):
    url: str = Field(..., description="The full URL of the news article to analyze.")


class AnalyzeTextRequest(BaseModel):
    text: str = Field(..., min_length=20, description="The raw article text to analyze")
    title: Optional[str] = Field(None, description="Optional article title")

class DeepResearchRequest(BaseModel):
    claim: str = Field(..., min_length=10, description="The claim or sentence to deep research")


class BatchAnalyzeRequest(BaseModel):
    urls: list[str] = Field(..., description="List of URLs to analyze (max 5).", max_length=5)


class SourceLookupRequest(BaseModel):
    domain: str = Field(..., description="Domain name or URL to look up.")


class AnalysisResponse(BaseModel):
    """Full analysis response."""
    success: bool
    analysis_id: str = ""
    processing_time_seconds: float = 0.0
    analyzed_at: str = ""

    # --- Article Info ---
    article_url: str = ""
    article_title: str = ""
    article_author: str = ""
    article_source_domain: str = ""
    article_publish_date: str = ""
    article_word_count: int = 0
    extraction_quality: float = 0.0
    extraction_engine: str = ""

    # --- Credibility Verdict ---
    credibility_score: float = 0.0
    credibility_label: str = ""
    credibility_breakdown: Optional[dict] = None
    summary: str = ""
    detailed_explanation: str = ""
    recommendation: str = ""
    media_literacy_tip: str = ""
    share_verdict: str = ""

    # --- Detailed Analysis Layers ---
    claims_analysis: list = []
    tone_analysis: Optional[dict] = None
    source_credibility: Optional[dict] = None
    domain_analysis: Optional[dict] = None
    linguistic_analysis: Optional[dict] = None
    source_reliability: str = ""

    # --- Evidence ---
    fact_check_results: list = []
    web_search_results: list = []
    similar_debunked_articles: list = []

    # --- Pipeline Info ---
    pipeline_stages_completed: list = []

    error: str = ""


# ---------------------------------------------------------------------------
# API Endpoints
# ---------------------------------------------------------------------------
@app.get("/", tags=["General"])
async def root():
    """Serve the frontend UI or return API info."""
    index_file = _FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {
        "name": "TruthLens AI — Fake News Detector",
        "version": "2.0.0",
        "tagline": "AI-powered misinformation detection for students",
        "pipeline": "9-stage analysis (extraction → source DB → domain scan → NLP → claims → fact-check → web search → tone → verdict)",
        "endpoints": {
            "POST /api/analyze/url": "Analyze a news article by URL",
            "POST /api/analyze/text": "Analyze raw text",
            "POST /api/analyze/batch": "Analyze multiple URLs (max 5)",
            "GET  /api/health": "Health check & service status",
            "GET  /api/sources/lookup?domain=": "Look up source credibility",
            "GET  /api/sources/stats": "Source database statistics",
            "GET  /api/history": "View past analyses",
            "GET  /docs": "Interactive API documentation (Swagger UI)",
        },
    }


@app.get("/api/health", tags=["General"])
async def health_check():
    return {
        "status": "healthy" if GEMINI_API_KEY else "degraded",
        "version": "2.0.0",
        "services": {
            "gemini_api": "configured" if GEMINI_API_KEY else "⚠ MISSING — Add GEMINI_API_KEY to .env",
            "rss_factcheck": "ready",    # Snopes, PolitiFact, Reuters, AP, FullFact + 5 more
            "web_search":    "ready",    # DuckDuckGo + Jina AI Reader (no key needed)
            "text_extractor": "ready",
            "source_credibility_db": "ready",
            "domain_analyzer": "ready",
            "linguistic_analyzer": "ready",
        },
        "source_database": get_database_stats(),
        "history_count": len(_analysis_history),
    }


@app.get("/api/sources/lookup", tags=["Sources"])
async def source_lookup(domain: str):
    """Look up a news source in the credibility database."""
    context = get_source_credibility_context(domain)
    return context


@app.get("/api/sources/stats", tags=["Sources"])
async def source_stats():
    """Get statistics about the source credibility database."""
    return get_database_stats()


@app.get("/api/history", tags=["History"])
async def get_history(limit: int = 20):
    """Get the most recent analysis results."""
    return {
        "total": len(_analysis_history),
        "showing": min(limit, len(_analysis_history)),
        "results": _analysis_history[-limit:][::-1],  # Most recent first
    }


import asyncio
from fastapi.responses import StreamingResponse
import json

@app.post("/api/deep-research", tags=["Analysis"])
async def deep_research(request: DeepResearchRequest):
    """Run a 100% free, 0-API-key algorithmic deep research on a single claim."""
    try:
        report = await run_deep_research(request.claim)
        return report
    except Exception as e:
        logger.error("Deep Research failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/deep-research/stream", tags=["Analysis"])
async def deep_research_stream(request: DeepResearchRequest):
    """Streams live deep research events using Server-Sent Events (SSE)."""
    async def event_generator():
        try:
            from utils.deep_research_agent import run_deep_research_stream
            
            claim = request.claim.strip()
            # If input is a URL, extract article title first
            if claim.startswith("http://") or claim.startswith("https://"):
                yield f"data: {json.dumps({'type': 'status', 'message': '📄 Stage 1: Extracting article headline from URL...'})}\n\n"
                from utils.text_extractor import extract_article
                extraction = extract_article(claim)
                if extraction.success and extraction.title:
                    claim = extraction.title
                    msg = f'✅ Extracted headline: "{claim}"'
                    yield f"data: {json.dumps({'type': 'status', 'message': msg})}\n\n"
                else:
                    # Fallback to domain name or url if extraction failed
                    from urllib.parse import urlparse
                    parsed = urlparse(claim)
                    fallback_netloc = parsed.netloc or claim
                    claim = f"News published on {fallback_netloc}"
                    msg = f'⚠️ Headline extraction failed. Using fallback: "{claim}"'
                    yield f"data: {json.dumps({'type': 'status', 'message': msg})}\n\n"
            
            async for event in run_deep_research_stream(claim):
                # SSE format: data: {"type": ...}\n\n
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as e:
            logger.error("Deep Research stream failed: %s", e, exc_info=True)
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
            
    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/analyze/url", response_model=AnalysisResponse, tags=["Analysis"])
async def analyze_url(request: AnalyzeURLRequest):
    """Analyze a news article by URL — runs the full 9-stage pipeline."""
    start_time = time.time()

    if not GEMINI_API_KEY:
        raise HTTPException(status_code=500, detail="GEMINI_API_KEY is not configured in .env")

    # --- Stage 1: Extract Article Text ---
    logger.info("=" * 70)
    logger.info("🔬 TRUTHLENS AI ANALYSIS STARTED")
    logger.info("=" * 70)
    logger.info("STAGE 1/9: Extracting article from URL: %s", request.url)

    extraction = extract_article(request.url)
    if not extraction.success:
        return AnalysisResponse(
            success=False,
            processing_time_seconds=round(time.time() - start_time, 2),
            article_url=request.url,
            error=extraction.error,
            pipeline_stages_completed=["extraction_failed"],
        )

    logger.info("  ✓ Extracted %d words (engine: %s, quality: %.2f)",
                extraction.word_count, extraction.extraction_engine, extraction.quality_score)

    result = _run_full_pipeline(
        article_text=extraction.text,
        title=extraction.title,
        author=extraction.author,
        source_domain=extraction.source_domain,
        publish_date=extraction.publish_date,
        word_count=extraction.word_count,
        extraction_quality=extraction.quality_score,
        extraction_engine=extraction.extraction_engine,
        article_url=request.url,
        start_time=start_time,
    )

    # Save to history
    _save_to_history(result)
    return result


@app.post("/api/analyze/text", response_model=AnalysisResponse, tags=["Analysis"])
async def analyze_text(request: AnalyzeTextRequest):
    """Analyze raw article text directly (paste text instead of URL)."""
    start_time = time.time()

    if not GEMINI_API_KEY:
        raise HTTPException(status_code=500, detail="GEMINI_API_KEY is not configured in .env")

    extraction = extract_from_text(request.text)
    if not extraction.success:
        return AnalysisResponse(
            success=False,
            processing_time_seconds=round(time.time() - start_time, 2),
            error=extraction.error,
        )

    result = _run_full_pipeline(
        article_text=extraction.text,
        title=request.title or "",
        author="",
        source_domain="user_provided",
        publish_date="",
        word_count=extraction.word_count,
        extraction_quality=extraction.quality_score,
        extraction_engine="direct_input",
        article_url="direct_text_input",
        start_time=start_time,
    )

    _save_to_history(result)
    return result


@app.post("/api/analyze/batch", tags=["Analysis"])
async def batch_analyze(request: BatchAnalyzeRequest):
    """Analyze multiple URLs at once (max 5)."""
    if len(request.urls) > 5:
        raise HTTPException(status_code=400, detail="Maximum 5 URLs per batch request.")

    results = []
    for url in request.urls:
        try:
            single_request = AnalyzeURLRequest(url=url)
            result = await analyze_url(single_request)
            results.append(result.model_dump())
        except Exception as exc:
            results.append({
                "success": False,
                "article_url": url,
                "error": str(exc),
            })

    return {
        "total": len(results),
        "results": results,
    }


# ---------------------------------------------------------------------------
# Core 9-Stage Analysis Pipeline
# ---------------------------------------------------------------------------
def _run_full_pipeline(
    article_text: str,
    title: str,
    author: str,
    source_domain: str,
    publish_date: str,
    word_count: int,
    extraction_quality: float,
    extraction_engine: str,
    article_url: str,
    start_time: float,
) -> AnalysisResponse:
    """
    The complete 9-stage analysis pipeline.
    Each stage feeds data into the next, culminating in a comprehensive verdict.
    """
    stages_completed = ["text_extraction"]

    # --- Stage 2: Source Credibility Database ---
    logger.info("STAGE 2/9: Looking up source in credibility database...")
    source_cred_data = {}
    if source_domain and source_domain != "user_provided":
        source_cred_data = get_source_credibility_context(source_domain)
        if source_cred_data.get("known_source"):
            logger.info("  ✓ Found: %s (score: %s, bias: %s)",
                        source_cred_data.get("name"), source_cred_data.get("credibility_score"),
                        source_cred_data.get("bias_direction"))
            # Early exit for satire sites
            if source_cred_data.get("is_satire"):
                logger.info("  🎭 SATIRE DETECTED — Short-circuiting analysis")
                return _build_satire_response(article_url, title, source_domain, source_cred_data, start_time)
        else:
            logger.info("  ⚠ Source not in database — unknown credibility")
    stages_completed.append("source_credibility_lookup")

    # --- Stage 3: Domain Security Analysis ---
    logger.info("STAGE 3/9: Analyzing domain security & trust...")
    domain_data = {}
    if article_url and article_url != "direct_text_input":
        domain_result = analyze_domain(article_url)
        domain_data = domain_result.to_dict()
        logger.info("  ✓ Domain trust: %.2f (%s) | HTTPS: %s | TLD: %s",
                    domain_result.overall_trust_score, domain_result.trust_level,
                    domain_result.is_https, domain_result.tld)
    stages_completed.append("domain_security_analysis")

    # --- Stage 4: Linguistic Analysis (NLP) ---
    logger.info("STAGE 4/9: Running linguistic analysis (readability, sentiment, propaganda)...")
    ling_report = full_linguistic_analysis(article_text, title)
    ling_data = ling_report.to_dict()
    readability = ling_data.get("readability", {})
    sentiment = ling_data.get("sentiment", {})
    clickbait = ling_data.get("clickbait", {})
    propaganda = ling_data.get("propaganda", {})
    logger.info("  ✓ Readability: Grade %.1f (%s) | Sentiment: %s | Clickbait: %.2f | Propaganda: %s",
                readability.get("flesch_kincaid_grade", 0), readability.get("reading_level", "?"),
                sentiment.get("polarity", "?"), clickbait.get("clickbait_score", 0),
                propaganda.get("risk_level", "?"))
    stages_completed.append("linguistic_analysis")

    # --- Stage 5: Claim Extraction (Gemini) ---
    logger.info("STAGE 5/9: Extracting and categorizing claims with Gemini AI...")
    claims = extract_claims(article_text, GEMINI_API_KEY)
    logger.info("  ✓ Extracted %d categorized claims", len(claims))
    stages_completed.append("claim_extraction")

    # --- Stage 6 & 7: Deep Research (Algorithmic Multi-Engine & Fact-Check) ---
    logger.info("STAGE 6 & 7/9: Running Deep Research on top claims...")
    fact_check_data = []
    web_search_data = []
    if claims:
        claim_texts = [c.get("claim", c) if isinstance(c, dict) else str(c) for c in claims][:3] # Limit to top 3 claims
        
        import asyncio
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=3) as ex:
            reports = list(ex.map(lambda c: asyncio.run(run_deep_research(c)), claim_texts))
            
        for r in reports:
            # map fact_check_matches
            for fc in r.get("fact_check_matches", []):
                fact_check_data.append({
                    "claim_reviewed": r["claim"],
                    "verdict": fc["verdict"],
                    "publisher": fc["org"],
                    "url": fc["url"]
                })
            
            # map evidence_chain
            for ev in r.get("evidence_chain", []):
                web_search_data.append({
                    "title": ev["source_name"],
                    "url": ev["source_url"],
                    "snippet": ev["relevant_quote"] + (" [SUPPORTS]" if ev["supports_claim"] else (" [CONTRADICTS]" if ev["contradicts_claim"] else "")),
                    "score": ev["tfidf_similarity"]
                })
                
        logger.info("  ✓ Deep Research completed. Found %d fact-checks and %d evidence snippets.", len(fact_check_data), len(web_search_data))
    else:
        logger.info("  ⚠ Skipped (no claims extracted)")
    stages_completed.append("deep_research_algorithmic")

    # --- Stage 8: Deep Tone & Bias Analysis (Gemini) ---
    logger.info("STAGE 8/9: Deep tone, bias & manipulation analysis with Gemini AI...")
    tone = analyze_tone(article_text, title, GEMINI_API_KEY)
    tone_dict = tone.to_dict()
    logger.info("  ✓ Tone: %s | Bias: %s | Clickbait: %.2f | Propaganda techniques: %d",
                tone.overall_tone, tone.bias_direction, tone.clickbait_score,
                len(tone.propaganda_techniques))
    stages_completed.append("tone_bias_analysis")

    # --- Stage 9: Final Multi-Dimensional Verdict (Gemini) ---
    logger.info("STAGE 9/9: Synthesizing final credibility verdict with Gemini AI...")
    verdict = generate_final_verdict(
        article_text=article_text,
        title=title,
        source_domain=source_domain,
        author=author,
        claims=claims,
        fact_check_results=fact_check_data,
        web_search_results=web_search_data,
        tone_analysis=tone_dict,
        source_credibility=source_cred_data,
        domain_analysis=domain_data,
        linguistic_analysis=ling_data,
        api_key=GEMINI_API_KEY,
    )
    stages_completed.append("final_verdict_synthesis")

    processing_time = round(time.time() - start_time, 2)
    analysis_id = str(uuid.uuid4())[:8]

    logger.info("=" * 70)
    logger.info("✅ ANALYSIS COMPLETE [%s]", analysis_id)
    logger.info("   Score: %.1f/100 (%s) | Share: %s | Time: %.2fs",
                verdict.credibility_score, verdict.credibility_label,
                verdict.share_verdict, processing_time)
    logger.info("=" * 70)

    return AnalysisResponse(
        success=verdict.success,
        analysis_id=analysis_id,
        processing_time_seconds=processing_time,
        analyzed_at=datetime.now(timezone.utc).isoformat(),

        # Article Info
        article_url=article_url,
        article_title=title,
        article_author=author,
        article_source_domain=source_domain,
        article_publish_date=publish_date,
        article_word_count=word_count,
        extraction_quality=round(extraction_quality, 2),
        extraction_engine=extraction_engine,

        # Credibility Verdict
        credibility_score=verdict.credibility_score,
        credibility_label=verdict.credibility_label,
        credibility_breakdown=verdict.credibility_breakdown,
        summary=verdict.summary,
        detailed_explanation=verdict.detailed_explanation,
        recommendation=verdict.recommendation,
        media_literacy_tip=verdict.media_literacy_tip,
        share_verdict=verdict.share_verdict,

        # Detailed Layers
        claims_analysis=[c.to_dict() if hasattr(c, 'to_dict') else c for c in verdict.claims],
        tone_analysis=verdict.tone_analysis,
        source_credibility=source_cred_data,
        domain_analysis=domain_data,
        linguistic_analysis=ling_data,
        source_reliability=verdict.source_reliability,

        # Evidence
        fact_check_results=fact_check_data,
        web_search_results=web_search_data,
        similar_debunked_articles=verdict.similar_debunked_articles,

        # Pipeline Info
        pipeline_stages_completed=stages_completed,

        error=verdict.error,
    )


def _build_satire_response(
    article_url: str, title: str, source_domain: str,
    source_cred: dict, start_time: float
) -> AnalysisResponse:
    """Quick response for detected satire sites."""
    return AnalysisResponse(
        success=True,
        analysis_id=str(uuid.uuid4())[:8],
        processing_time_seconds=round(time.time() - start_time, 2),
        analyzed_at=datetime.now(timezone.utc).isoformat(),
        article_url=article_url,
        article_title=title,
        article_source_domain=source_domain,
        credibility_score=0,
        credibility_label="Satire",
        summary=f"⚠️ This article is from {source_cred.get('name', source_domain)}, which is a SATIRE / PARODY website. "
                f"The content is intentionally fictional and humorous. It is NOT real news and should NOT be shared as fact.",
        detailed_explanation=(
            f"{source_cred.get('name', source_domain)} is a well-known satire publication that creates "
            f"fictional, humorous articles that parody real news. While the articles may reference real people "
            f"or events, the claims and stories are entirely made up for comedic purposes. "
            f"Sharing satire articles as if they are real news is one of the most common ways misinformation "
            f"spreads online."
        ),
        recommendation="DO NOT share this as real news. If you found it funny, share it with the context that it is satire.",
        media_literacy_tip="Always check the 'About' page of a news website. Satire sites usually state clearly that their content is fictional.",
        share_verdict="do_not_share",
        source_credibility=source_cred,
        source_reliability="satire",
        pipeline_stages_completed=["text_extraction", "source_credibility_lookup", "satire_detected_early_exit"],
    )


def _save_to_history(result: AnalysisResponse):
    """Save a compact version of the analysis to history."""
    try:
        compact = {
            "analysis_id": result.analysis_id,
            "analyzed_at": result.analyzed_at,
            "url": result.article_url,
            "title": result.article_title,
            "source_domain": result.article_source_domain,
            "credibility_score": result.credibility_score,
            "credibility_label": result.credibility_label,
            "share_verdict": result.share_verdict,
            "summary": result.summary[:200],
            "processing_time": result.processing_time_seconds,
        }
        _analysis_history.append(compact)
        if len(_analysis_history) > _MAX_HISTORY:
            _analysis_history.pop(0)
        try:
            import json
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(_analysis_history, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Failed to save history to disk: {e}")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn

    print(r"""
    ╔══════════════════════════════════════════════════════╗
    ║       TruthLens AI — Fake News Detector v2.0        ║
    ║   AI-Powered Misinformation Detection for Students  ║
    ╠══════════════════════════════════════════════════════╣
    ║  API Docs:   http://localhost:8000/docs              ║
    ║  Health:     http://localhost:8000/api/health         ║
    ╚══════════════════════════════════════════════════════╝
    """)

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
