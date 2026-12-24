"""
Rate limiting (plan §13)
========================
A simple per-key token-bucket limiter (default: per client IP) for the heavy
analysis endpoints. In-memory; swap for a shared store in a multi-worker setup.
"""

from __future__ import annotations

import time
import threading
from typing import Dict


class RateLimiter:
    def __init__(self, rate_per_min: int = 120, burst: int = 0):
        self.rate = max(1, rate_per_min) / 60.0   # tokens per second
        self.capacity = burst or max(1, rate_per_min)
        self._buckets: Dict[str, list] = {}        # key -> [tokens, last_ts]
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.time()
        with self._lock:
            tokens, last = self._buckets.get(key, [self.capacity, now])
            tokens = min(self.capacity, tokens + (now - last) * self.rate)
            if tokens < 1.0:
                self._buckets[key] = [tokens, now]
                return False
            self._buckets[key] = [tokens - 1.0, now]
            return True
