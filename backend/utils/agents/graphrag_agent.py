"""
GraphRAG Agent - Phase 2
Uses Neo4j and spaCy (Local NER) to build a Knowledge Graph of entities across scraped documents,
and retrieves the most highly connected documents.
If Neo4j is not running, falls back automatically to an Embedded in-memory Graph Store.
"""
import os
import json
import time
import logging
import re
from pathlib import Path
from typing import List, Dict, AsyncGenerator

logger = logging.getLogger("TruthLensAI.GraphRAGAgent")

GRAPH_FILE = Path(__file__).resolve().parents[2] / "knowledge_graph.json"

def extract_entities_regex(text: str) -> set:
    """Fallback entity extractor using regex when spaCy fails or is not present."""
    # Matches capitalized sequences of words (proper nouns)
    words = re.findall(r'\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\b', text)
    entities = set()
    ignored = {"THIS", "THAT", "THEY", "WITH", "FROM", "THEIR", "ABOUT", "THERE", "WOULD", "COULD"}
    for w in words:
        w_clean = w.strip().upper()
        if len(w_clean) > 3 and w_clean not in ignored:
            entities.add((w_clean, "ORG"))  # Default classification to ORG
    return entities

async def run_graphrag_agent(claim: str, documents: List[Dict], keywords: List[str]) -> AsyncGenerator[Dict, None]:
    yield {
        "type": "agent_status",
        "agent": "GraphRAGAgent",
        "status": "running",
        "message": "Initializing Local NER (spaCy) and Neo4j Knowledge Graph..."
    }

    # 1. Load spaCy or fallback to regex
    nlp = None
    try:
        import spacy
        nlp = spacy.load("en_core_web_sm")
    except Exception as e:
        logger.warning(f"GraphRAGAgent: spaCy loading failed: {e}. Using regex entity extractor.")

    # 2. Check Neo4j availability (use cached result to avoid repeated failures)
    global _neo4j_available
    uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD", "password")

    driver = None
    neo4j_available = False
    
    if _neo4j_available is False:
        # Already tested and failed — skip straight to embedded mode
        pass
    else:
        try:
            from neo4j import AsyncGraphDatabase
            driver = AsyncGraphDatabase.driver(uri, auth=(user, password))
            # Test connection
            async with driver.session() as session:
                await session.run("RETURN 1")
            neo4j_available = True
            _neo4j_available = True
        except Exception as e:
            if _neo4j_available is None:
                logger.info("Neo4j connection failed. Falling back to embedded GraphRAG engine for all future requests.")
            _neo4j_available = False

    # If Neo4j is available, run standard Neo4j-based pipeline
    if neo4j_available:
        yield {
            "type": "agent_status",
            "agent": "GraphRAGAgent",
            "status": "running",
            "message": "Neo4j active. Extracting entities and populating database..."
        }
        try:
            async with driver.session() as session:
                # Clear previous graph state
                await session.run("MATCH (n) DETACH DELETE n")

                for i, doc in enumerate(documents):
                    text = doc.get("content", "")[:5000]  # Limit length for speed
                    url = doc.get("url", f"doc_{i}")
                    doc_node_query = """
                    MERGE (d:Document {url: $url})
                    SET d.title = $title, d.authority = $auth
                    """
                    await session.run(doc_node_query, url=url, title=doc.get("title", ""), auth=doc.get("domain_authority", 0.5))

                    # NER
                    doc_nlp = nlp(text) if nlp else None
                    entities = set()
                    if doc_nlp:
                        for ent in doc_nlp.ents:
                            if ent.label_ in ["PERSON", "ORG", "GPE"]:
                                entities.add((ent.text.strip().upper(), ent.label_))
                    else:
                        entities = extract_entities_regex(text)
                    
                    # Create relationships
                    for ent_text, ent_label in entities:
                        if len(ent_text) < 3: continue
                        rel_query = f"""
                        MATCH (d:Document {{url: $url}})
                        MERGE (e:Entity {{name: $name, type: $type}})
                        MERGE (d)-[:MENTIONS]->(e)
                        """
                        await session.run(rel_query, url=url, name=ent_text, type=ent_label)

            # Query Neo4j for highly connected documents
            query = """
            MATCH (d1:Document)-[:MENTIONS]->(e:Entity)<-[:MENTIONS]-(d2:Document)
            WHERE d1.url <> d2.url
            RETURN d1.url AS url, count(DISTINCT e) AS shared_entities, sum(d2.authority) AS corroboration_score
            ORDER BY corroboration_score DESC
            LIMIT 20
            """
            
            scored_urls = {}
            async with driver.session() as session:
                result = await session.run(query)
                async for record in result:
                    scored_urls[record["url"]] = record["corroboration_score"]

            # Write to backup local JSON file for frontend display (reusing the active driver)
            nodes_map = {}
            edges = []
            for idx, doc in enumerate(documents):
                d_id = f"doc_{idx}"
                nodes_map[d_id] = {
                    "id": d_id,
                    "label": doc.get("title", f"Document {idx}")[:25] + "...",
                    "group": "Document"
                }

            async with driver.session() as session:
                q = "MATCH (d:Document)-[:MENTIONS]->(e:Entity) RETURN d.url AS doc_url, e.name AS ent_name, e.type AS ent_type LIMIT 200"
                res = await session.run(q)
                records = await res.data()
                
                for row in records:
                    d_url = row["doc_url"]
                    e_name = row["ent_name"]
                    e_type = row["ent_type"]
                    
                    # Find doc index
                    d_idx = -1
                    for idx, d in enumerate(documents):
                        if d.get("url") == d_url:
                            d_idx = idx
                            break
                    if d_idx == -1: continue
                    d_id = f"doc_{d_idx}"
                    
                    e_id = f"ent_{hash(e_name) & 0xffffffff}"
                    if e_id not in nodes_map:
                        nodes_map[e_id] = {"id": e_id, "label": e_name, "group": e_type}
                    edges.append({"from": d_id, "to": e_id})
            
            with open(GRAPH_FILE, "w", encoding="utf-8") as f:
                json.dump({"nodes": list(nodes_map.values())[:200], "edges": edges[:300]}, f, indent=2)

            await driver.close()
            
            # Sort original documents based on graph score
            ranked_docs = sorted(documents, key=lambda d: scored_urls.get(d.get("url", ""), 0), reverse=True)

            yield {
                "type": "agent_status",
                "agent": "GraphRAGAgent",
                "status": "complete",
                "message": f"GraphRAG (Neo4j) complete: found {len(scored_urls)} connected documents.",
                "result": {"documents": ranked_docs[:10], "rag_used": True}
            }
            return
        except Exception as err:
            logger.error(f"Neo4j execution failed: {err}. Falling back to embedded GraphRAG engine.")
            if driver:
                try:
                    await driver.close()
                except Exception:
                    pass

    # 3. Embedded GraphRAG Engine (Fallback & Default when Neo4j is not running)
    yield {
        "type": "agent_status",
        "agent": "GraphRAGAgent",
        "status": "running",
        "message": "Neo4j connection failed. Initializing Embedded GraphRAG Engine (in-memory)..."
    }

    nodes_map = {}
    edges = []
    entity_to_docs = {}
    doc_to_entities = {}

    # Pre-populate document nodes
    for idx, doc in enumerate(documents):
        d_id = f"doc_{idx}"
        nodes_map[d_id] = {
            "id": d_id,
            "label": doc.get("title", f"Document {idx}")[:25] + "...",
            "group": "Document"
        }

    # Extract entities across all documents
    for idx, doc in enumerate(documents):
        text = doc.get("content", "")[:5000]
        url = doc.get("url", f"doc_{idx}")

        doc_entities = set()
        if nlp:
            try:
                doc_nlp = nlp(text)
                for ent in doc_nlp.ents:
                    if ent.label_ in ["PERSON", "ORG", "GPE"]:
                        doc_entities.add((ent.text.strip().upper(), ent.label_))
            except Exception as e:
                logger.error(f"Embedded spaCy extraction error: {e}")
                doc_entities = extract_entities_regex(text)
        else:
            doc_entities = extract_entities_regex(text)

        doc_to_entities[url] = doc_entities

        # Build edges and map relationships
        for ent_name, ent_type in doc_entities:
            if len(ent_name) < 3: continue
            e_id = f"ent_{hash(ent_name) & 0xffffffff}"
            if e_id not in nodes_map:
                nodes_map[e_id] = {
                    "id": e_id,
                    "label": ent_name,
                    "group": ent_type
                }
            edges.append({
                "from": f"doc_{idx}",
                "to": e_id
            })

            key = (ent_name, ent_type)
            if key not in entity_to_docs:
                entity_to_docs[key] = []
            entity_to_docs[key].append(doc)

    # Calculate corroboration scores in-memory
    scored_urls = {}
    for d1 in documents:
        d1_url = d1.get("url", "")
        d1_entities = doc_to_entities.get(d1_url, set())
        corroboration_score = 0.0
        d2_seen = set()

        for ent in d1_entities:
            for d2 in entity_to_docs.get(ent, []):
                d2_url = d2.get("url", "")
                if d2_url != d1_url:
                    if d2_url not in d2_seen:
                        d2_seen.add(d2_url)
                        corroboration_score += d2.get("domain_authority", 0.5)

        if corroboration_score > 0:
            scored_urls[d1_url] = corroboration_score

    # Sort documents based on corroborated in-memory scores
    ranked_docs = sorted(documents, key=lambda d: scored_urls.get(d.get("url", ""), 0), reverse=True)

    # Save graph data to local JSON file for UI consumption
    try:
        graph_data = {
            "nodes": list(nodes_map.values())[:200],
            "edges": edges[:300]
        }
        with open(GRAPH_FILE, "w", encoding="utf-8") as f:
            json.dump(graph_data, f, indent=2)
    except Exception as e:
        logger.error(f"Failed to write knowledge_graph.json: {e}")

    yield {
        "type": "agent_status",
        "agent": "GraphRAGAgent",
        "status": "complete",
        "message": f"Embedded GraphRAG complete: found {len(scored_urls)} connected documents.",
        "result": {"documents": ranked_docs[:40], "rag_used": True}
    }

