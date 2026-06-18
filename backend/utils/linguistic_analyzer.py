"""
Advanced Linguistic Analyzer
==============================
Deep NLP-based analysis of article text without requiring any ML models.
All analysis is performed using pure Python algorithms.

Features:
  - Flesch-Kincaid Readability Score
  - Gunning Fog Index
  - Sentiment polarity detection
  - Emotional language density measurement
  - Clickbait headline pattern detection
  - ALL-CAPS abuse detection
  - Exclamation/question mark abuse detection
  - Named Entity density estimation
  - Statistical text complexity metrics
  - Propaganda keyword scanning
"""

import re
import math
import logging
from dataclasses import dataclass, field
from typing import Optional
from collections import Counter

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Lexicons
# ---------------------------------------------------------------------------

# Words that carry strong emotional weight (positive or negative)
_EMOTIONAL_WORDS = {
    # Fear / Danger
    "alarming", "terrifying", "shocking", "devastating", "catastrophic",
    "horrifying", "nightmare", "deadly", "crisis", "threat", "danger",
    "panic", "emergency", "collapse", "destroyed", "annihilated", "lethal",
    # Anger / Outrage
    "outrageous", "disgusting", "appalling", "shameful", "corrupt",
    "scandal", "betrayal", "treachery", "heinous", "atrocious", "abhorrent",
    # Sensationalism
    "unbelievable", "incredible", "bombshell", "explosive", "jaw-dropping",
    "mind-blowing", "unprecedented", "breaking", "exclusive", "exposed",
    "revealed", "secret", "hidden", "cover-up", "conspiracy", "leaked",
    # Superlatives & Absolutes
    "always", "never", "everyone", "nobody", "worst", "best", "greatest",
    "biggest", "massive", "enormous", "ultimate", "absolute", "total",
    "completely", "entirely", "definitely", "undeniable", "proven",
    # Manipulative
    "must-read", "urgent", "warning", "alert", "banned", "censored",
    "silenced", "mainstream media", "fake news", "wake up", "sheeple",
    "they don't want you to know", "what they're hiding",
}

# Clickbait headline patterns
_CLICKBAIT_PATTERNS = [
    r"you\s*(?:won'?t|will\s*(?:not|never))\s*believe",
    r"what\s+happens?\s+next\s+(?:will|is)",
    r"(?:this|these)\s+\d+\s+(?:things?|reasons?|ways?|facts?|tips?|tricks?|secrets?)",
    r"(?:doctors?|scientists?|experts?)\s+(?:hate|don'?t\s+want)",
    r"one\s+(?:weird|simple|easy)\s+trick",
    r"(?:is|are)\s+(?:dead|dying|over|finished)",
    r"gone\s+(?:wrong|viral|too\s+far)",
    r"(?:you|everyone)\s+(?:need|should)\s+(?:to\s+)?(?:know|see|read|watch|hear)",
    r"will\s+(?:blow|change)\s+your\s+mind",
    r"(?:the\s+)?(?:real|actual|true)\s+(?:reason|story|truth)",
    r"(?:finally|just)\s+(?:revealed|exposed|confirmed|admitted)",
    r"here'?s?\s+(?:why|what|how)",
    r"this\s+is\s+(?:why|what|how)",
    r"can'?t\s+(?:stop|believe|handle)",
    r"(?:literally|actually)\s+(?:the\s+)?(?:worst|best|most)",
]

# Propaganda / Logical fallacy indicators
_PROPAGANDA_KEYWORDS = {
    "appeal_to_fear": ["threat", "danger", "terrif", "catastroph", "doom", "apocalyp", "warned", "risk of extinction"],
    "appeal_to_authority": ["experts say", "scientists confirm", "doctors agree", "according to sources", "studies show", "research proves"],
    "bandwagon": ["everyone knows", "most people agree", "the majority", "it's obvious that", "clearly", "no one disputes"],
    "false_dilemma": ["either we", "the only option", "if we don't", "there's no alternative", "you're either", "with us or against"],
    "ad_hominem": ["incompetent", "stupid", "idiot", "moron", "clown", "fool", "liar", "fraud", "corrupt"],
    "loaded_language": list(_EMOTIONAL_WORDS)[:20],
    "whataboutism": ["what about", "but what about", "but they also", "but the other side"],
    "cherry_picking": ["exposed", "exposed the truth", "they don't tell you", "what they hide", "the media won't report"],
    "straw_man": ["they want you to believe", "they claim that", "they would have you think"],
    "appeal_to_emotion": ["think of the children", "innocent lives", "how would you feel", "imagine if"],
}


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------
@dataclass
class ReadabilityMetrics:
    """Text readability and complexity scores."""
    flesch_reading_ease: float = 0.0      # 0-100 (higher = easier to read)
    flesch_kincaid_grade: float = 0.0     # US grade level
    gunning_fog_index: float = 0.0        # Years of formal education needed
    avg_sentence_length: float = 0.0
    avg_word_length: float = 0.0
    avg_syllables_per_word: float = 0.0
    vocabulary_richness: float = 0.0      # Type-token ratio (0-1)
    reading_level: str = ""               # "elementary" / "middle_school" / "high_school" / "college" / "graduate"

    def to_dict(self) -> dict:
        return {
            "flesch_reading_ease": round(self.flesch_reading_ease, 1),
            "flesch_kincaid_grade": round(self.flesch_kincaid_grade, 1),
            "gunning_fog_index": round(self.gunning_fog_index, 1),
            "avg_sentence_length": round(self.avg_sentence_length, 1),
            "avg_word_length": round(self.avg_word_length, 1),
            "avg_syllables_per_word": round(self.avg_syllables_per_word, 2),
            "vocabulary_richness": round(self.vocabulary_richness, 3),
            "reading_level": self.reading_level,
        }


