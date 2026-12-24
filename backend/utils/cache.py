"""
Caching (plan §12)
==================
A small thread-safe TTL cache. Used as a verdict cache keyed by claim hash so
repeated claims return instantly, and available as a generic prompt/embedding
cache. In-memory (per-process); swap for Redis in a multi-worker deployment.
"""

from __future__ import annotations

import os
import time
import hashlib
import threading
from typing import Any, Optional, Dict


class TTLCache:
    def __init__(self, ttl: int = 3600, maxsize: int = 512):
        self.ttl = ttl
        self.maxsize = maxsize
        self._d: Dict[str, tuple] = {}
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def _k(key: Any) -> str:
        return hashlib.sha256(str(key).encode("utf-8")).hexdigest()

    def get(self, key: Any) -> Optional[Any]:
        k = self._k(key)
        with self._lock:
            v = self._d.get(k)
            if not v:
                self.misses += 1
                return None
            expires, val = v
            if expires < time.time():
                self._d.pop(k, None)
                self.misses += 1
                return None
            self.hits += 1
            return val

    def set(self, key: Any, val: Any) -> None:
        k = self._k(key)
        with self._lock:
            if len(self._d) >= self.maxsize and k not in self._d:
                # evict the entry closest to expiry
                oldest = min(self._d, key=lambda x: self._d[x][0])
                self._d.pop(oldest, None)
            self._d[k] = (time.time() + self.ttl, val)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()

    def stats(self) -> Dict[str, Any]:
        total = self.hits + self.misses
        return {
            "size": len(self._d),
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": round(self.hits / total, 3) if total else 0.0,
            "ttl_seconds": self.ttl,
        }


# Shared verdict cache (repeated claims → instant).
verdict_cache = TTLCache(
    ttl=int(os.getenv("TL_VERDICT_TTL", "21600")),   # 6h default
    maxsize=int(os.getenv("TL_VERDICT_CACHE_SIZE", "1000")),
)
