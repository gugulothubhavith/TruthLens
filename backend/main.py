"""
TruthLens Forensics — Evidence Intelligence Platform
=====================================================
An evidence-first misinformation investigation platform.

Architecture: 9-Stage Analysis Pipeline
  1. Article Text Extraction (Multi-engine with fallback)
  2. Source Credibility Database Lookup (200+ rated outlets)
  3. Domain Security & Trust Analysis (HTTPS, TLD, typosquatting)
  4. Linguistic Analysis (Readability, sentiment, clickbait, propaganda)
  5. Claim Extraction & Categorization (NVIDIA NIM)
  6. Fact-Check Discovery (restricted SearchGrid / SearXNG evidence queries)
  7. Live Web Verification (SearchGrid / SearXNG)
  8. Deep Tone & Bias Analysis (NVIDIA NIM)
  9. Final Multi-Dimensional Verdict Synthesis (NVIDIA NIM)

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

import asyncio
import base64
import binascii
import json
import os
import sys

import time
import uuid
import logging
import threading
from contextlib import aclosing, asynccontextmanager
from datetime import datetime, timezone
from hashlib import blake2b
from tempfile import NamedTemporaryFile
from typing import Optional
from urllib.parse import urlsplit

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, File, UploadFile, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, ValidationError, field_validator
from dotenv import load_dotenv

from utils.text_extractor import extract_article, extract_from_text
from utils.source_credibility import get_source_credibility_context, get_database_stats
from utils.domain_analyzer import analyze_domain
from utils.linguistic_analyzer import full_linguistic_analysis
from utils.nvidia_llm import (
    extract_claims,
    analyze_tone,
    generate_final_verdict,
)
from utils.deep_research_agent import run_deep_research

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
load_dotenv()

# Single inference provider: NVIDIA NIM only (no Gemini / OpenAI / Anthropic).
from utils import nvidia_gateway as nv
from utils import observability as obs, ratelimit

NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "")
LLM_AVAILABLE = bool(NVIDIA_API_KEY)

BRAND = "TruthLens Forensics"
VERSION = "8.0.0"

# Hardening (plan §12/§13): rate-limit heavy endpoints + observability.
_rate_limiter = ratelimit.RateLimiter(int(os.getenv("TL_RATE_PER_MIN", "120")))
_RATE_LIMITED = ("/api/analyze", "/api/verify", "/api/deep-research")
obs.init_otel()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("truthlens")

# Suppress noisy third-party loggers
logging.getLogger("trafilatura").setLevel(logging.CRITICAL)
logging.getLogger("httpx").setLevel(logging.WARNING)

# Persisted analysis history (survives server restarts)
HISTORY_FILE = Path(__file__).resolve().parent / "analysis_history.json"
_analysis_history: list[dict] = []
_MAX_HISTORY = 100
_history_lock = threading.Lock()

if HISTORY_FILE.exists():
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            _analysis_history = [item for item in json.load(f) if isinstance(item, dict)][-_MAX_HISTORY:]
            logger.info(f"Loaded {len(_analysis_history)} historical analyses from disk.")
    except Exception as e:
        logger.error(f"Error loading history file: {e}")


# ---------------------------------------------------------------------------
# FastAPI App
# ---------------------------------------------------------------------------
from workspace.api import router as workspace_router
from workspace.config import Settings as WorkspaceSettings
from workspace.store import Database as WorkspaceDatabase
from workspace.worker import worker_loop

workspace_settings = WorkspaceSettings.from_env()


async def p2p_sync_loop():
    from utils.ledger import get_ledger

    while True:
        try:
            ledger = await asyncio.to_thread(get_ledger)
            if ledger:
                logger.info("Ledger snapshot contains %d entries", len(ledger))
        except Exception:
            logger.exception("Failed to read the ledger snapshot")
        await asyncio.sleep(45)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = workspace_settings
    app.state.workspace_settings = settings
    database = WorkspaceDatabase(settings.database_url)
    app.state.workspace_db = database
    await asyncio.to_thread(database.initialize)
    tasks = []
    if settings.embedded_worker:
        tasks.append(asyncio.create_task(worker_loop(database)))
    if settings.allow_legacy_local_api:
        from utils.ledger import init_db

        await asyncio.to_thread(init_db)
        tasks.append(asyncio.create_task(p2p_sync_loop()))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        database.engine.dispose()


app = FastAPI(
    title=f"{BRAND} — Misinformation Forensics API",
    description=(
        "An evidence-first misinformation forensics platform. "
        "Combines source credibility databases, NLP linguistic analysis, domain security scanning, "
        "SearchGrid (private SearXNG web discovery), multi-agent research, live web verification, "
        "and NVIDIA NIM (Nemotron / Llama) reasoning to produce traceable evidence reports."
    ),
    version=VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.include_router(workspace_router)

# The workspace is served from one origin. Deployments can opt in to CORS for API clients.
_cors_env = os.getenv("TL_CORS_ORIGINS", "").strip()
if _cors_env:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in _cors_env.split(",") if origin.strip()],
        allow_credentials=_cors_env != "*",
        allow_methods=["*"],
        allow_headers=["*"],
    )

_PRIVATE_DOCUMENT_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data:; font-src 'self'; media-src 'self'; connect-src 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


@app.middleware("http")
async def _observability_and_ratelimit(request: Request, call_next):
    path = request.url.path
    is_workspace = path.startswith("/api/workspace/")
    if is_workspace and request.method not in {"GET", "HEAD", "OPTIONS"}:
        settings = request.app.state.workspace_settings
        origin = request.headers.get("origin")
        if (origin and origin != settings.origin) or request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "This request must come from the workspace origin."}, status_code=403)
        content_length = request.headers.get("content-length", "")
        if not path.endswith("/attachments") and content_length.isdecimal() and int(content_length) > 720_000:
            return JSONResponse({"detail": "The request exceeds the workspace size limit."}, status_code=413)
    if is_workspace and path.endswith("/attachments") and request.method == "POST":
        length = request.headers.get("content-length", "")
        if not length.isdecimal():
            return JSONResponse({"detail": "Provide an upload with a known size."}, status_code=411)
        if int(length) > 10 * 1024 * 1024 + 16 * 1024:
            return JSONResponse({"detail": "The image exceeds the 10 MB upload limit."}, status_code=413)
    local_legacy = workspace_settings.allow_legacy_local_api and request.client and request.client.host in {
        "127.0.0.1", "::1",
    }
    if not local_legacy and not is_workspace:
        if path == "/api/health":
            return JSONResponse({"status": "healthy", "version": VERSION})
        if path.startswith(("/api/", "/ela_images/", "/static/ela_images/")):
            return JSONResponse({"detail": "Use the private workspace API."}, status_code=404)
    if any(path.startswith(p) for p in _RATE_LIMITED):
        client_ip = request.client.host if request.client else "unknown"

        if not _rate_limiter.allow(client_ip):
            obs.incr("rate_limited")
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded — please slow down."})
    obs.incr("requests")
    t0 = time.time()
    response = await call_next(request)
    matched = request.scope.get("route")
    obs.observe(getattr(matched, "path", path), (time.time() - t0) * 1000)
    if is_workspace:
        response.headers["Cache-Control"] = "private, no-store, no-transform"
    elif path.startswith("/static/"):
        if "access-control-allow-origin" in response.headers:
            del response.headers["access-control-allow-origin"]
        if "access-control-allow-credentials" in response.headers:
            del response.headers["access-control-allow-credentials"]
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if path == "/" or is_workspace:
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy", _PRIVATE_DOCUMENT_POLICY)
    if path == "/":
        response.headers["Cache-Control"] = "no-cache"
    return response

# Serve only the normal build and public brand assets.
_FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


def workspace_asset_revision() -> str:
    digest = blake2b(digest_size=8)
    assets = [_FRONTEND_DIR / "style.css", _FRONTEND_DIR / "js" / "theme.js"]
    assets.extend(sorted((_FRONTEND_DIR / "js").glob("*/*.js")))
    for asset in assets:
        if asset.is_file():
            digest.update(asset.relative_to(_FRONTEND_DIR).as_posix().encode())
            digest.update(asset.read_bytes())
    return digest.hexdigest()


_UI_REVISION = workspace_asset_revision()
_UI_PREFIX = f"/static/ui/{_UI_REVISION}"


class WorkspaceStaticFiles(StaticFiles):
    media_types = {
        ".woff2": "font/woff2", ".webp": "image/webp", ".mp4": "video/mp4",
        ".svg": "image/svg+xml", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
    }

    def lookup_path(self, path):
        name = Path(path).as_posix()
        if name.startswith("ui/"):
            if not name.startswith(f"ui/{_UI_REVISION}/"):
                return "", None
            name = name.removeprefix(f"ui/{_UI_REVISION}/")
        if name not in {"style.css", "truthlens-forensics-mark.svg", "js/theme.js"} and not name.startswith(
            ("assets/", "js/app/", "js/vendor/")
        ):
            return "", None
        return super().lookup_path(name)

    def file_response(self, full_path, stat_result, scope, status_code=200):
        response = super().file_response(full_path, stat_result, scope, status_code)
        suffix = Path(full_path).suffix.lower()
        if suffix in self.media_types and response.status_code != 304:
            response.headers["Content-Type"] = self.media_types[suffix]
        # Source files are not fingerprinted. Revalidate code on each visit.
        response.headers["Cache-Control"] = (
            "public, max-age=3600" if suffix in {".woff2", ".webp", ".mp4"} else "no-cache"
        )
        return response


if _FRONTEND_DIR.exists():
    app.mount("/static", WorkspaceStaticFiles(directory=str(_FRONTEND_DIR)), name="static")


# ---------------------------------------------------------------------------
# Request / Response Models
# ---------------------------------------------------------------------------
class AnalyzeURLRequest(BaseModel):
    url: str = Field(..., description="The full URL of the news article to analyze.")


class AnalyzeTextRequest(BaseModel):
    text: str = Field(..., min_length=20, description="The raw article text to analyze")
    title: Optional[str] = Field(None, description="Optional article title")

class DeepResearchRequest(BaseModel):
    claim: str = Field(..., min_length=10, max_length=2000, description="The claim or sentence to deep research")

    @field_validator("claim", mode="before")
    @classmethod
    def strip_claim(cls, value):
        return value.strip() if isinstance(value, str) else value


class LinkRequest(BaseModel):
    url: str = Field(..., description="Any link — news article, X/Twitter post, Reddit thread, YouTube video, or social post.")


class LangRequest(BaseModel):
    text: str = Field(..., min_length=1, description="Text to detect the language of.")


class ImageRequest(BaseModel):
    image_url: Optional[str] = Field(None, description="URL of an image to analyze.")
    image_base64: Optional[str] = Field(None, description="Base64-encoded image bytes (alternative to image_url).")


class QuickVerifyRequest(BaseModel):
    text: Optional[str] = Field(None, description="A claim/selection to verify.")
    url: Optional[str] = Field(None, description="A link to verify (headline is extracted).")


class QuizRequest(BaseModel):
    topic: Optional[str] = Field(None, description="Topic for the media-literacy quiz/worksheet.")
    claims: Optional[list[str]] = Field(None, description="Optional real claims to build questions from.")
    num_questions: int = Field(5, ge=1, le=20)
    include_answers: bool = Field(True, description="Include the answer key (teacher view).")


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
    evidence_coverage: Optional[dict] = None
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
        document = index_file.read_text(encoding="utf-8")
        document = document.replace('"/static/style.css"', f'"{_UI_PREFIX}/style.css"')
        document = document.replace('"/static/js/', f'"{_UI_PREFIX}/js/')
        return HTMLResponse(document)
    return {
        "name": f"{BRAND} — Evidence Intelligence",
        "version": VERSION,
        "tagline": "Evidence-first misinformation research and provenance analysis",
        "pipeline": "9-stage analysis (extraction → source DB → domain scan → NLP → claims → fact-check → SearchGrid web discovery → tone → verdict)",
        "endpoints": {
            "POST /api/analyze/url": "Analyze a news article by URL",
            "POST /api/analyze/text": "Analyze raw text",
            "POST /api/analyze/batch": "Analyze multiple URLs (max 5)",
            "GET  /api/health": "Health check & service status",
            "GET  /api/sources/lookup?domain=": "Look up source credibility",
            "GET  /api/sources/stats": "Source database statistics",
            "GET  /api/search/discover": "SearchGrid evidence discovery",
            "GET  /api/history": "View past analyses",
            "GET  /docs": "Interactive API documentation (Swagger UI)",
        },
    }


@app.get("/api/health", tags=["General"])
async def health_check():
    from utils import searchgrid
    return {
        "status": "healthy",
        "version": VERSION,
        "brand": BRAND,
        "llm_mode": "nvidia_nim" if nv.available() else "algorithmic (no NVIDIA_API_KEY)",
        "services": {
            "nvidia_nim": nv.health(),
            "factcheck_discovery": "SearchGrid restricted-publisher queries",
            "web_search": "SearchGrid / SearXNG only",
            "searchgrid": searchgrid.status(),
            "text_extractor": "ready",
            "source_credibility_db": "ready",
            "domain_analyzer": "ready",
            "linguistic_analyzer": "ready",
        },
        "source_database": get_database_stats(),
        "history_count": len(_analysis_history),
    }


@app.get("/api/metrics", tags=["General"])
async def metrics():
    """Request counters, per-endpoint latency, NVIDIA token telemetry, cache stats (plan §13)."""
    return obs.snapshot()


@app.get("/api/sources/lookup", tags=["Sources"])
async def source_lookup(domain: str):
    """Look up a news source in the credibility database."""
    context = get_source_credibility_context(domain)
    return context


@app.get("/api/sources/stats", tags=["Sources"])
async def source_stats():
    """Get statistics about the source credibility database."""
    return get_database_stats()


@app.get("/api/search/discover", tags=["SearchGrid"])
async def search_discover(
    query: str = Query(..., min_length=2, max_length=500, description="Claim, keyword, or evidence query."),
    categories: str = Query("general,news", description="Comma-separated SearXNG categories."),
    language: str = Query("en", min_length=2, max_length=12),
    time_range: Optional[str] = Query(None, pattern="^(day|week|month|year)$"),
    limit: int = Query(30, ge=1, le=120, description="Maximum normalised, domain-diverse candidates."),
    pages: int = Query(3, ge=1, le=4, description="Bounded SearXNG pages fetched in parallel."),
):
    """Return normalised, domain-diverse evidence candidates from SearchGrid."""
    from utils.searchgrid import discover, status

    requested_categories = [item.strip() for item in categories.split(",") if item.strip()]
    results = await asyncio.to_thread(
        discover,
        query,
        categories=requested_categories,
        language=language,
        time_range=time_range,
        limit=limit,
        pages=pages,
    )
    return {
        "query": query,
        "provider": "TruthLens SearchGrid / SearXNG",
        "status": status(),
        "count": len(results),
        "results": results,
    }


@app.get("/api/history", tags=["History"])
async def get_history(limit: int = Query(20, ge=1, le=_MAX_HISTORY)):
    """Get the most recent analysis results."""
    with _history_lock:
        return {
            "total": len(_analysis_history),
            "showing": min(limit, len(_analysis_history)),
            "results": _analysis_history[-limit:][::-1],
        }


@app.post("/api/deep-research", tags=["Analysis"])
async def deep_research(request: DeepResearchRequest):
    """Run a 100% free, 0-API-key algorithmic deep research on a single claim."""
    try:
        report = await run_deep_research(request.claim)
        return report
    except Exception as exc:
        logger.exception("Deep research failed")
        raise HTTPException(500, "Research failed. Please try again.") from exc

@app.get("/api/graph", tags=["Analysis"])
async def get_graph():
    """Returns nodes and edges from Neo4j for the embedded UI."""
    try:
        from utils.agents.graphrag_agent import get_neo4j_graph_data
        data = await get_neo4j_graph_data()
        return data
    except Exception as e:
        logger.error(f"Graph endpoint error: {e}")
        return {"nodes": [], "edges": []}

@app.post("/api/extension/analyze", tags=["Extension"])
async def extension_analyze(request: DeepResearchRequest):
    """Synchronous quick check for the browser extension."""
    try:
        from utils.deep_research_agent import run_deep_research
        report = await run_deep_research(request.claim)
        return {
            "verdict": report.get("verdict", "Unknown"),
            "confidence": report.get("confidence", 0),
            "summary": report.get("verdict_summary") or report.get("summary", "")
        }
    except Exception:
        logger.exception("Extension analysis failed")
        return {"error": "Research failed. Please try again."}

@app.post("/api/deep-research/stream", tags=["Analysis"])
async def deep_research_stream(request: DeepResearchRequest):
    """Stream research events, keeping the connection alive during slow lookups."""

    async def research_events():
        from utils.deep_research_agent import run_deep_research_stream

        claim = request.claim
        if claim.lower().startswith(("http://", "https://")):
            yield {"type": "status", "message": "Extracting the article headline."}
            extraction = await asyncio.to_thread(extract_article, claim)
            if not extraction.success or not extraction.title:
                yield {"type": "error", "message": "Could not extract a headline. Paste the claim or article text instead."}
                return
            claim = extraction.title
            yield {"type": "status", "message": f"Researching headline: {claim}"}

        async with aclosing(run_deep_research_stream(claim)) as events:
            async for event in events:
                yield event

    async def event_generator():
        events = research_events()
        pending = None
        try:
            while True:
                if pending is None:
                    pending = asyncio.create_task(anext(events, None))
                finished, _ = await asyncio.wait({pending}, timeout=10)
                if not finished:
                    yield 'data: {"type":"heartbeat"}\n\n'
                    continue
                event = pending.result()
                pending = None
                if event is None:
                    break
                yield f"data: {json.dumps(event)}\n\n"
        except Exception:
            logger.exception("Deep research stream failed")
            yield 'data: {"type":"error","message":"Research failed. Please try again."}\n\n'
        finally:
            if pending is not None:
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
            await events.aclose()
        yield 'data: {"type":"done"}\n\n'

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@app.post("/api/analyze/url", response_model=AnalysisResponse, tags=["Analysis"])
def analyze_url(request: AnalyzeURLRequest):
    """Analyze a news article by URL — runs the full 9-stage pipeline."""
    start_time = time.time()

    if not LLM_AVAILABLE:
        logger.warning("NVIDIA_API_KEY not set — running analysis in algorithmic mode.")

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
def analyze_text(request: AnalyzeTextRequest):
    """Analyze raw article text directly (paste text instead of URL)."""
    start_time = time.time()

    if not LLM_AVAILABLE:
        logger.warning("NVIDIA_API_KEY not set — running analysis in algorithmic mode.")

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


@app.post("/api/analyze/link", response_model=AnalysisResponse, tags=["Analysis"])
async def analyze_link(request: LinkRequest):
    """
    Universal link analysis (plan §4B): auto-detects the platform
    (news / X / Reddit / YouTube / social), extracts the core claim/text, and
    runs the full NVIDIA-powered 9-stage pipeline on it.
    """
    from utils.ingestion.link_router import resolve_link

    start_time = time.time()
    resolved = await asyncio.to_thread(resolve_link, request.url)

    if not resolved.get("ok"):
        return AnalysisResponse(
            success=False,
            processing_time_seconds=round(time.time() - start_time, 2),
            article_url=request.url,
            error=resolved.get("error") or "Could not extract content from this link.",
            pipeline_stages_completed=["link_extraction_failed"],
        )

    text = (resolved.get("text") or resolved.get("title") or "").strip()
    if len(text) < 20:
        return AnalysisResponse(
            success=False,
            processing_time_seconds=round(time.time() - start_time, 2),
            article_url=request.url,
            error="Not enough content extracted from the link to analyze.",
            pipeline_stages_completed=["link_extraction_insufficient"],
        )

    logger.info("🔗 LINK ANALYSIS: platform=%s, %d words from %s",
                resolved.get("platform"), len(text.split()), request.url)

    result = await asyncio.to_thread(
        _run_full_pipeline,
        article_text=text,
        title=resolved.get("title", ""),
        author=resolved.get("author", ""),
        source_domain=resolved.get("source_domain") or urlsplit(resolved.get("url") or request.url).hostname or "",
        publish_date=resolved.get("posted_at", ""),
        word_count=len(text.split()),
        extraction_quality=0.7,
        extraction_engine=f"link:{resolved.get('platform', 'generic')}",
        article_url=request.url,
        start_time=start_time,
    )
    await asyncio.to_thread(_save_to_history, result)
    return result


@app.post("/api/lang/detect", tags=["Multimodal"])
async def lang_detect(request: LangRequest):
    """Offline language detection (script + stopword voting) — plan §7."""
    from utils.multilingual import detect_language
    return detect_language(request.text)


_MAX_IMAGE_BYTES = 10 * 1024 * 1024
_MAX_IMAGE_PIXELS = 25_000_000


def _inspect_image(data: bytes, include_ela: bool) -> dict:
    from io import BytesIO
    from PIL import Image, UnidentifiedImageError
    from utils import forensics

    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "GIF", "WEBP", "BMP"]) as image:
            width, height = image.size
            if width * height > _MAX_IMAGE_PIXELS:
                raise HTTPException(413, "The image exceeds 25 megapixels.")
            image_format = image.format
            image.verify()
    except Image.DecompressionBombError as exc:
        raise HTTPException(413, "The image exceeds 25 megapixels.") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise HTTPException(400, "Choose a valid JPEG, PNG, GIF, WebP, or BMP image.") from exc

    result = forensics.analyze_image_bytes(data)
    result.update(format=image_format.lower(), width=width, height=height)
    if forensics.nvidia_available() and image_format in {"JPEG", "PNG"}:
        vision = forensics.analyze_with_nvidia(
            base64.b64encode(data).decode("ascii"),
            "image/png" if image_format == "PNG" else "image/jpeg",
        )
        if vision:
            result["vision_llm"] = vision

    if include_ela:
        from utils.ela_analyzer import compute_ela

        try:
            preview, score = compute_ela(data)
        except (OSError, ValueError) as exc:
            raise HTTPException(400, "The image could not be decoded.") from exc
        img_dir = _FRONTEND_DIR / "ela_images"
        img_dir.mkdir(exist_ok=True)
        name = f"ela_result_{uuid.uuid4().hex}.jpg"
        (img_dir / name).write_bytes(preview)
        result.update(success=True, score=score, is_manipulated=score > 40, ela_url=f"/ela_images/{name}")
    return result


def _download_image(url: str) -> bytes:
    import requests

    try:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
            raise HTTPException(400, "Provide an HTTP or HTTPS image URL.")
        with requests.get(url, timeout=(5, 15), stream=True) as response:
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_content(64 * 1024):
                data.extend(chunk)
                if len(data) > _MAX_IMAGE_BYTES:
                    raise HTTPException(413, "The image exceeds 10 MB.")
            return bytes(data)
    except (requests.RequestException, ValueError) as exc:
        raise HTTPException(400, "Could not download the image.") from exc


@app.post(
    "/api/analyze/image",
    tags=["Multimodal"],
    openapi_extra={"requestBody": {"content": {"application/json": {"schema": ImageRequest.model_json_schema()}}}},
)
async def analyze_image(request: Request, file: UploadFile | None = File(default=None)):
    """Inspect an uploaded image or a JSON image reference for provenance signals."""
    if file is not None:
        data = await file.read(_MAX_IMAGE_BYTES + 1)
    elif request.headers.get("content-type", "").split(";")[0].lower() == "application/json":
        # Read at most the encoded image limit plus allowance for JSON syntax.
        body = bytearray()
        limit = (_MAX_IMAGE_BYTES + 2) // 3 * 4 + 4096
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > limit:
                raise HTTPException(413, "The image exceeds 10 MB.")
        try:
            image_input = ImageRequest.model_validate_json(body)
        except ValidationError as exc:
            raise HTTPException(400, "Provide image_url or image_base64 as JSON.") from exc
        if image_input.image_base64:
            try:
                data = base64.b64decode(image_input.image_base64, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise HTTPException(400, "Invalid base64 image data.") from exc
        elif image_input.image_url:
            data = await asyncio.to_thread(_download_image, image_input.image_url)
        else:
            raise HTTPException(400, "Provide image_url or image_base64.")
    else:
        raise HTTPException(400, "Provide a multipart image file or JSON image reference.")

    if len(data) > _MAX_IMAGE_BYTES:
        raise HTTPException(413, "The image exceeds 10 MB.")
    return await asyncio.to_thread(_inspect_image, data, file is not None)


@app.post("/api/verify/quick", tags=["Analysis"])
async def verify_quick(request: QuickVerifyRequest):
    """
    Fast single-claim verification for the browser extension (plan §8).
    Accepts a selection (`text`) or a `url`, and returns a compact verdict.
    """
    import asyncio as _aio

    claim = (request.text or "").strip()
    if request.url and not claim:
        from utils.ingestion.link_router import resolve_link
        resolved = await _aio.to_thread(resolve_link, request.url)
        claim = (resolved.get("title") or resolved.get("text") or request.url).strip()

    if len(claim) < 8:
        raise HTTPException(status_code=400, detail="Provide 'text' (a claim) or a 'url' to verify.")

    report = await run_deep_research(claim[:400])
    verdict = str(report.get("verdict", "UNVERIFIED"))
    share = {
        "TRUE": "safe_to_share",
        "FALSE": "do_not_share",
        "LIKELY_FALSE": "do_not_share",
    }.get(verdict.upper(), "share_with_caution")
    return {
        "claim": claim[:400],
        "verdict": verdict,
        "confidence": report.get("confidence", 0),
        "summary": report.get("verdict_summary", ""),
        "recommendation": report.get("recommendation", ""),
        "share": share,
        "sources_searched": report.get("sources_searched", 0),
        "citations": [
            {"domain": c.get("domain"), "url": c.get("url"), "stance": c.get("stance")}
            for c in (report.get("citations") or [])[:6]
        ],
    }


@app.post("/api/education/quiz", tags=["Education"])
def education_quiz(request: QuizRequest):
    """Generate a media-literacy MCQ quiz (NVIDIA, algorithmic fallback) — plan §9."""
    from utils.education.quiz_generator import generate_quiz
    return generate_quiz(topic=request.topic or "", claims=request.claims or [],
                         num_questions=request.num_questions, include_answers=request.include_answers)


@app.post("/api/education/worksheet", tags=["Education"])
def education_worksheet(request: QuizRequest):
    """Generate a short-answer media-literacy worksheet."""
    from utils.education.quiz_generator import generate_worksheet
    return generate_worksheet(topic=request.topic or "", claims=request.claims or [],
                              num_prompts=request.num_questions)


async def _lti_form(request: Request) -> dict:
    from urllib.parse import parse_qs
    body = (await request.body()).decode("utf-8", "ignore")
    return {k: v[0] for k, v in parse_qs(body).items()}


@app.get("/api/lti/status", tags=["LTI"])
async def lti_status():
    from utils.education import lti
    return lti.status()


@app.get("/api/lti/jwks", tags=["LTI"])
async def lti_jwks():
    from utils.education import lti
    return lti.public_jwks()


@app.post("/api/lti/login", tags=["LTI"])
async def lti_login(request: Request):
    from utils.education import lti
    return lti.login(await _lti_form(request))


@app.post("/api/lti/launch", tags=["LTI"])
async def lti_launch(request: Request):
    from utils.education import lti
    form = await _lti_form(request)
    return lti.verify_launch(form.get("id_token", ""))

@app.post("/api/lti/deeplink", tags=["LTI"])
async def lti_deeplink(request: Request):
    from utils.education import lti
    data = await request.json()
    return lti.deep_link_response(data.get("claims", {}), data.get("items", []))


@app.post("/api/lti/grade", tags=["LTI"])
async def lti_grade(request: Request):
    from utils.education import lti
    data = await request.json()
    return lti.post_grade(data.get("claims", {}), data.get("score", 0), data.get("maximum", 100))


@app.get("/api/provenance/ledger", tags=["Provenance"])
async def provenance_ledger(limit: int = 20):
    """Recent transparency-log verdict entries + the current Merkle root (plan §10)."""
    from utils.provenance import ledger
    return {"merkle_root": ledger.merkle_root(), "entries": ledger.recent(limit)}


@app.get("/api/provenance/ledger/verify", tags=["Provenance"])
async def provenance_ledger_verify():
    """Recompute the hash chain and report tamper-evidence."""
    from utils.provenance import ledger
    return ledger.verify_chain()


@app.post("/api/provenance/ledger", tags=["Provenance"])
async def provenance_ledger_append(request: Request):
    from utils.provenance import ledger
    data = await request.json()
    return ledger.append({
        "analysis_id": data.get("analysis_id") or data.get("id") or "",
        "claim": data.get("claim") or data.get("title") or "",
        "url": data.get("url") or "",
        "verdict": data.get("verdict") or data.get("label") or "",
        "score": data.get("score"),
    })


@app.post("/api/provenance/claimreview", tags=["Provenance"])
async def provenance_claimreview(request: Request):
    """Export a verdict as schema.org ClaimReview JSON-LD."""
    from utils.provenance.claimreview import to_claimreview
    return to_claimreview(await request.json())


@app.get("/api/claim/{analysis_id}/claimreview", tags=["Provenance"])
async def claim_claimreview(analysis_id: str):
    """ClaimReview JSON-LD for a previously-ledgered verdict (plan §4.10)."""
    from utils.provenance import ledger
    from utils.provenance.claimreview import to_claimreview
    entry = ledger.get_by_analysis_id(analysis_id)
    if not entry:
        raise HTTPException(status_code=404, detail="No ledgered verdict for that id.")
    cr = to_claimreview(entry["payload"])
    cr["identifier"] = analysis_id
    cr["datePublished"] = entry.get("ts", "")
    return cr


@app.post("/api/analyze/batch", tags=["Analysis"])
async def batch_analyze(request: BatchAnalyzeRequest):
    """Analyze multiple URLs at once (max 5)."""
    if len(request.urls) > 5:
        raise HTTPException(status_code=400, detail="Maximum 5 URLs per batch request.")

    results = []
    for url in request.urls:
        try:
            single_request = AnalyzeURLRequest(url=url)
            result = await asyncio.to_thread(analyze_url, single_request)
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

    # --- Stage 5: Claim Extraction (NVIDIA NIM) ---
    logger.info("STAGE 5/9: Extracting and categorizing claims with NVIDIA NIM...")
    claims = extract_claims(article_text)
    logger.info("  ✓ Extracted %d categorized claims", len(claims))
    stages_completed.append("claim_extraction")

    # --- Stage 6 & 7: Deep Research (Algorithmic Multi-Engine & Fact-Check) ---
    logger.info("STAGE 6 & 7/9: Running Deep Research on top claims...")
    fact_check_data = []
    web_search_data = []
    claim_texts = [item.get("claim", "") if isinstance(item, dict) else str(item) for item in claims[:3]]
    claim_texts = [claim for claim in claim_texts if isinstance(claim, str) and claim.strip()]
    evidence_coverage = {"attempted": len(claim_texts), "completed": 0, "with_evidence": 0}
    if claim_texts:
        from concurrent.futures import ThreadPoolExecutor

        def research_claim(claim: str):
            try:
                return asyncio.run(run_deep_research(claim))
            except Exception:
                logger.exception("A claim research run failed during article analysis")
                return None

        with ThreadPoolExecutor(max_workers=len(claim_texts)) as executor:
            reports = list(executor.map(research_claim, claim_texts))

        for report in reports:
            if report is None:
                continue
            evidence_coverage["completed"] += 1
            if report.get("citations") or report.get("fact_check_matches"):
                evidence_coverage["with_evidence"] += 1

            for match in report.get("fact_check_matches", []):
                fact_check_data.append({
                    "claim_reviewed": report["claim"],
                    "verdict": match.get("verdict"),
                    "publisher": match.get("org"),
                    "url": match.get("url"),
                })

            for evidence in report.get("evidence_chain", []):
                web_search_data.append({
                    "title": evidence.get("source_name"),
                    "url": evidence.get("source_url"),
                    "domain": evidence.get("domain"),
                    "snippet": evidence.get("relevant_quote", ""),
                    "stance": evidence.get("stance"),
                    "score": evidence.get("tfidf_similarity"),
                    "claim": report["claim"],
                })

    if evidence_coverage["completed"] < evidence_coverage["attempted"]:
        stages_completed.append("deep_research_partial")
    else:
        stages_completed.append("deep_research_algorithmic")

    # --- Stage 8: Deep Tone & Bias Analysis (NVIDIA NIM) ---
    logger.info("STAGE 8/9: Deep tone, bias & manipulation analysis with NVIDIA NIM...")
    tone = analyze_tone(article_text, title)
    tone_dict = tone.to_dict()
    logger.info("  ✓ Tone: %s | Bias: %s | Clickbait: %.2f | Propaganda techniques: %d",
                tone.overall_tone, tone.bias_direction, tone.clickbait_score,
                len(tone.propaganda_techniques))
    stages_completed.append("tone_bias_analysis")

    # --- Stage 9: Final Multi-Dimensional Verdict (NVIDIA NIM) ---
    logger.info("STAGE 9/9: Synthesizing final credibility verdict with NVIDIA NIM...")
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
        evidence_coverage=evidence_coverage,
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
        with _history_lock:
            _analysis_history.append(compact)
            # Commit every verdict to the append-only transparency ledger (plan §10).
            try:
                from utils.provenance import ledger
                ledger.append({
                    "analysis_id": result.analysis_id,
                    "claim": result.article_title or result.article_url,
                    "url": result.article_url,
                    "verdict": result.credibility_label,
                    "score": result.credibility_score,
                    "share": result.share_verdict,
                }, ts=result.analyzed_at or None)
            except Exception:
                pass
            if len(_analysis_history) > _MAX_HISTORY:
                _analysis_history.pop(0)
            temporary = None
            try:
                with NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=HISTORY_FILE.parent, suffix=".tmp", delete=False
                ) as handle:
                    temporary = Path(handle.name)
                    json.dump(_analysis_history, handle, indent=2, ensure_ascii=False)
                temporary.replace(HISTORY_FILE)
            except OSError:
                logger.exception("Failed to save analysis history")
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Serve recompression artifacts only in explicit loopback compatibility mode.
if workspace_settings.allow_legacy_local_api and _FRONTEND_DIR.exists():
    app.mount("/ela_images", StaticFiles(directory=str(_FRONTEND_DIR / "ela_images"), check_dir=False),
              name="legacy-image-results")


if __name__ == "__main__":
    import uvicorn

    print(r"""
    ======================================================
    ||     TruthLens Forensics — Evidence Intelligence   ||
    ||  SearchGrid-powered misinformation investigation  ||
    ======================================================
    || API Docs:   http://localhost:8000/docs           ||
    || Health:     http://localhost:8000/api/health     ||
    ======================================================
    """)

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        reload_excludes=["*.json", "*.db", "*.log", "*.txt"]
    )
