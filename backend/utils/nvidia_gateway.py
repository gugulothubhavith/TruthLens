"""
NVIDIA Inference Gateway — the single model gateway for TruthLens Forensics
====================================================================
Every LLM/vision call in the platform routes through this module so that:

  * there is exactly ONE provider (NVIDIA NIM, OpenAI-compatible endpoint),
  * model selection is centralized behind logical names (REASONER / GENERAL /
    FAST / VISION) that can be overridden by environment variables,
  * calls get retries, timeouts and robust JSON parsing for free,
  * the whole system degrades gracefully to algorithmic mode when no
    NVIDIA_API_KEY is configured (the gateway simply returns None).

This replaces the scattered `get_nvidia_client()` usage and removes the last
dependency on Google Gemini.

Endpoint: https://integrate.api.nvidia.com/v1  (override with NVIDIA_BASE_URL)
"""

from __future__ import annotations

import os
import re
import json
import time
import logging
from contextvars import ContextVar
from typing import Optional, List, Dict, Any

logger = logging.getLogger("TruthLensAI.NvidiaGateway")

try:  # openai SDK is the OpenAI-compatible client for NVIDIA NIM
    from openai import OpenAI
except Exception:  # pragma: no cover - openai may not be installed in algorithmic-only mode
    OpenAI = None  # type: ignore


BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_GENERAL_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"
_chat_status: ContextVar[str] = ContextVar("nvidia_chat_status", default="unavailable")

