"""
RAGAgent — Vector Retrieval-Augmented Generation (NEW)
========================================================
When 5+ documents are scraped, this agent:
  1. Chunks all documents into ~300-word paragraphs
  2. Embeds them using sentence-transformers (local, free)
  3. Stores in an in-memory ChromaDB collection
  4. Retrieves only the top-K most relevant chunks per claim

This dramatically reduces noise and improves CrossRefAgent accuracy
by feeding it only the most semantically relevant paragraphs.

Zero API keys. Runs entirely on-device.
"""

import re
import logging
import hashlib
from typing import List, Dict, AsyncGenerator

logger = logging.getLogger("TruthLensAI.RAGAgent")

# Chunking config
CHUNK_SIZE = 300   # words per chunk
CHUNK_OVERLAP = 50  # words of overlap between chunks
TOP_K = 15          # max chunks to retrieve per claim


def _chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> List[str]:
    """Split text into overlapping word chunks."""
    if not text:
        return []
    
    words = text.split()
    chunks = []
    start = 0
    
    while start < len(words):
        end = start + chunk_size
        chunk = " ".join(words[start:end])
        if len(chunk.strip()) > 50:  # Only keep meaningful chunks
            chunks.append(chunk)
        start += chunk_size - overlap
    
    return chunks


def _generate_chunk_id(text: str, doc_idx: int, chunk_idx: int) -> str:
    """Generate a unique ID for each chunk."""
    hash_input = f"{doc_idx}_{chunk_idx}_{text[:50]}"
    return hashlib.md5(hash_input.encode()).hexdigest()


