"""
DEPRECATED MODULE — kept only for backward compatibility.
==========================================================
The Gemini-based analyzer has been removed. TruthLens Forensics now runs on NVIDIA
NIM exclusively. All names below are re-exported from `utils.nvidia_llm`.

Import from `utils.nvidia_llm` directly in new code.
"""

from utils.nvidia_llm import (  # noqa: F401
    ClaimAnalysis,
    ToneAnalysis,
    CredibilityBreakdown,
    FullAnalysisResult,
    extract_claims,
    analyze_tone,
    generate_final_verdict,
)

__all__ = [
    "ClaimAnalysis",
    "ToneAnalysis",
    "CredibilityBreakdown",
    "FullAnalysisResult",
    "extract_claims",
    "analyze_tone",
    "generate_final_verdict",
]
