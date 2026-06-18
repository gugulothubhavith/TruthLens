"""
Entity Extractor & Analyzer — Layer 5C, 5D, 5E, 5F
====================================================
Performs regex-based Named Entity Recognition, Sentiment/Stance detection
using TextBlob, and Contradiction (negation) detection.
Includes Advanced Stylometric Bot/Propaganda Detection and SVO Contradiction Parsing.
Pure algorithmic NLP.
"""

import re
import logging
from typing import List, Dict, Tuple
from textblob import TextBlob
import yake
import nltk

try:
    nltk.data.find('tokenizers/punkt_tab')
except LookupError:
    nltk.download('punkt_tab', quiet=True)
try:
    nltk.data.find('taggers/averaged_perceptron_tagger_eng')
except LookupError:
    nltk.download('averaged_perceptron_tagger_eng', quiet=True)
try:
    nltk.data.find('taggers/averaged_perceptron_tagger')
except LookupError:
    nltk.download('averaged_perceptron_tagger')

logger = logging.getLogger("TruthLensAI.EntityExtractor")

# Regex patterns for fast NER
NER_PATTERNS = {
    "DATE": r"\b(?:19|20)\d{2}\b|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{1,2}(?:st|nd|rd|th)?(?:, \d{4})?\b",
    "NUMBER": r"\b\d{1,3}(?:,\d{3})*(?:\.\d+)?\b|\b\d+\b",
    "URL": r"https?://(?:[-\w.]|(?:%[\da-fA-F]{2}))+",
}

NEGATION_WORDS = {"not", "never", "false", "denied", "contrary", "disputed", "fake", "hoax", "debunked", "untrue", "lie", "fabricated"}
SUPPORT_WORDS = {"confirmed", "true", "accurate", "verified", "correct", "evidence", "proven", "real"}

def extract_keywords_yake(text: str, top_n: int = 5) -> List[str]:
    """Uses YAKE to extract top keywords algorithmically."""
    if not text:
        return []
    try:
        kw_extractor = yake.KeywordExtractor(lan="en", n=2, dedupLim=0.9, top=top_n, features=None)
        keywords = kw_extractor.extract_keywords(text)
        return [kw for kw, score in keywords]
    except Exception as e:
        logger.debug("YAKE error: %s", e)
        return list(set(re.findall(r'\b[a-zA-Z]{5,}\b', text.lower())))[:top_n]


def extract_entities(text: str) -> Dict[str, List[str]]:
    """Extract dates and numbers using regex."""
    entities = {}
    for label, pattern in NER_PATTERNS.items():
        matches = re.findall(pattern, text)
        if matches:
            entities[label] = list(set(matches))
    return entities


def analyze_stylometry(text: str) -> float:
    """
    Advanced Stylometric Propaganda & Bot Detection.
    Returns a 'spam/bot' probability score (0.0 to 1.0).
    High score means it's likely manipulative, emotional, or bot-generated.
    """
    if not text or len(text) < 50:
        return 0.0

    # 1. Punctuation density (too many !!! or ???)
    exclamations = text.count('!')
    questions = text.count('?')
    caps_words = len(re.findall(r'\b[A-Z]{3,}\b', text))
    
    words = text.split()
    total_words = len(words)
    
    # 2. Lexical diversity (bots / spam often repeat)
    unique_words = len(set(words))
    lexical_diversity = unique_words / total_words if total_words > 0 else 1.0

    # Score calculation
    score = 0.0
    if exclamations / total_words > 0.01: score += 0.3
    if caps_words / total_words > 0.05: score += 0.3
    if lexical_diversity < 0.4: score += 0.4 # Highly repetitive
    
    return min(score, 1.0)


def extract_svo(text: str) -> List[str]:
    """
    Basic SVO (Subject-Verb-Object) approximation using NLTK POS tagging.
    Returns a list of significant noun/verb chunks to mathematically compare.
    """
    tokens = nltk.word_tokenize(text)
    tags = nltk.pos_tag(tokens)
    
    # Extract Nouns and Verbs (approximation of SVO tree)
    svo_chunks = [word.lower() for word, tag in tags if tag.startswith('NN') or tag.startswith('VB')]
    return svo_chunks


def analyze_stance(claim: str, quote: str, claim_keywords: List[str]) -> Tuple[bool, bool, float]:
    """
    Analyzes whether a quote supports or contradicts the claim using
    advanced targeted negation and explicit marker detection.
    """
    quote_lower = quote.lower()
    sentiment = TextBlob(quote).sentiment.polarity
    
    contradiction_markers = {"denied", "contrary", "disputed", "fake", "hoax", "debunked", "untrue", "lie", "fabricated", "false"}
    support_markers = {"confirmed", "true", "accurate", "verified", "correct", "evidence", "proven", "real"}
    
    if any(re.search(rf"\b{w}\b", quote_lower) for w in contradiction_markers):
        return False, True, float(sentiment)
    
    if any(re.search(rf"\b{w}\b", quote_lower) for w in support_markers):
        return True, False, float(sentiment)
        
    words = quote_lower.split()
    negations = {"not", "never", "didn't", "didnt", "doesn't", "doesnt", "hasn't", "hasnt", "no"}
    negated_keywords = 0
    
    # Check if a negation word appears just before a claim keyword
    for i, w in enumerate(words):
        if w in negations:
            window = " ".join(words[i+1:i+4])
            if any(kw.lower() in window for kw in claim_keywords):
                negated_keywords += 1
                
    if negated_keywords > 0:
        return False, True, float(sentiment)
        
    # Since the quote was already extracted via BM25/TF-IDF relevance,
    # if it lacks explicit contradiction, it supports the premise.
    return True, False, float(sentiment)
