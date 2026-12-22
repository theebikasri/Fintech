"""
FinGuard AI RAG Engine (Retrieval-Augmented Generation)
Uses Google's gemini-embedding-001 model & FAISS Vector Database to store and retrieve historical bill records.
"""

import os
import json
import logging
import hashlib
import re
from typing import Any, Optional
import requests
import numpy as np
import faiss

logger = logging.getLogger(__name__)

FAISS_DIR = os.path.join(os.path.dirname(__file__), "data", "faiss_index")
INDEX_PATH = os.path.join(FAISS_DIR, "index.faiss")
DOCS_PATH = os.path.join(FAISS_DIR, "documents.json")

# Dimension size for Gemini embedding model (768 dimensions)
EMBEDDING_DIM = 768

class FinGuardRAG:
    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.embedding_model = "gemini-embedding-001"
        self.documents = []  # Metadata list storing string records
        self.index = None
        
        # Initialize FAISS vector storage
        self._init_faiss_storage()

    def _init_faiss_storage(self):
        """
        Creates or loads FAISS index and documents metadata.
        """
        os.makedirs(FAISS_DIR, exist_ok=True)

        if os.path.exists(INDEX_PATH) and os.path.exists(DOCS_PATH):
            try:
                self.index = faiss.read_index(INDEX_PATH)
                with open(DOCS_PATH, "r", encoding="utf-8") as f:
                    self.documents = json.load(f)
                needs_rebuild = self.index.ntotal != len(self.documents) or any(
                    document.get("metadata", {}).get("embedding_model") != self.embedding_model
                    for document in self.documents
                )
                if needs_rebuild:
                    self._reconcile_index()
                logger.info(f"Loaded existing FAISS index with {len(self.documents)} records.")
            except Exception as e:
                logger.warning(f"Error loading FAISS index: {e}. Creating new index.")
                self._create_empty_index()
        else:
            self._create_empty_index()
            # Seed initial sample historical data for demo
            self.seed_initial_records()

    def _create_empty_index(self):
        """Creates a fresh L2 distance FAISS index."""
        self.index = faiss.IndexFlatL2(EMBEDDING_DIM)
        self.documents = []
        self._save_faiss_index()

    def _save_faiss_index(self):
        """Saves current FAISS index and documents metadata to disk."""
        try:
            os.makedirs(FAISS_DIR, exist_ok=True)
            faiss.write_index(self.index, INDEX_PATH)
            with open(DOCS_PATH, "w", encoding="utf-8") as f:
                json.dump(self.documents, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save FAISS index: {e}")

    def _reconcile_index(self):
        """Rebuild vector rows from the surviving source documents and current model."""
        self.index = faiss.IndexFlatL2(EMBEDDING_DIM)
        for position, document in enumerate(self.documents):
            document["id"] = position
            document.setdefault("metadata", {})["category"] = self._record_category(document.get("text", ""))
            document["metadata"]["embedding_model"] = self.embedding_model
            vector = self.get_embedding(document.get("text", ""))
            self.index.add(np.asarray([vector], dtype=np.float32))
        self._save_faiss_index()

    @staticmethod
    def _record_category(text: str) -> str:
        normalized = str(text or "").lower()
        if "broadband" in normalized or "internet" in normalized or "fiber" in normalized or "wifi" in normalized:
            return "broadband"
        if any(term in normalized for term in ("electricity", "electric", "power")):
            return "electricity"
        if "water" in normalized:
            return "water"
        if "gas" in normalized or "lpg" in normalized or "png" in normalized:
            return "gas"
        if any(term in normalized for term in ("mobile", "postpaid", "prepaid", "recharge", "telecom")):
            return "mobile"
        if "dth" in normalized or "cable" in normalized:
            return "dth"
        return "subscription"

    # ======================================================
    # RAG CORE 1: Generating Embeddings (gemini-embedding-001)
    # ======================================================
    def get_embedding(self, text: str) -> np.ndarray:
        """
        Generates vector embedding for text using Google Gemini gemini-embedding-001 model.
        Falls back to normalized hash projection if API key is not configured.
        """
        if self.api_key and self.api_key != "your_api_key_here" and not self.api_key.startswith("your_"):
            try:
                # Call Gemini Embedding REST endpoint
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.embedding_model}:embedContent?key={self.api_key}"
                headers = {"Content-Type": "application/json"}
                payload: dict[str, Any] = {
                    "model": f"models/{self.embedding_model}",
                    "content": {"parts": [{"text": text}]},
                    "output_dimensionality": EMBEDDING_DIM,
                }
                resp = requests.post(url, headers=headers, json=payload, timeout=8)
                if resp.status_code == 200:
                    val = resp.json().get("embedding", {}).get("values", [])
                    if val and len(val) == EMBEDDING_DIM:
                        vec = np.array(val, dtype=np.float32)
                        return vec / (np.linalg.norm(vec) + 1e-10)
            except Exception as e:
                logger.warning(f"Gemini embedding API call failed: {e}. Using fallback embedding vector.")

        # Fallback Deterministic Vector Generator for offline testing
        return self._deterministic_fallback_embedding(text)

    def _deterministic_fallback_embedding(self, text: str) -> np.ndarray:
        """
        Generates deterministic 768-dim float32 vector embedding for fallback/offline use.
        """
        vec = np.zeros(EMBEDDING_DIM, dtype=np.float32)
        words = text.lower().split()
        for idx, word in enumerate(words):
            hash_val = int.from_bytes(hashlib.sha256(word.encode("utf-8")).digest()[:4], "little") % EMBEDDING_DIM
            vec[hash_val] += 1.0 / (idx + 1)
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm
        return vec

    # ======================================================
    # RAG CORE 2: Storing Information in FAISS
    # ======================================================
    def add_record(self, record_text: str, metadata: Optional[dict] = None, user_id: Optional[str] = None) -> bool:
        """
        Converts a document record into an embedding and stores it in FAISS.
        Scoped by user_id when provided so users never share FAISS records.
        """
        if not record_text or not record_text.strip():
            return False

        clean_text = record_text.strip()
        effective_user_id = user_id or (metadata or {}).get("user_id")

        # Prevent exact duplicates within the same user scope
        for existing in self.documents:
            existing_uid = existing.get("metadata", {}).get("user_id")
            if existing.get("text", "").lower() == clean_text.lower() and existing_uid == effective_user_id:
                return False

        print(f"[RAG] Creating record embedding using {self.embedding_model}")
        vec = self.get_embedding(clean_text)
        
        # Add to FAISS index
        print(f"[RAG] Storing new record in FAISS knowledge base: '{clean_text}'")
        vec_batch = np.array([vec], dtype=np.float32)
        self.index.add(vec_batch)

        # Store metadata
        merged_meta = {
            "category": self._record_category(clean_text),
            "embedding_model": self.embedding_model,
            **(metadata or {}),
        }
        if effective_user_id is not None:
            merged_meta["user_id"] = effective_user_id

        doc_item = {
            "id": len(self.documents),
            "text": clean_text,
            "metadata": merged_meta,
        }
        self.documents.append(doc_item)
        self._save_faiss_index()
        return True

    # ======================================================
    # RAG CORE 3: Searching FAISS for Relevant Context
    # ======================================================
    def search_relevant_records(
        self,
        query: str,
        top_k: int = 3,
        category: Optional[str] = None,
        exclude_amount: Optional[float] = None,
        user_id: Optional[str] = None,
    ) -> list:
        """
        Embeds the user's query and performs semantic vector search in FAISS.
        Returns the top_k most relevant past records scoped strictly to user_id when provided.
        """
        if self.index.ntotal == 0 or not self.documents:
            return []

        print(f"[RAG] Creating query embedding using {self.embedding_model}")
        query_vec = self.get_embedding(query)
        query_batch = np.array([query_vec], dtype=np.float32)

        print(f"[RAG] Searching FAISS index for relevant historical records...")
        k = self.index.ntotal
        distances, indices = self.index.search(query_batch, k)

        results = []
        for idx in indices[0]:
            if idx >= 0 and idx < len(self.documents):
                doc = self.documents[idx]
                doc_meta = doc.get("metadata", {})
                if user_id is not None and doc_meta.get("user_id") != user_id:
                    continue
                record_category = doc_meta.get("category") or self._record_category(doc.get("text", ""))
                requested_category = category or self._record_category(query)
                if requested_category != "subscription" and record_category != requested_category:
                    continue
                if exclude_amount is not None:
                    amount_match = re.search(r"₹\s*([\d,]+(?:\.\d+)?)", doc.get("text", ""))
                    if amount_match and float(amount_match.group(1).replace(",", "")) == float(exclude_amount):
                        continue
                results.append(doc)
                print(f"[RAG] Retrieved: {doc['text']}")
                if len(results) >= top_k:
                    break

        return results

    def seed_initial_records(self):
        """Seeds initial historical Indian bill & subscription records."""
        initial_records = [
            "Electricity bill for September 2026 was ₹1850.",
            "Electricity bill for August 2026 was ₹1780.",
            "Water bill for September 2026 was ₹450.",
            "Broadband bill for September 2026 was ₹999 per month.",
            "Netflix subscription in September 2026 was ₹649 per month.",
            "Spotify subscription in September 2026 was ₹119 per month.",
            "Amazon Prime subscription in September 2026 was ₹299 per month."
        ]
        for rec in initial_records:
            self.add_record(rec)
