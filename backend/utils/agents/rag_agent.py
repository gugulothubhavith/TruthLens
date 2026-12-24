"""
RAGAgent — Vector Retrieval-Augmented Generation
==================================================
Chunks scraped documents, retrieves only the most relevant passages for the
claim, and (when available) reranks them with a NeMo Retriever reranker.

Retrieval tiers (graceful degradation):
  1. NVIDIA NeMo Retriever  — llama-3.2-nv-embedqa-1b-v2 (multilingual) for
     embeddings + llama-3.2-nv-rerankqa-1b-v2 for reranking.
  2. ChromaDB + sentence-transformers (all-MiniLM-L6-v2) — local, on-device.
  3. Raw documents passthrough — if neither retrieval stack is available.

This feeds the CrossRefAgent only the most semantically relevant paragraphs,
cutting noise and improving stance-detection accuracy.
"""

import math
import logging
import hashlib
from typing import List, Dict, AsyncGenerator

from utils import nvidia_gateway as nv

logger = logging.getLogger("TruthLensAI.RAGAgent")

# Chunking config
CHUNK_SIZE = 300    # words per chunk
CHUNK_OVERLAP = 50  # words of overlap between chunks
MAX_CHUNKS_PER_DOC = 15    # to avoid one massive doc swamping retrieval
TOP_K = 100                # max chunks to retrieve per claim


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
        if len(chunk.strip()) > 50:
            chunks.append(chunk)
        start += chunk_size - overlap
    return chunks


def _generate_chunk_id(text: str, doc_idx: int, chunk_idx: int) -> str:
    hash_input = f"{doc_idx}_{chunk_idx}_{text[:50]}"
    return hashlib.md5(hash_input.encode()).hexdigest()


def _build_chunks(documents: List[Dict]):
    """Return (chunks, metadata) lists across all documents."""
    all_chunks: List[str] = []
    chunk_metadata: List[Dict] = []
    for doc_idx, doc in enumerate(documents):
        content = doc.get("content", "")
        if not content or len(content) < 100:
            continue
        for chunk_idx, chunk in enumerate(_chunk_text(content)):
            all_chunks.append(chunk)
            chunk_metadata.append({
                "doc_idx": doc_idx,
                "chunk_idx": chunk_idx,
                "domain": doc.get("domain", ""),
                "url": doc.get("url", ""),
                "title": doc.get("title", ""),
                "authority": doc.get("authority", 0.4),
                "quality_score": doc.get("quality_score", 0.5),
            })
    return all_chunks, chunk_metadata


