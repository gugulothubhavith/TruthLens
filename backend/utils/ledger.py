"""
Immutable Ledger - Phase 4
Uses SQLite and cryptographic hashing to simulate a local, tamper-proof blockchain.
Logs the XAI decision tree and final verdict for every verified claim.
"""
import os
import sqlite3
import hashlib
import json
import logging
from typing import Dict, Any

logger = logging.getLogger("TruthLensAI.Ledger")

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "truthlens_ledger.db")

def _get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Initialize the database and create the ledger table if it doesn't exist."""
    conn = _get_connection()
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS decision_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            claim TEXT NOT NULL,
            verdict TEXT NOT NULL,
            confidence INTEGER NOT NULL,
            patient_zero_platform TEXT,
            patient_zero_url TEXT,
            decision_tree TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            previous_hash TEXT NOT NULL,
            hash TEXT NOT NULL
        )
    ''')
    conn.commit()
    conn.close()

def _get_last_hash() -> str:
    """Retrieve the hash of the most recent block."""
    conn = _get_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT hash FROM decision_logs ORDER BY id DESC LIMIT 1')
    row = cursor.fetchone()
    conn.close()
    return row['hash'] if row else "0000000000000000000000000000000000000000000000000000000000000000"

def append_to_ledger(report: Dict[str, Any], patient_zero_data: Dict[str, Any] = None):
    """
    Append a new decision log to the ledger, calculating a hash-chain.
    """
    init_db()
    
    claim = str(report.get("claim", ""))
    verdict = str(report.get("verdict", "UNKNOWN"))
    confidence = int(report.get("confidence", 0))
    
    pz = patient_zero_data or {}
    pz_platform = str(pz.get("patient_zero", {}).get("platform", "Unknown"))
    pz_url = str(pz.get("patient_zero", {}).get("url", "N/A"))
    
    # Store the core logic as JSON
    decision_tree = json.dumps({
        "citations": report.get("citations", []),
        "rag_used": report.get("rag_used", False),
        "iterations": report.get("iterations", 1),
        "spread_velocity": pz.get("spread_velocity", 0)
    })
    
    previous_hash = _get_last_hash()
    
    # Calculate new hash based on previous hash + current block data
    block_data = f"{previous_hash}{claim}{verdict}{confidence}{pz_platform}{pz_url}{decision_tree}".encode('utf-8')
    block_hash = hashlib.sha256(block_data).hexdigest()
    
    conn = _get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO decision_logs 
            (claim, verdict, confidence, patient_zero_platform, patient_zero_url, decision_tree, previous_hash, hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (claim, verdict, confidence, pz_platform, pz_url, decision_tree, previous_hash, block_hash))
        conn.commit()
        logger.info(f"Ledger: Saved block for '{claim[:30]}...' with Hash: {block_hash[:8]}...")
    except Exception as e:
        logger.error(f"Ledger: Failed to append block: {e}")
    finally:
        conn.close()