@dataclass
class SentimentResult:
    """Sentiment analysis result using keyword-based approach."""
    polarity: str = "neutral"         # "very_negative" / "negative" / "neutral" / "positive" / "very_positive"
    polarity_score: float = 0.0       # -1.0 to +1.0
    subjectivity_score: float = 0.0   # 0.0 (objective) to 1.0 (subjective)
    emotional_density: float = 0.0    # Fraction of words that are emotional
    dominant_emotion: str = "neutral" # "fear" / "anger" / "joy" / "sadness" / "neutral"

    def to_dict(self) -> dict:
        return {
            "polarity": self.polarity,
            "polarity_score": round(self.polarity_score, 3),
            "subjectivity_score": round(self.subjectivity_score, 3),
            "emotional_density": round(self.emotional_density, 4),
            "dominant_emotion": self.dominant_emotion,
        }


@dataclass
class ClickbaitAnalysis:
    """Clickbait detection analysis."""
    is_clickbait: bool = False
    clickbait_score: float = 0.0      # 0.0 – 1.0
    matched_patterns: list = field(default_factory=list)
    title_caps_ratio: float = 0.0
    exclamation_count: int = 0
    question_in_title: bool = False

    def to_dict(self) -> dict:
        return {
            "is_clickbait": self.is_clickbait,
            "clickbait_score": round(self.clickbait_score, 2),
            "matched_patterns": self.matched_patterns,
            "title_caps_ratio": round(self.title_caps_ratio, 2),
            "exclamation_count": self.exclamation_count,
            "question_in_title": self.question_in_title,
        }


@dataclass
class PropagandaAnalysis:
    """Propaganda technique detection results."""
    techniques_found: list = field(default_factory=list)
    total_indicators: int = 0
    propaganda_density: float = 0.0    # 0.0 – 1.0
    risk_level: str = "low"            # "low" / "medium" / "high" / "very_high"

    def to_dict(self) -> dict:
        return {
            "techniques_found": self.techniques_found,
            "total_indicators": self.total_indicators,
            "propaganda_density": round(self.propaganda_density, 4),
            "risk_level": self.risk_level,
        }


@dataclass
class LinguisticReport:
    """Complete linguistic analysis report."""
    readability: Optional[dict] = None
    sentiment: Optional[dict] = None
    clickbait: Optional[dict] = None
    propaganda: Optional[dict] = None
    text_statistics: Optional[dict] = None

    def to_dict(self) -> dict:
        return {
            "readability": self.readability,
            "sentiment": self.sentiment,
            "clickbait": self.clickbait,
            "propaganda": self.propaganda,
            "text_statistics": self.text_statistics,
        }


# ---------------------------------------------------------------------------
# Syllable Counting
# ---------------------------------------------------------------------------
def _count_syllables(word: str) -> int:
    """Estimate the number of syllables in a word."""
    word = word.lower().strip()
    if not word:
        return 0
    if len(word) <= 3:
        return 1

    # Remove trailing 'e' (silent e rule)
    word = re.sub(r'e$', '', word)

    # Count vowel groups
    vowel_groups = re.findall(r'[aeiouy]+', word)
    count = len(vowel_groups)

    return max(count, 1)


def _count_complex_words(words: list[str]) -> int:
    """Count words with 3+ syllables (for Gunning Fog)."""
    return sum(1 for w in words if _count_syllables(w) >= 3)