_neo4j_available = None  # None = untested, True/False = cached result

async def get_neo4j_graph_data():
    """Fetches nodes and edges for frontend Vis.js rendering."""
    global _neo4j_available
    
    # If we already know Neo4j is down, skip straight to embedded fallback
    if _neo4j_available is False:
        try:
            if GRAPH_FILE.exists():
                with open(GRAPH_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as ex:
            logger.error(f"Failed to read embedded graph file: {ex}")
        return {"nodes": [], "edges": []}
    
    try:
        from neo4j import AsyncGraphDatabase
        uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        user = os.environ.get("NEO4J_USER", "neo4j")
        password = os.environ.get("NEO4J_PASSWORD", "password")
        
        # Use one driver for everything and close it properly
        async with AsyncGraphDatabase.driver(uri, auth=(user, password)) as driver:
            # Test connection
            async with driver.session() as session:
                result = await session.run("RETURN 1")
                await result.single()

            _neo4j_available = True

            async with driver.session() as session:
                query = """
                MATCH (d:Document)-[r:MENTIONS]->(e:Entity)
                RETURN elementId(d) AS source, elementId(e) AS target, d.title AS doc_title, e.name AS entity_name, e.type AS entity_type
                LIMIT 300
                """
                result = await session.run(query)
                records = await result.data()
                
                nodes_map = {}
                edges = []
                
                for row in records:
                    doc_id = f"doc_{row['source']}"
                    ent_id = f"ent_{row['target']}"
                    
                    if doc_id not in nodes_map:
                        nodes_map[doc_id] = {"id": doc_id, "label": str(row['doc_title'])[:25] + "...", "group": "Document"}
                    if ent_id not in nodes_map:
                        nodes_map[ent_id] = {"id": ent_id, "label": row['entity_name'], "group": row['entity_type']}
                        
                    edges.append({"from": doc_id, "to": ent_id})
                    
                return {
                    "nodes": list(nodes_map.values()),
                    "edges": edges
                }
    except Exception as e:
        if _neo4j_available is None:
            logger.info("Neo4j is not available. Using embedded graph fallback for all future /api/graph requests.")
        _neo4j_available = False
        # Fall back to local json file
        try:
            if GRAPH_FILE.exists():
                with open(GRAPH_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as ex:
            logger.error(f"Failed to read embedded graph file: {ex}")
        return {"nodes": [], "edges": []}

