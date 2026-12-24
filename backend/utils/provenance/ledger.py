"""
Transparency-log verdict ledger (plan §10)
==========================================
An append-only, hash-chained, Merkle-rooted log of verdicts — modelled on
Certificate Transparency. Each entry commits to the previous one, so any later
tampering with a past verdict is detectable. Optional RSA signing per entry.

Pure-Python (hashlib); no external services. The log is one JSON object per line
in `provenance_ledger.jsonl` (override with TL_LEDGER_PATH).
"""

from __future__ import annotations

import os
import json
import hashlib
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional

logger = logging.getLogger("TruthLensAI.Ledger")

LEDGER_PATH = Path(os.getenv("TL_LEDGER_PATH",
                             str(Path(__file__).resolve().parents[2] / "provenance_ledger.jsonl")))
GENESIS = "0" * 64
_lock = threading.Lock()


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _payload_hash(payload: Dict) -> str:
    return _sha(_canon(payload))


def _entry_hash(seq: int, ts: str, payload_hash: str, prev_hash: str) -> str:
    return _sha(f"{seq}|{ts}|{payload_hash}|{prev_hash}")


def _read_all() -> List[Dict]:
    if not LEDGER_PATH.exists():
        return []
    out: List[Dict] = []
    with open(LEDGER_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except Exception:
                    pass
    return out


def _sign(entry_hash: str) -> Optional[str]:
    key_path = os.getenv("TL_LEDGER_KEY_PATH", "")
    if not key_path or not os.path.exists(key_path):
        return None
    try:
        import base64
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        with open(key_path, "rb") as f:
            priv = serialization.load_pem_private_key(f.read(), password=None)
        sig = priv.sign(entry_hash.encode(), padding.PKCS1v15(), hashes.SHA256())  # type: ignore[union-attr]
        return base64.b64encode(sig).decode()
    except Exception as e:
        logger.error("ledger signing failed: %s", e)
        return None


def append(payload: Dict[str, Any], ts: Optional[str] = None) -> Dict[str, Any]:
    """Append a verdict record; returns the committed entry."""
    with _lock:
        entries = _read_all()
        seq = (entries[-1]["seq"] + 1) if entries else 0
        prev = entries[-1]["entry_hash"] if entries else GENESIS
        ts = ts or datetime.now(timezone.utc).isoformat()
        ph = _payload_hash(payload)
        eh = _entry_hash(seq, ts, ph, prev)
        entry = {"seq": seq, "ts": ts, "payload": payload,
                 "payload_hash": ph, "prev_hash": prev, "entry_hash": eh}
        sig = _sign(eh)
        if sig:
            entry["signature"] = sig
        LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LEDGER_PATH, "a", encoding="utf-8") as f:
            f.write(_canon(entry) + "\n")
        return entry


def merkle_root(hashes: Optional[List[str]] = None) -> str:
    if hashes is None:
        hashes = [e["entry_hash"] for e in _read_all()]
    if not hashes:
        return GENESIS
    level = list(hashes)
    while len(level) > 1:
        nxt = []
        for i in range(0, len(level), 2):
            a = level[i]
            b = level[i + 1] if i + 1 < len(level) else a
            nxt.append(_sha(a + b))
        level = nxt
    return level[0]


def verify_chain() -> Dict[str, Any]:
    """Recompute the whole chain; detect any tampering or broken links."""
    entries = _read_all()
    prev = GENESIS
    for i, e in enumerate(entries):
        if e.get("seq") != i:
            return {"ok": False, "count": len(entries), "broken_at": i, "reason": "sequence out of order"}
        ph = _payload_hash(e.get("payload", {}))
        if ph != e.get("payload_hash"):
            return {"ok": False, "count": len(entries), "broken_at": i, "reason": "payload tampered"}
        if e.get("prev_hash") != prev:
            return {"ok": False, "count": len(entries), "broken_at": i, "reason": "broken link to previous entry"}
        if _entry_hash(e["seq"], e["ts"], ph, prev) != e.get("entry_hash"):
            return {"ok": False, "count": len(entries), "broken_at": i, "reason": "entry hash mismatch"}
        prev = e["entry_hash"]
    return {"ok": True, "count": len(entries),
            "merkle_root": merkle_root([e["entry_hash"] for e in entries])}


def recent(n: int = 20) -> List[Dict]:
    return _read_all()[-n:][::-1]


def get_by_analysis_id(aid: str) -> Optional[Dict]:
    for e in _read_all():
        if str(e.get("payload", {}).get("analysis_id")) == str(aid):
            return e
    return None
