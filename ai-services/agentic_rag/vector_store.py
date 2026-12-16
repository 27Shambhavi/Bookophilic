"""Isolated VectorStore interface and JSON backend for Bookophilic Agentic RAG."""

from __future__ import annotations

import json
import math
import os
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


def _cosine_similarity(v1: List[float], v2: List[float]) -> float:
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot = sum(a * b for a, b in zip(v1, v2))
    norm1 = math.sqrt(sum(a * a for a in v1))
    norm2 = math.sqrt(sum(b * b for b in v2))
    if norm1 == 0.0 or norm2 == 0.0:
        return 0.0
    return dot / (norm1 * norm2)


def _matches_filters(metadata: Dict[str, Any], filters: Optional[Dict[str, Any]]) -> bool:
    if not filters:
        return True
    for key, expected in filters.items():
        actual = metadata.get(key)
        if isinstance(expected, (list, tuple, set)):
            if actual not in expected:
                return False
        else:
            if actual != expected:
                return False
    return True


class VectorStore(ABC):
    """Abstract vector store interface (swappable for Chroma/FAISS/Pinecone later)."""

    @abstractmethod
    def add(
        self,
        doc_id: str,
        vector: List[float],
        metadata: Optional[Dict[str, Any]] = None,
        embedding_model: Optional[str] = None,
    ) -> None:
        ...

    @abstractmethod
    def add_batch(self, items: List[Dict[str, Any]]) -> None:
        ...

    @abstractmethod
    def search(
        self,
        query_vector: List[float],
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
        embedding_model: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        ...

    @abstractmethod
    def delete(self, doc_id: str) -> None:
        ...

    @abstractmethod
    def filter_by_metadata(self, filters: Dict[str, Any]) -> List[Dict[str, Any]]:
        ...


class AgenticJsonStore:
    """Dedicated JSON persistence for Agentic RAG (separate from classic vectors.json)."""

    def __init__(self, filepath: Optional[str] = None):
        if filepath is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            self.filepath = os.path.join(base_dir, "dataset", "embeddings", "agentic_vectors.json")
        else:
            self.filepath = filepath

        os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
        self.store: Dict[str, Dict[str, Any]] = {}
        self.load()

    def load(self) -> None:
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    if isinstance(loaded, dict):
                        self.store = loaded
            except Exception as e:
                print(f"Error loading agentic vector store: {e}")
                self.store = {}

    def save(self) -> None:
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(self.store, f)
        except Exception as e:
            print(f"Error saving agentic vector store: {e}")

    def add_record(
        self,
        vector_id: str,
        vector: List[float],
        metadata: Optional[Dict[str, Any]] = None,
        embedding_model: Optional[str] = None,
        dimension: Optional[int] = None,
    ) -> None:
        self.store[vector_id] = {
            "vector": vector,
            "embedding_model": embedding_model or "unknown",
            "dimension": dimension if dimension is not None else len(vector),
            "metadata": metadata or {},
        }
        self.save()

    def add_records_batch(self, records: Dict[str, Dict[str, Any]]) -> None:
        self.store.update(records)
        self.save()

    def get_record(self, vector_id: str) -> Optional[Dict[str, Any]]:
        entry = self.store.get(vector_id)
        if isinstance(entry, dict) and isinstance(entry.get("vector"), list):
            return entry
        if isinstance(entry, list):
            return {
                "vector": entry,
                "embedding_model": "legacy",
                "dimension": len(entry),
                "metadata": {},
            }
        return None

    def delete_vector(self, vector_id: str) -> None:
        if vector_id in self.store:
            del self.store[vector_id]
            self.save()

    def get_all_records(self) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for k in list(self.store.keys()):
            rec = self.get_record(k)
            if rec is not None:
                out[k] = rec
        return out


class SimpleVectorStoreBackend(VectorStore):
    """Default Agentic VectorStore backed by AgenticJsonStore (isolated from classic vectors.json)."""

    def __init__(self, store: Optional[Any] = None, filepath: Optional[str] = None):
        self.store = store or AgenticJsonStore(filepath=filepath)

    def add(
        self,
        doc_id: str,
        vector: List[float],
        metadata: Optional[Dict[str, Any]] = None,
        embedding_model: Optional[str] = None,
    ) -> None:
        self.store.add_record(
            vector_id=doc_id,
            vector=vector,
            metadata=metadata or {},
            embedding_model=embedding_model or "unknown",
            dimension=len(vector),
        )

    def add_batch(self, items: List[Dict[str, Any]]) -> None:
        batch: Dict[str, Dict[str, Any]] = {}
        for item in items:
            vec = item["vector"]
            batch[item["id"]] = {
                "vector": vec,
                "embedding_model": item.get("embedding_model") or "unknown",
                "dimension": len(vec),
                "metadata": item.get("metadata") or {},
            }
        if batch:
            self.store.add_records_batch(batch)

    def search(
        self,
        query_vector: List[float],
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
        embedding_model: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if not query_vector:
            return []
        q_dim = len(query_vector)
        records = self.store.get_all_records()

        scored: List[Dict[str, Any]] = []
        for doc_id, rec in records.items():
            vec = rec.get("vector") or []
            rec_dim = rec.get("dimension") or len(vec)
            rec_model = rec.get("embedding_model", "legacy")
            meta = rec.get("metadata") or {}

            # Never compare vectors of different dimensions
            if rec_dim != q_dim or len(vec) != q_dim:
                continue

            # Skip mismatched embedding models when specified
            if embedding_model and rec_model not in (embedding_model, "unknown"):
                continue

            if not _matches_filters(meta, filters):
                continue

            score = _cosine_similarity(query_vector, vec)
            scored.append(
                {
                    "id": doc_id,
                    "score": float(score),
                    "metadata": meta,
                    "embedding_model": rec_model,
                    "dimension": rec_dim,
                }
            )

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]

    def delete(self, doc_id: str) -> None:
        self.store.delete_vector(doc_id)

    def delete_by_metadata(self, filters: Dict[str, Any]) -> int:
        records = self.store.get_all_records()
        to_delete = [
            doc_id
            for doc_id, rec in records.items()
            if _matches_filters(rec.get("metadata") or {}, filters)
        ]
        if not to_delete:
            return 0
        for doc_id in to_delete:
            if doc_id in self.store.store:
                del self.store.store[doc_id]
        self.store.save()
        return len(to_delete)

    def filter_by_metadata(self, filters: Dict[str, Any]) -> List[Dict[str, Any]]:
        records = self.store.get_all_records()
        results: List[Dict[str, Any]] = []
        for doc_id, rec in records.items():
            meta = rec.get("metadata") or {}
            if _matches_filters(meta, filters):
                results.append(
                    {
                        "id": doc_id,
                        "metadata": meta,
                        "embedding_model": rec.get("embedding_model", "legacy"),
                        "dimension": rec.get("dimension", len(rec.get("vector") or [])),
                    }
                )
        return results
