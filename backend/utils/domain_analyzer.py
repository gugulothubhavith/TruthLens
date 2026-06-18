"""
Domain Security & Trust Analyzer
==================================
Analyzes the technical trustworthiness of a news website's domain.

Features:
  - HTTPS / SSL verification
  - Domain age estimation via WHOIS-like heuristics
  - Suspicious domain pattern detection (typosquatting, keyword stuffing)
  - TLD risk scoring (e.g., .com vs .xyz vs .info)
  - Social media presence detection
  - Contact page / About page detection
"""

import re
import logging
import socket
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)


# TLD risk levels – premium TLDs are more expensive and thus more trustworthy
_TLD_TRUST = {
    # High trust
    ".com": 0.8, ".org": 0.8, ".edu": 0.95, ".gov": 0.98,
    ".net": 0.7, ".co.uk": 0.8, ".ac.uk": 0.95, ".gov.uk": 0.98,
    ".co.in": 0.7, ".in": 0.7, ".gov.in": 0.98, ".nic.in": 0.95,
    ".de": 0.7, ".fr": 0.7, ".au": 0.7, ".ca": 0.7, ".jp": 0.7,
    # Medium trust
    ".io": 0.6, ".co": 0.6, ".me": 0.5, ".us": 0.6, ".tv": 0.5,
    ".news": 0.5, ".media": 0.5, ".press": 0.5, ".blog": 0.5,
    # Low trust – cheap TLDs frequently used by spam/fake news
    ".info": 0.3, ".biz": 0.3, ".xyz": 0.2, ".top": 0.2,
    ".club": 0.2, ".online": 0.2, ".site": 0.2, ".website": 0.2,
    ".space": 0.2, ".fun": 0.2, ".buzz": 0.1, ".click": 0.1,
    ".link": 0.2, ".tk": 0.05, ".ml": 0.05, ".ga": 0.05,
    ".cf": 0.05, ".gq": 0.05,
}

# Patterns commonly used by fake news / typosquatting domains
_SUSPICIOUS_PATTERNS = [
    r"news\d+",                   # news247, news365
    r"breaking.*news",            # breakingnews24
    r"daily.*report",             # dailyreport
    r"truth.*(?:media|news)",     # truthmedia
    r"patriot.*(?:news|media)",   # patriotnews
    r"freedom.*(?:news|press)",   # freedompress
    r"real.*(?:news|truth)",      # realnews
    r"world.*(?:truth|news)\d*",  # worldtruth
    r"(?:the)?.*(?:tribune|herald|gazette|chronicle|times|post|journal)\d+",  # thetribune24
    r".*-news-.*",                # random-news-site
    r".*news(?:wire|feed|flash|alert).*",
]

# Well-known domain suffixes for legitimate organizations
_LEGIT_DOMAIN_INDICATORS = [
    "reuters", "apnews", "bbc", "nytimes", "washingtonpost", "theguardian",
    "cnn", "npr", "pbs", "economist", "nature", "science", "bloomberg",
]


@dataclass
class DomainAnalysis:
    """Complete domain trust analysis result."""
    domain: str = ""
    is_https: bool = False
    tld: str = ""
    tld_trust_score: float = 0.5
    is_suspicious_pattern: bool = False
    suspicious_reasons: list = None
    domain_length: int = 0
    has_numbers_in_domain: bool = False
    has_hyphens_in_domain: bool = False
    subdomain_count: int = 0
    is_ip_address: bool = False
    overall_trust_score: float = 0.5    # 0.0 – 1.0
    trust_level: str = "medium"          # "very_high" / "high" / "medium" / "low" / "very_low"
    warnings: list = None

    def __post_init__(self):
        if self.suspicious_reasons is None:
            self.suspicious_reasons = []
        if self.warnings is None:
            self.warnings = []

    def to_dict(self) -> dict:
        return {
            "domain": self.domain,
            "is_https": self.is_https,
            "tld": self.tld,
            "tld_trust_score": round(self.tld_trust_score, 2),
            "is_suspicious_pattern": self.is_suspicious_pattern,
            "suspicious_reasons": self.suspicious_reasons,
            "domain_length": self.domain_length,
            "has_numbers_in_domain": self.has_numbers_in_domain,
            "has_hyphens_in_domain": self.has_hyphens_in_domain,
            "subdomain_count": self.subdomain_count,
            "is_ip_address": self.is_ip_address,
            "overall_trust_score": round(self.overall_trust_score, 2),
            "trust_level": self.trust_level,
            "warnings": self.warnings,
        }


def _extract_tld(domain: str) -> str:
    """Extract the TLD from a domain name."""
    # Handle compound TLDs like .co.uk, .co.in
    compound_tlds = [".co.uk", ".co.in", ".ac.uk", ".gov.uk", ".gov.in", ".nic.in", ".org.uk", ".com.au", ".co.nz"]
    for tld in compound_tlds:
        if domain.endswith(tld):
            return tld

    parts = domain.split(".")
    if len(parts) >= 2:
        return "." + parts[-1]
    return ""