# Logical model names → concrete NVIDIA NIM model ids (override via env).
MODELS: Dict[str, str] = {
    "REASONER": os.getenv("TL_MODEL_REASONER", "nvidia/llama-3.3-nemotron-super-49b-v1.5"),
    "REASONER_MAX": os.getenv("TL_MODEL_REASONER_MAX", "nvidia/llama-3.1-nemotron-ultra-253b-v1"),
    "GENERAL": DEFAULT_GENERAL_MODEL,
    "FAST": os.getenv("TL_MODEL_FAST", "meta/llama-3.1-8b-instruct"),
    "VISION": os.getenv("TL_MODEL_VISION", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"),
    "EMBED": os.getenv("TL_MODEL_EMBED", "nvidia/nv-embedqa-e5-v5"),
    "RERANK": os.getenv("TL_MODEL_RERANK", "nvidia/rerank-qa-mistral-4b"),
    "OCR": os.getenv("TL_MODEL_OCR", "nvidia/nemotron-ocr-v2"),
}

# ── lightweight telemetry (surfaced at /api/metrics) ──
_TELEMETRY = {"calls": 0, "errors": 0, "prompt_tokens": 0, "completion_tokens": 0, "seconds": 0.0}


def telemetry() -> Dict[str, Any]:
    t = dict(_TELEMETRY)
    t["seconds"] = round(t["seconds"], 2)
    return t


def _record(resp: Any, seconds: float) -> None:
    _TELEMETRY["calls"] += 1
    _TELEMETRY["seconds"] += seconds
    try:
        u = getattr(resp, "usage", None)
        if u:
            _TELEMETRY["prompt_tokens"] += getattr(u, "prompt_tokens", 0) or 0
            _TELEMETRY["completion_tokens"] += getattr(u, "completion_tokens", 0) or 0
    except Exception as e:
        logger.debug("Failed to record telemetry: %s", e)

_client: Optional[Any] = None
_client_resolved = False


def get_client() -> Optional[Any]:
    """Return a cached OpenAI-compatible client for NVIDIA NIM, or None."""
    global _client, _client_resolved
    if _client_resolved:
        return _client
    _client_resolved = True

    api_key = os.getenv("NVIDIA_API_KEY", "")
    if not api_key or OpenAI is None:
        if not api_key:
            logger.info("NVIDIA_API_KEY not set — running in algorithmic (no-LLM) mode.")
        else:
            logger.warning("openai package not installed — cannot reach NVIDIA NIM.")
        _client = None
        return None
    try:
        _client = OpenAI(base_url=os.getenv("NVIDIA_BASE_URL", BASE_URL), api_key=api_key)
    except Exception as exc:  # pragma: no cover
        logger.error("Failed to init NVIDIA client: %s", exc)
        _client = None
    return _client


def available() -> bool:
    """Check local provider configuration without making a remote request."""
    return get_client() is not None


def resolve_model(model: str) -> str:
    """Map a logical name (e.g. 'GENERAL') to a concrete id, or pass through."""
    return (os.getenv(f"TL_MODEL_{model}") or MODELS[model]) if model in MODELS else model


def last_chat_status() -> str:
    return _chat_status.get()


def chat(
    messages: List[Dict[str, Any]],
    *,
    model: str = "GENERAL",
    temperature: float = 0.2,
    max_tokens: int = 1024,
    reasoning: bool = False,
    retries: int = 3,
    timeout: float = 60.0,
) -> Optional[str]:
    """
    Single chat-completion call. Returns the assistant text, or None on failure
    / when NVIDIA is unavailable (caller should fall back to algorithmic mode).

    `model` accepts a logical name (REASONER/GENERAL/FAST/VISION) or a raw id.
    `reasoning` toggles Nemotron "detailed thinking" when a Nemotron model is used.
    """
    client = get_client()
    if client is None:
        _chat_status.set("not_configured")
        return None

    model_id = resolve_model(model)
    msgs = list(messages)
    request_options = {}
    if model_id.startswith(("nvidia/nemotron-3.", "nvidia/nemotron-3-")):
        request_options["extra_body"] = {"chat_template_kwargs": {"enable_thinking": reasoning}}
    elif "nemotron" in model_id.lower():
        directive = "detailed thinking on" if reasoning else "detailed thinking off"
        msgs = [{"role": "system", "content": directive}] + msgs

    last_err: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            t0 = time.time()
            resp = client.with_options(max_retries=0).chat.completions.create(
                model=model_id,
                messages=msgs,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
                **request_options,
            )
            _record(resp, time.time() - t0)
            content = (resp.choices[0].message.content or "").strip() if resp.choices else ""
            _chat_status.set("ok" if content else "invalid_response")
            return content
        except Exception as exc:  # network / rate-limit / model errors
            last_err = exc
            status_code = getattr(exc, "status_code", None)
            outcome = {
                400: "invalid_request", 401: "authentication_failed", 403: "access_denied",
                404: "model_unavailable", 410: "model_unavailable", 429: "rate_limited",
            }.get(status_code, "timeout" if isinstance(exc, TimeoutError)
                  or type(exc).__name__ == "APITimeoutError" else "unavailable")
            _chat_status.set(outcome)
            logger.warning("NVIDIA chat attempt %d/%d failed (%s): %s",
                           attempt, retries, model_id, type(exc).__name__)
            if status_code in {400, 401, 403, 404, 410} or attempt == retries:
                break
            time.sleep(1.2 * attempt)
    _TELEMETRY["errors"] += 1
    logger.error("NVIDIA chat failed after %d attempts (%s): %s", retries, model_id, type(last_err).__name__)
    return None


def chat_json(
    messages: List[Dict[str, Any]],
    *,
    model: str = "GENERAL",
    temperature: float = 0.15,
    max_tokens: int = 1500,
    reasoning: bool = False,
    retries: int = 3,
) -> Optional[Any]:
    """Chat call that parses the response as JSON. Returns dict/list or None."""
    text = chat(
        messages,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        reasoning=reasoning,
        retries=retries,
    )
    if not text:
        return None
    return parse_json(text)


def parse_json(text: str) -> Optional[Any]:
    """Robustly parse a JSON object/array out of an LLM response."""
    if not text:
        return None
    t = text.strip()

    # Strip markdown code fences if present.
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t[3:]
        if t.endswith("```"):
            t = t[:-3]
    t = t.strip()

    # Drop a leading language tag like "json".
    if t.lower().startswith("json"):
        t = t[4:].strip()

    try:
        return json.loads(t)
    except Exception:
        pass

    # Fallback: extract the first balanced-looking JSON object or array.
    match = re.search(r"(\{.*\}|\[.*\])", t, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except Exception:
            return None
    return None


def health() -> Dict[str, Any]:
    """Status snapshot for the /api/health endpoint."""
    return {
        "provider": "nvidia_nim",
        "base_url": BASE_URL,
        "configured": bool(os.getenv("NVIDIA_API_KEY")),
        "client_ready": available(),
        "models": MODELS,
    }


# ---------------------------------------------------------------------------
# NeMo Retriever — embeddings & reranking
# ---------------------------------------------------------------------------
def embed(
    texts: List[str],
    *,
    input_type: str = "passage",
    model: str = "EMBED",
    timeout: float = 60.0,
    retries: int = 2,
) -> Optional[List[List[float]]]:
    """
    Embed a list of texts with a NeMo Retriever embedding NIM.

    `input_type` must be "query" for the search query and "passage" for the
    documents being indexed (NeMo Retriever is an asymmetric QA embedder).
    Returns a list of vectors, or None when NVIDIA is unavailable / on error
    (callers should fall back to a local embedder).
    """
    client = get_client()
    if client is None or not texts:
        return None

    model_id = resolve_model(model)
    last_err: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            resp = client.embeddings.create(
                model=model_id,
                input=texts,
                extra_body={"input_type": input_type, "truncate": "END"},
                timeout=timeout,
            )
            # Preserve request order.
            ordered = sorted(resp.data, key=lambda d: d.index)
            return [list(d.embedding) for d in ordered]
        except Exception as exc:
            last_err = exc
            logger.warning("NVIDIA embed attempt %d/%d failed (%s): %s",
                           attempt, retries, model_id, type(exc).__name__)
            time.sleep(1.0 * attempt)
    logger.error("NVIDIA embed failed (%s): %s", model_id, type(last_err).__name__)
    return None


def rerank(
    query: str,
    passages: List[str],
    *,
    model: str = "RERANK",
    top_n: Optional[int] = None,
    timeout: float = 60.0,
    retries: int = 2,
) -> Optional[List[Dict[str, Any]]]:
    """
    Rerank `passages` by relevance to `query` using a NeMo Retriever reranking
    NIM (dedicated /v1/ranking route). Returns a list of
    {"index": i, "score": logit} sorted best-first, or None on unavailability.
    """
    api_key = os.getenv("NVIDIA_API_KEY", "")
    if not api_key or not passages:
        return None

    try:
        import requests  # local import keeps the module importable without requests
    except Exception:
        return None

    model_id = resolve_model(model)
    if "integrate.api.nvidia.com" in BASE_URL:
        url = "https://ai.api.nvidia.com/v1/retrieval/nvidia/reranking"
    else:
        url = BASE_URL.rstrip("/") + "/ranking"
    payload = {
        "model": model_id,
        "query": {"text": query},
        "passages": [{"text": p} for p in passages],
    }
    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}

    last_err: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=timeout)
            r.raise_for_status()
            data = r.json()
            rankings = data.get("rankings") or data.get("data") or []
            out = [
                {"index": item.get("index"), "score": item.get("logit", item.get("score", 0.0))}
                for item in rankings
                if item.get("index") is not None
            ]
            out.sort(key=lambda x: x["score"], reverse=True)
            return out[:top_n] if top_n else out
        except Exception as exc:
            last_err = exc
            logger.warning("NVIDIA rerank attempt %d/%d failed (%s): %s",
                           attempt, retries, model_id, type(exc).__name__)
            time.sleep(1.0 * attempt)
    logger.error("NVIDIA rerank failed (%s): %s", model_id, type(last_err).__name__)
    return None


# ---------------------------------------------------------------------------
# Multimodal — vision (image) & speech (ASR)
# ---------------------------------------------------------------------------
def vision(
    prompt: str,
    image_b64: str,
    *,
    model: str = "VISION",
    mime: str = "image/jpeg",
    temperature: float = 0.1,
    max_tokens: int = 700,
    retries: int = 2,
    timeout: float = 90.0,
) -> Optional[str]:
    """Send a base64 image and a prompt to the configured NVIDIA vision model."""
    if not image_b64:
        _chat_status.set("invalid_request")
        return None
    messages = [{
        "role": "user",
        "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_b64}"}},
        ],
    }]
    return chat(messages, model=model, temperature=temperature, max_tokens=max_tokens, retries=retries, timeout=timeout)