# ---------------------------------------------------------------------------
# Analysis Functions
# ---------------------------------------------------------------------------
def analyze_readability(text: str) -> ReadabilityMetrics:
    """Compute readability metrics for the given text."""
    sentences = [s.strip() for s in re.split(r'[.!?]+', text) if len(s.strip()) > 3]
    words = re.findall(r'\b[a-zA-Z]+\b', text)

    if not sentences or not words:
        return ReadabilityMetrics()

    num_sentences = len(sentences)
    num_words = len(words)
    num_syllables = sum(_count_syllables(w) for w in words)
    num_complex = _count_complex_words(words)

    avg_sentence_len = num_words / max(num_sentences, 1)
    avg_syllables_per_word = num_syllables / max(num_words, 1)
    avg_word_len = sum(len(w) for w in words) / max(num_words, 1)

    # Unique words / total words
    unique_words = set(w.lower() for w in words)
    vocabulary_richness = len(unique_words) / max(num_words, 1)

    # Flesch Reading Ease
    fre = 206.835 - (1.015 * avg_sentence_len) - (84.6 * avg_syllables_per_word)
    fre = max(0, min(100, fre))

    # Flesch-Kincaid Grade Level
    fkgl = (0.39 * avg_sentence_len) + (11.8 * avg_syllables_per_word) - 15.59
    fkgl = max(0, fkgl)

    # Gunning Fog Index
    fog = 0.4 * (avg_sentence_len + 100 * (num_complex / max(num_words, 1)))
    fog = max(0, fog)

    # Determine reading level
    if fkgl <= 5:
        level = "elementary"
    elif fkgl <= 8:
        level = "middle_school"
    elif fkgl <= 12:
        level = "high_school"
    elif fkgl <= 16:
        level = "college"
    else:
        level = "graduate"

    return ReadabilityMetrics(
        flesch_reading_ease=fre,
        flesch_kincaid_grade=fkgl,
        gunning_fog_index=fog,
        avg_sentence_length=avg_sentence_len,
        avg_word_length=avg_word_len,
        avg_syllables_per_word=avg_syllables_per_word,
        vocabulary_richness=vocabulary_richness,
        reading_level=level,
    )


def analyze_sentiment(text: str) -> SentimentResult:
    """Keyword-based sentiment and emotional analysis."""
    words = re.findall(r'\b[a-zA-Z]+\b', text.lower())
    if not words:
        return SentimentResult()

    total_words = len(words)

    # Positive / negative word lists (simplified)
    positive_words = {
        "good", "great", "excellent", "wonderful", "amazing", "fantastic",
        "positive", "success", "successful", "achievement", "progress",
        "improvement", "benefit", "hope", "hopeful", "optimistic", "victory",
        "win", "winning", "advance", "breakthrough", "innovative", "inspiring",
    }
    negative_words = {
        "bad", "terrible", "awful", "horrible", "devastating", "crisis",
        "failure", "failed", "disaster", "catastrophe", "threat", "danger",
        "death", "killed", "murdered", "attack", "violence", "war",
        "corruption", "scandal", "problem", "issue", "concern", "fear",
        "worried", "alarming", "decline", "collapse", "destroyed",
    }

    pos_count = sum(1 for w in words if w in positive_words)
    neg_count = sum(1 for w in words if w in negative_words)
    emotional_count = sum(1 for w in words if w in _EMOTIONAL_WORDS)

    # Polarity score (-1 to +1)
    total_sentiment = pos_count + neg_count
    if total_sentiment > 0:
        polarity_score = (pos_count - neg_count) / total_sentiment
    else:
        polarity_score = 0.0

    # Subjectivity (ratio of opinion/emotional words)
    opinion_words = {"think", "believe", "feel", "seem", "appear", "suggest",
                     "opinion", "argue", "claim", "allege", "reportedly",
                     "apparently", "perhaps", "maybe", "might", "could"}
    opinion_count = sum(1 for w in words if w in opinion_words)
    subjectivity = (emotional_count + opinion_count) / max(total_words, 1)
    subjectivity = min(subjectivity * 5, 1.0)  # Scale up

    # Emotional density
    emotional_density = emotional_count / max(total_words, 1)

    # Determine polarity label
    if polarity_score > 0.3:
        polarity = "very_positive"
    elif polarity_score > 0.1:
        polarity = "positive"
    elif polarity_score < -0.3:
        polarity = "very_negative"
    elif polarity_score < -0.1:
        polarity = "negative"
    else:
        polarity = "neutral"

    # Dominant emotion (simplified)
    fear_words = {"fear", "threat", "danger", "terror", "panic", "alarming", "crisis", "deadly", "lethal"}
    anger_words = {"outrage", "disgusting", "corrupt", "scandal", "shameful", "appalling", "atrocious"}
    fear_count = sum(1 for w in words if w in fear_words)
    anger_count = sum(1 for w in words if w in anger_words)

    if fear_count > anger_count and fear_count > 0:
        dominant_emotion = "fear"
    elif anger_count > fear_count and anger_count > 0:
        dominant_emotion = "anger"
    elif polarity_score > 0.2:
        dominant_emotion = "joy"
    elif polarity_score < -0.2:
        dominant_emotion = "sadness"
    else:
        dominant_emotion = "neutral"

    return SentimentResult(
        polarity=polarity,
        polarity_score=polarity_score,
        subjectivity_score=subjectivity,
        emotional_density=emotional_density,
        dominant_emotion=dominant_emotion,
    )