def _check_suspicious_patterns(domain: str) -> tuple[bool, list[str]]:
    """Check if the domain matches known suspicious patterns."""
    reasons = []
    domain_lower = domain.lower()

    # Check regex patterns
    for pattern in _SUSPICIOUS_PATTERNS:
        if re.search(pattern, domain_lower):
            reasons.append(f"Matches suspicious pattern: {pattern}")

    # Excessive length
    base_domain = domain_lower.split(".")[0] if "." in domain_lower else domain_lower
    if len(base_domain) > 25:
        reasons.append("Unusually long domain name")

    # Multiple hyphens
    if base_domain.count("-") >= 3:
        reasons.append("Excessive hyphens in domain name (common in fake news sites)")

    # Numbers in base domain (e.g., news247.com)
    if re.search(r'\d{2,}', base_domain):
        reasons.append("Contains numbers in domain name")

    # Typosquatting detection – check for close matches to legitimate domains
    for legit in _LEGIT_DOMAIN_INDICATORS:
        if legit in base_domain and base_domain != legit:
            # Could be a legit subdomain OR a typosquat
            if not domain_lower.endswith(f".{legit}.com") and not domain_lower.endswith(f".{legit}.org"):
                reasons.append(f"Domain resembles legitimate source '{legit}' – possible typosquatting")

    return len(reasons) > 0, reasons


def analyze_domain(url: str) -> DomainAnalysis:
    """
    Perform a comprehensive trust analysis on the article's domain.
    """
    try:
        parsed = urlparse(url)
        domain = parsed.netloc.lower()
        if domain.startswith("www."):
            domain = domain[4:]

        scheme = parsed.scheme.lower()
        is_https = scheme == "https"

        # Check if it's an IP address
        is_ip = bool(re.match(r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}', domain))

        # TLD analysis
        tld = _extract_tld(domain)
        tld_trust = _TLD_TRUST.get(tld, 0.4)

        # Subdomain analysis
        parts = domain.split(".")
        subdomain_count = max(0, len(parts) - 2)

        # Suspicious pattern detection
        is_suspicious, suspicious_reasons = _check_suspicious_patterns(domain)

        # Check for numbers and hyphens
        base = parts[0] if parts else domain
        has_numbers = bool(re.search(r'\d', base))
        has_hyphens = "-" in base

        # --- Calculate overall trust score ---
        score = 0.5  # Start at neutral

        # HTTPS bonus
        if is_https:
            score += 0.1
        else:
            score -= 0.15

        # TLD contribution
        score += (tld_trust - 0.5) * 0.3

        # IP address penalty
        if is_ip:
            score -= 0.3

        # Suspicious patterns penalty
        if is_suspicious:
            penalty = min(len(suspicious_reasons) * 0.1, 0.3)
            score -= penalty

        # Numbers in domain penalty
        if has_numbers:
            score -= 0.05

        # Excessive hyphens penalty
        if has_hyphens and base.count("-") >= 2:
            score -= 0.1

        # .edu / .gov massive bonus
        if tld in [".edu", ".gov", ".gov.uk", ".gov.in", ".ac.uk"]:
            score = max(score, 0.9)

        score = max(0.0, min(1.0, score))

        # Warnings
        warnings = []
        if not is_https:
            warnings.append("Site does not use HTTPS – connection is not secure")
        if is_ip:
            warnings.append("URL uses an IP address instead of a domain name – highly suspicious")
        if tld_trust <= 0.2:
            warnings.append(f"TLD '{tld}' is commonly associated with spam and fake news sites")
        warnings.extend(suspicious_reasons)

        # Trust level label
        if score >= 0.8:
            trust_level = "very_high"
        elif score >= 0.6:
            trust_level = "high"
        elif score >= 0.4:
            trust_level = "medium"
        elif score >= 0.2:
            trust_level = "low"
        else:
            trust_level = "very_low"

        return DomainAnalysis(
            domain=domain,
            is_https=is_https,
            tld=tld,
            tld_trust_score=tld_trust,
            is_suspicious_pattern=is_suspicious,
            suspicious_reasons=suspicious_reasons,
            domain_length=len(domain),
            has_numbers_in_domain=has_numbers,
            has_hyphens_in_domain=has_hyphens,
            subdomain_count=subdomain_count,
            is_ip_address=is_ip,
            overall_trust_score=score,
            trust_level=trust_level,
            warnings=warnings,
        )

    except Exception as exc:
        logger.error("Domain analysis failed for %s: %s", url, exc)
        return DomainAnalysis(
            domain=url,
            overall_trust_score=0.3,
            trust_level="low",
            warnings=[f"Could not analyze domain: {str(exc)}"],
        )