async def run_rag_agent(
    claim: str,
    documents: List[Dict],
    keywords: List[str],
) -> AsyncGenerator[Dict, None]:
    """
    Chunk, embed, and retrieve the most relevant passages.
    Yields SSE events and returns enriched documents with only relevant chunks.
    """
    logger.info("📚 RAGAgent: Processing %d documents through vector RAG pipeline", len(documents))
    
    yield {
        "type": "agent_status",
        "agent": "RAGAgent",
        "status": "running",
        "message": f"Chunking {len(documents)} documents into semantic paragraphs..."
    }
    
    # Check if chromadb and sentence-transformers are available
    try:
        import chromadb
        from chromadb.utils import embedding_functions
    except ImportError:
        logger.warning("📚 RAGAgent: chromadb not installed. Skipping RAG, passing documents through.")
        yield {
            "type": "agent_status",
            "agent": "RAGAgent",
            "status": "complete",
            "message": "RAG skipped (chromadb not installed). Using raw documents.",
            "result": {"documents": documents, "rag_used": False}
        }
        return
    
    # Step 1: Chunk all documents
    all_chunks = []
    chunk_metadata = []
    chunk_ids = []
    
    for doc_idx, doc in enumerate(documents):
        content = doc.get("content", "")
        if not content or len(content) < 100:
            continue
        
        chunks = _chunk_text(content)
        for chunk_idx, chunk in enumerate(chunks):
            chunk_id = _generate_chunk_id(chunk, doc_idx, chunk_idx)
            all_chunks.append(chunk)
            chunk_ids.append(chunk_id)
            chunk_metadata.append({
                "doc_idx": doc_idx,
                "chunk_idx": chunk_idx,
                "domain": doc.get("domain", ""),
                "url": doc.get("url", ""),
                "title": doc.get("title", ""),
                "authority": doc.get("authority", 0.4),
                "quality_score": doc.get("quality_score", 0.5),
            })
    
    if not all_chunks:
        logger.warning("📚 RAGAgent: No chunks generated. Passing documents through.")
        yield {
            "type": "agent_status",
            "agent": "RAGAgent",
            "status": "complete",
            "message": "No chunks generated. Using raw documents.",
            "result": {"documents": documents, "rag_used": False}
        }
        return
    
    yield {
        "type": "agent_status",
        "agent": "RAGAgent",
        "status": "running",
        "message": f"Created {len(all_chunks)} chunks. Embedding with sentence-transformers..."
    }
    
    # Step 2: Create ChromaDB collection and embed
    try:
        # Use the default embedding function (all-MiniLM-L6-v2, runs locally)
        try:
            ef = embedding_functions.SentenceTransformerEmbeddingFunction(
                model_name="all-MiniLM-L6-v2"
            )
        except Exception:
            # Fallback to default
            ef = embedding_functions.DefaultEmbeddingFunction()
        
        client = chromadb.Client()  # In-memory, ephemeral
        
        # Create a unique collection name for this research session
        collection_name = "truthlens_research"
        
        # Delete existing collection if it exists
        try:
            client.delete_collection(collection_name)
        except Exception:
            pass
        
        collection = client.create_collection(
            name=collection_name,
            embedding_function=ef,
        )
        
        # Add chunks in batches to avoid memory issues
        batch_size = 100
        for i in range(0, len(all_chunks), batch_size):
            batch_end = min(i + batch_size, len(all_chunks))
            collection.add(
                documents=all_chunks[i:batch_end],
                ids=chunk_ids[i:batch_end],
                metadatas=chunk_metadata[i:batch_end],
            )
        
        yield {
            "type": "agent_status",
            "agent": "RAGAgent",
            "status": "running",
            "message": f"Embedded {len(all_chunks)} chunks. Querying for relevant passages..."
        }
        
        # Step 3: Query the collection with the claim + keywords
        query_texts = [claim]
        if keywords:
            query_texts.append(" ".join(keywords[:5]))
        
        # Retrieve top-K results
        results = collection.query(
            query_texts=query_texts,
            n_results=min(TOP_K, len(all_chunks)),
        )
        
        # Step 4: Build enriched documents from retrieved chunks
        retrieved_doc_indices = set()
        enriched_documents = []
        
        if results and results.get("metadatas"):
            for query_metas in results["metadatas"]:
                for meta in query_metas:
                    doc_idx = meta.get("doc_idx", -1)
                    if doc_idx >= 0 and doc_idx < len(documents):
                        retrieved_doc_indices.add(doc_idx)
        
        # Rebuild documents with only the relevant chunks as content
        for doc_idx in retrieved_doc_indices:
            doc = documents[doc_idx].copy()
            
            # Get all retrieved chunks for this document
            doc_chunks = []
            if results and results.get("documents"):
                for query_docs, query_metas in zip(results["documents"], results["metadatas"]):
                    for chunk_text, meta in zip(query_docs, query_metas):
                        if meta.get("doc_idx") == doc_idx:
                            doc_chunks.append(chunk_text)
            
            if doc_chunks:
                # Replace content with only the relevant chunks
                doc["content"] = "\n\n".join(doc_chunks)
                doc["rag_filtered"] = True
                doc["original_chunks"] = len(_chunk_text(documents[doc_idx].get("content", "")))
                doc["relevant_chunks"] = len(doc_chunks)
                enriched_documents.append(doc)
        
        # Clean up
        try:
            client.delete_collection(collection_name)
        except Exception:
            pass
        
        logger.info(
            "📚 RAGAgent: Retrieved %d relevant documents from %d total (%d chunks → %d relevant)",
            len(enriched_documents), len(documents), len(all_chunks),
            sum(d.get("relevant_chunks", 0) for d in enriched_documents)
        )
        
        yield {
            "type": "agent_status",
            "agent": "RAGAgent",
            "status": "complete",
            "message": f"RAG complete: {len(enriched_documents)} relevant documents, {len(all_chunks)} chunks processed",
            "result": {
                "documents": enriched_documents if enriched_documents else documents,
                "rag_used": True,
                "total_chunks": len(all_chunks),
                "retrieved_chunks": sum(d.get("relevant_chunks", 0) for d in enriched_documents),
            }
        }
        
    except Exception as e:
        logger.warning("📚 RAGAgent: ChromaDB error: %s. Falling back to raw documents.", e)
        yield {
            "type": "agent_status",
            "agent": "RAGAgent",
            "status": "complete",
            "message": f"RAG failed ({e}). Using raw documents.",
            "result": {"documents": documents, "rag_used": False}
        }
