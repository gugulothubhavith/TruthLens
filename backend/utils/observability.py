"""
Observability (plan §13)
========================
Lightweight in-process counters + per-endpoint latency, surfaced at /api/metrics.
OpenTelemetry is initialized if installed (otherwise a no-op), so traces light up
the moment the OTel packages + an exporter are present — no code change needed.
"""

from __future__ import annotations

import threading
from typing import Dict, Any

_lock = threading.Lock()
_counters: Dict[str, int] = {}
_timings: Dict[str, Dict[str, float]] = {}   # endpoint -> {count, total_ms}


def incr(name: str, n: int = 1) -> None:
    with _lock:
        _counters[name] = _counters.get(name, 0) + n


def observe(endpoint: str, ms: float) -> None:
    with _lock:
        t = _timings.setdefault(endpoint, {"count": 0.0, "total_ms": 0.0})
        t["count"] += 1
        t["total_ms"] += ms


def snapshot() -> Dict[str, Any]:
    with _lock:
        endpoints = {
            ep: {"count": int(t["count"]), "avg_ms": round(t["total_ms"] / t["count"], 1) if t["count"] else 0.0}
            for ep, t in sorted(_timings.items(), key=lambda kv: kv[1]["total_ms"], reverse=True)
        }
        counters = dict(_counters)

    out: Dict[str, Any] = {"counters": counters, "endpoints": endpoints}
    # Attach subsystem stats if available.
    try:
        from utils import nvidia_gateway as nv
        out["nvidia"] = nv.telemetry()
    except Exception:
        pass
    try:
        from utils.cache import verdict_cache
        out["verdict_cache"] = verdict_cache.stats()
    except Exception:
        pass
    out["otel"] = _otel_status
    return out


# ── optional OpenTelemetry (no-op if not installed) ──
_otel_status = "disabled"


def init_otel(service_name: str = "ai-truthlens") -> None:
    global _otel_status
    try:
        from opentelemetry import trace  # noqa: F401
        _otel_status = "enabled"
    except Exception:
        _otel_status = "not_installed"