def analyze_clickbait(title: str, text: str) -> ClickbaitAnalysis:
    """Detect clickbait patterns in the headline and article."""
    if not title:
        return ClickbaitAnalysis()

    score = 0.0
    matched = []

    # Check title against clickbait patterns
    title_lower = title.lower()
    for pattern in _CLICKBAIT_PATTERNS:
        if re.search(pattern, title_lower):
            matched.append(pattern)
            score += 0.15

    # ALL CAPS ratio in title
    caps_words = [w for w in title.split() if w.isupper() and len(w) > 1]
    all_words = [w for w in title.split() if len(w) > 1]
    caps_ratio = len(caps_words) / max(len(all_words), 1)
    if caps_ratio > 0.5:
        score += 0.2
    elif caps_ratio > 0.2:
        score += 0.1

    # Exclamation marks
    exc_count = title.count("!") + title.count("‼")
    if exc_count >= 3:
        score += 0.2
    elif exc_count >= 1:
        score += 0.1

    # Question in title (curiosity gap technique)
    has_question = "?" in title
    if has_question:
        score += 0.05

    # Numbers in title (listicle pattern)
    if re.search(r'^\d+\s', title):
        score += 0.05

    # Emotional words in title
    title_words = set(title_lower.split())
    emotional_in_title = title_words & _EMOTIONAL_WORDS
    if len(emotional_in_title) >= 3:
        score += 0.15
    elif len(emotional_in_title) >= 1:
        score += 0.05

    score = min(score, 1.0)

    return ClickbaitAnalysis(
        is_clickbait=score >= 0.4,
        clickbait_score=score,
        matched_patterns=matched[:5],
        title_caps_ratio=caps_ratio,
        exclamation_count=exc_count,
        question_in_title=has_question,
    )


def detect_propaganda(text: str) -> PropagandaAnalysis:
    """Scan text for propaganda techniques and logical fallacies."""
    text_lower = text.lower()
    techniques_found = []
    total_indicators = 0

    for technique, keywords in _PROPAGANDA_KEYWORDS.items():
        hits = 0
        for keyword in keywords:
            if keyword.lower() in text_lower:
                hits += 1
        if hits >= 2:
            techniques_found.append({
                "technique": technique.replace("_", " ").title(),
                "indicator_count": hits,
            })
            total_indicators += hits

    # Propaganda density
    word_count = len(text.split())
    density = total_indicators / max(word_count, 1)

    # Risk level
    if len(techniques_found) >= 5 or density > 0.02:
        risk_level = "very_high"
    elif len(techniques_found) >= 3 or density > 0.01:
        risk_level = "high"
    elif len(techniques_found) >= 1:
        risk_level = "medium"
    else:
        risk_level = "low"

    return PropagandaAnalysis(
        techniques_found=techniques_found,
        total_indicators=total_indicators,
        propaganda_density=density,
        risk_level=risk_level,
    )


def get_text_statistics(text: str) -> dict:
    """Compute detailed text statistics."""
    words = text.split()
    sentences = [s.strip() for s in re.split(r'[.!?]+', text) if s.strip()]
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chars = len(text)

    # Quoted text detection
    quotes = re.findall(r'"[^"]{10,}"', text) + re.findall(r'"[^"]{10,}"', text)

    # URL count
    urls = re.findall(r'https?://\S+', text)

    # Number density (articles with too many numbers might be data-heavy or manipulative)
    numbers = re.findall(r'\b\d+(?:\.\d+)?(?:%|million|billion|thousand)?\b', text)

    return {
        "character_count": chars,
        "word_count": len(words),
        "sentence_count": len(sentences),
        "paragraph_count": len(paragraphs),
        "avg_paragraph_length_words": round(len(words) / max(len(paragraphs), 1), 1),
        "quoted_passages": len(quotes),
        "urls_found": len(urls),
        "numbers_found": len(numbers),
        "estimated_reading_time_minutes": round(len(words) / 250, 1),
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def full_linguistic_analysis(text: str, title: str = "") -> LinguisticReport:
    """
    Run a comprehensive linguistic analysis on the article text.
    Returns a complete report with readability, sentiment, clickbait, and propaganda analysis.
    """
    readability = analyze_readability(text)
    sentiment = analyze_sentiment(text)
    clickbait = analyze_clickbait(title, text)
    propaganda = detect_propaganda(text)
    stats = get_text_statistics(text)

    return LinguisticReport(
        readability=readability.to_dict(),
        sentiment=sentiment.to_dict(),
        clickbait=clickbait.to_dict(),
        propaganda=propaganda.to_dict(),
        text_statistics=stats,
    )