def _cosine(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _assemble(documents: List[Dict], chunk_metadata: List[Dict], chosen_idx: List[int]) -> List[Dict]:
    """Rebuild documents containing only the chosen chunks as content."""
    by_doc: Dict[int, List[str]] = {}
    for ci in chosen_idx:
        meta = chunk_metadata[ci]
        by_doc.setdefault(meta["doc_idx"], []).append(meta["_chunk_text"])
    enriched = []
    for doc_idx, chunks in by_doc.items():
        if doc_idx < 0 or doc_idx >= len(documents):
            continue
        doc = documents[doc_idx].copy()
        doc["content"] = "\n\n".join(chunks)
        doc["rag_filtered"] = True
        doc["relevant_chunks"] = len(chunks)
        enriched.append(doc)
    return enriched


async def run_rag_agent(
    claim: str,
    documents: List[Dict],
    keywords: List[str],
) -> AsyncGenerator[Dict, None]:
    """Chunk, embed, retrieve (and rerank) the most relevant passages."""
    logger.info("📚 RAGAgent: Processing %d documents through vector RAG pipeline", len(documents))

    yield {
        "type": "agent_status",
        "agent": "RAGAgent",
        "status": "running",
        "message": f"Chunking {len(documents)} documents into semantic paragraphs...",
    }

    all_chunks, chunk_metadata = _build_chunks(documents)
    for meta, chunk in zip(chunk_metadata, all_chunks):
        meta["_chunk_text"] = chunk

    if not all_chunks:
        yield {
            "type": "agent_status", "agent": "RAGAgent", "status": "complete",
            "message": "No chunks generated. Using raw documents.",
            "result": {"documents": documents, "rag_used": False},
        }
        return

    query_text = claim if not keywords else f"{claim} {' '.join(keywords[:5])}"

    # ── Tier 1: NVIDIA NeMo Retriever (embeddings + rerank) ──
    if nv.available():
        yield {
            "type": "agent_status", "agent": "RAGAgent", "status": "running",
            "message": f"Embedding {len(all_chunks)} chunks with NVIDIA NeMo Retriever...",
        }
        passage_vecs = nv.embed(all_chunks, input_type="passage")
        query_vec = nv.embed([query_text], input_type="query")

        if passage_vecs and query_vec:
            qv = query_vec[0]
            scored = sorted(
                range(len(all_chunks)),
                key=lambda i: _cosine(qv, passage_vecs[i]),
                reverse=True,
            )
            # Retrieve a generous candidate set, then rerank the finalists.
            candidates = scored[: min(TOP_K * 2, len(all_chunks))]
            ranking = nv.rerank(query_text, [all_chunks[i] for i in candidates], top_n=TOP_K)
            if ranking:
                chosen = [candidates[r["index"]] for r in ranking if r["index"] is not None]
                stack = "nvidia_embed+rerank"
            else:
                chosen = candidates[:TOP_K]
                stack = "nvidia_embed"

            enriched = _assemble(documents, chunk_metadata, chosen)
            logger.info("📚 RAGAgent: NVIDIA retrieval (%s) → %d docs from %d chunks",
                        stack, len(enriched), len(all_chunks))
            yield {
                "type": "agent_status", "agent": "RAGAgent", "status": "complete",
                "message": f"RAG complete via {stack}: {len(enriched)} relevant documents",
                "result": {
                    "documents": enriched if enriched else documents,
                    "rag_used": True, "retrieval_stack": stack,
                    "total_chunks": len(all_chunks),
                },
            }
            return
        logger.info("📚 RAGAgent: NVIDIA embeddings unavailable — falling back to local ChromaDB.")

    # ── Tier 2: ChromaDB + sentence-transformers (local) ──
    try:
        import chromadb
        from chromadb.utils import embedding_functions
    except ImportError:
        yield {
            "type": "agent_status", "agent": "RAGAgent", "status": "complete",
            "message": "RAG skipped (no NVIDIA + chromadb not installed). Using raw documents.",
            "result": {"documents": documents, "rag_used": False},
        }
        return

    yield {
        "type": "agent_status", "agent": "RAGAgent", "status": "running",
        "message": f"Embedding {len(all_chunks)} chunks locally (sentence-transformers)...",
    }
    try:
        try:
            ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
        except Exception:
            ef = embedding_functions.DefaultEmbeddingFunction()

        client = chromadb.Client()
        collection_name = "truthlens_research"
        try:
            client.delete_collection(collection_name)
        except Exception:
            pass
        collection = client.create_collection(name=collection_name, embedding_function=ef)  # type: ignore[arg-type]

        chunk_ids = [_generate_chunk_id(c, m["doc_idx"], m["chunk_idx"]) for c, m in zip(all_chunks, chunk_metadata)]
        clean_meta = [{k: v for k, v in m.items() if k != "_chunk_text"} for m in chunk_metadata]
        batch = 100
        for i in range(0, len(all_chunks), batch):
            j = min(i + batch, len(all_chunks))
            collection.add(documents=all_chunks[i:j], ids=chunk_ids[i:j], metadatas=clean_meta[i:j])  # type: ignore[arg-type]

        results = collection.query(query_texts=[query_text], n_results=min(TOP_K, len(all_chunks)))

        chosen = []
        result_metas = (results or {}).get("metadatas") or []
        for metas in result_metas:
            for meta in metas:
                # find the matching global chunk index
                for gi, m in enumerate(chunk_metadata):
                    if m["doc_idx"] == meta.get("doc_idx") and m["chunk_idx"] == meta.get("chunk_idx"):
                        chosen.append(gi)
                        break

        enriched = _assemble(documents, chunk_metadata, chosen)
        try:
            client.delete_collection(collection_name)
        except Exception:
            pass

        logger.info("📚 RAGAgent: local ChromaDB → %d docs from %d chunks", len(enriched), len(all_chunks))
        yield {
            "type": "agent_status", "agent": "RAGAgent", "status": "complete",
            "message": f"RAG complete (local): {len(enriched)} relevant documents, {len(all_chunks)} chunks",
            "result": {
                "documents": enriched if enriched else documents,
                "rag_used": True, "retrieval_stack": "chromadb_minilm",
                "total_chunks": len(all_chunks),
            },
        }
    except Exception as e:
        logger.warning("📚 RAGAgent: ChromaDB error: %s. Falling back to raw documents.", e)
        yield {
            "type": "agent_status", "agent": "RAGAgent", "status": "complete",
            "message": f"RAG failed ({e}). Using raw documents.",
            "result": {"documents": documents, "rag_used": False},
        }
