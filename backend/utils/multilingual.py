"""
Multilingual support (plan §7)
==============================
Offline language detection (Unicode-script + stopword voting) so non-English
claims are routed correctly, plus a translate_summary() that uses NVIDIA NIM
when available and otherwise passes text through unchanged.

The retrieval stack is already multilingual (NeMo Retriever
llama-3.2-nv-embedqa/rerankqa cover 26 languages), so cross-lingual evidence
works without translating the claim — we only translate the final summary into
the reader's locale.
"""

from __future__ import annotations

import re
import logging
from typing import Dict

from utils import nvidia_gateway as nv

logger = logging.getLogger("TruthLensAI.Multilingual")

LANG_NAMES = {
    "en": "English", "es": "Spanish", "fr": "French", "de": "German",
    "it": "Italian", "pt": "Portuguese", "nl": "Dutch", "ru": "Russian",
    "ar": "Arabic", "hi": "Hindi", "zh": "Chinese", "ja": "Japanese",
    "ko": "Korean", "he": "Hebrew", "el": "Greek", "th": "Thai",
}

# Compact stopword sets for Latin-script disambiguation.
_STOP = {
    "en": {"the", "and", "is", "of", "to", "in", "that", "it", "for", "you", "with", "this", "are", "was"},
    "es": {"el", "la", "de", "que", "y", "en", "los", "un", "por", "con", "una", "para", "se", "no"},
    "fr": {"le", "la", "de", "et", "les", "des", "un", "une", "est", "que", "pour", "dans", "qui", "pas"},
    "de": {"der", "die", "das", "und", "ist", "ein", "zu", "den", "mit", "von", "nicht", "auch", "auf", "eine"},
    "it": {"il", "la", "di", "che", "e", "un", "per", "con", "non", "una", "sono", "gli", "del", "le"},
    "pt": {"o", "a", "de", "que", "e", "do", "da", "em", "um", "para", "com", "nao", "uma", "os"},
    "nl": {"de", "het", "een", "en", "van", "is", "dat", "op", "te", "met", "niet", "voor", "zijn", "aan"},
}


def _script(text: str) -> str:
    """Detect the dominant non-Latin script, or 'latin'."""
    has_hira_kata = any("぀" <= c <= "ヿ" for c in text)
    for c in text:
        if "가" <= c <= "힯":
            return "ko"
        if "一" <= c <= "鿿":
            return "ja" if has_hira_kata else "zh"
        if "぀" <= c <= "ヿ":
            return "ja"
        if "؀" <= c <= "ۿ":
            return "ar"
        if "Ѐ" <= c <= "ӿ":
            return "ru"
        if "ऀ" <= c <= "ॿ":
            return "hi"
        if "֐" <= c <= "׿":
            return "he"
        if "Ͱ" <= c <= "Ͽ":
            return "el"
        if "฀" <= c <= "๿":
            return "th"
    return "latin"


def detect_language(text: str) -> Dict:
    """Return {language, name, confidence, script} for a piece of text."""
    if not text or not text.strip():
        return {"language": "und", "name": "Unknown", "confidence": 0.0, "script": "none"}

    scr = _script(text)
    if scr not in ("latin",):
        return {"language": scr, "name": LANG_NAMES.get(scr, scr), "confidence": 0.92, "script": scr}

    words = re.findall(r"[a-zà-ÿ]+", text.lower())
    if not words:
        return {"language": "und", "name": "Unknown", "confidence": 0.0, "script": "latin"}

    scores = {lang: sum(1 for w in words if w in sw) for lang, sw in _STOP.items()}
    best = max(scores, key=lambda k: scores[k])
    total_hits = sum(scores.values())
    if scores[best] == 0:
        # Latin script but no stopword hits — default to English, low confidence.
        return {"language": "en", "name": "English", "confidence": 0.35, "script": "latin"}
    confidence = min(0.95, 0.4 + scores[best] / max(total_hits, 1) * 0.55)
    return {"language": best, "name": LANG_NAMES[best], "confidence": round(confidence, 2), "script": "latin"}


def is_english(text: str) -> bool:
    return detect_language(text).get("language") == "en"


def translate_summary(text: str, target_lang: str = "en") -> str:
    """
    Translate a short summary into target_lang using NVIDIA NIM. Returns the
    original text unchanged if the LLM is unavailable or already in-language.
    """
    if not text or target_lang == "und":
        return text
    src = detect_language(text).get("language")
    if src == target_lang:
        return text
    target_name = LANG_NAMES.get(target_lang, target_lang)
    out = nv.chat(
        [
            {"role": "system", "content": f"Translate the user's text into {target_name}. Output only the translation."},
            {"role": "user", "content": text},
        ],
        model="GENERAL", temperature=0.1, max_tokens=800,
    )
    return out or text
