"""
BM25 Ranker — Layer 5A & 5B of Deep Research Agent
====================================================
Uses BM25 for fast document retrieval and TF-IDF Cosine Similarity
to find the most relevant paragraphs inside documents.
Pure algorithmic NLP. No LLMs.
"""

import logging
import re
from typing import List, Dict, Tuple
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import nltk
from nltk.tokenize import sent_tokenize

try:
    nltk.data.find('tokenizers/punkt')
except LookupError:
    nltk.download('punkt', quiet=True)
try:
    nltk.data.find('tokenizers/punkt_tab')
except LookupError:
    nltk.download('punkt_tab', quiet=True)


logger = logging.getLogger("TruthLensAI.BM25Ranker")

def _tokenize(text: str) -> List[str]:
    """Simple lowercasing and non-alphanumeric tokenization."""
    return re.findall(r'\w+', text.lower())

def filter_relevant_documents(claim_words: List[str], documents: List[Dict], top_n: int = 15) -> List[Dict]:
    """
    Uses BM25 to score full documents against the claim.
    Returns the top N most relevant documents.
    """
    if not documents or not claim_words:
        return documents

    tokenized_corpus = [_tokenize(doc.get("content", "")) for doc in documents]
    bm25 = BM25Okapi(tokenized_corpus)
    
    # claim_words might contain phrases or uppercase. We must tokenize it exactly like the corpus.
    query_text = " ".join(claim_words)
    tokenized_query = _tokenize(query_text)
    
    doc_scores = bm25.get_scores(tokenized_query)
    
    for i, doc in enumerate(documents):
        doc["_bm25_score"] = float(doc_scores[i])
        
    documents.sort(key=lambda x: x.get("_bm25_score", 0), reverse=True)
    
    # Filter out absolute zero scores
    relevant = [doc for doc in documents if doc["_bm25_score"] > 0][:top_n]
    logger.info("  🎯 BM25 selected top %d relevant documents", len(relevant))
    return relevant

def extract_relevant_quotes(claim: str, document_content: str, max_quotes: int = 3) -> List[Tuple[str, float]]:
    """
    Uses TF-IDF and Cosine Similarity to find the most relevant sentences/paragraphs
    to the claim within a single document.
    Returns list of tuples (quote_text, similarity_score).
    """
    if not document_content.strip() or not claim.strip():
        return []

    # Tokenize into sentences
    sentences = sent_tokenize(document_content)
    # Filter short or garbage sentences
    valid_sentences = [s for s in sentences if len(s.split()) >= 5]
    
    if not valid_sentences:
        return []

    # Vectorize claim + sentences
    corpus = [claim] + valid_sentences
    
    try:
        vectorizer = TfidfVectorizer(stop_words='english')
        tfidf_matrix = vectorizer.fit_transform(corpus)
        
        # Calculate cosine similarity of claim (index 0) against all sentences (index 1 to N)
        cosine_similarities = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:]).flatten()
        
        # Pair sentences with their scores
        scored_sentences = [(valid_sentences[i], float(cosine_similarities[i])) for i in range(len(valid_sentences))]
        
        # Sort by similarity descending
        scored_sentences.sort(key=lambda x: x[1], reverse=True)
        
        # Filter zero similarity and take top N
        return [s for s in scored_sentences if s[1] > 0.1][:max_quotes]
    except Exception as e:
        logger.debug("TF-IDF error: %s", e)
        return []
