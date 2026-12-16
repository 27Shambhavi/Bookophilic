import os
import json
from typing import Any, Dict, List, Optional, Union


class SimpleVectorStore:
    def __init__(self, filepath: str = None):
        if filepath is None:
            # Default to the dataset/embeddings folder
            base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            self.filepath = os.path.join(base_dir, "dataset", "embeddings", "vectors.json")
        else:
            self.filepath = filepath

        os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
        self.store: Dict[str, Union[List[float], Dict[str, Any]]] = {}
        self.load()

    def load(self):
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, 'r', encoding='utf-8') as f:
                    self.store = json.load(f)
            except Exception as e:
                print(f"Error loading vector store: {e}")
                self.store = {}

    def save(self):
        try:
            with open(self.filepath, 'w', encoding='utf-8') as f:
                json.dump(self.store, f)
        except Exception as e:
            print(f"Error saving vector store: {e}")

    @staticmethod
    def _extract_vector(entry: Any) -> Optional[List[float]]:
        if isinstance(entry, list):
            return entry
        if isinstance(entry, dict) and isinstance(entry.get("vector"), list):
            return entry["vector"]
        return None

    def add_vector(self, vector_id: str, vector: List[float]):
        self.store[vector_id] = vector
        self.save()

    def add_vectors_batch(self, vectors: Dict[str, Any]):
        self.store.update(vectors)
        self.save()

    def add_record(
        self,
        vector_id: str,
        vector: List[float],
        metadata: Optional[Dict[str, Any]] = None,
        embedding_model: Optional[str] = None,
        dimension: Optional[int] = None,
    ):
        self.store[vector_id] = {
            "vector": vector,
            "embedding_model": embedding_model or "unknown",
            "dimension": dimension if dimension is not None else len(vector),
            "metadata": metadata or {},
        }
        self.save()

    def add_records_batch(self, records: Dict[str, Dict[str, Any]]):
        self.store.update(records)
        self.save()

    def get_vector(self, vector_id: str) -> Optional[List[float]]:
        return self._extract_vector(self.store.get(vector_id))

    def get_record(self, vector_id: str) -> Optional[Dict[str, Any]]:
        entry = self.store.get(vector_id)
        if entry is None:
            return None
        if isinstance(entry, dict) and "vector" in entry:
            return entry
        if isinstance(entry, list):
            return {
                "vector": entry,
                "embedding_model": "legacy",
                "dimension": len(entry),
                "metadata": {},
            }
        return None

    def delete_vector(self, vector_id: str):
        if vector_id in self.store:
            del self.store[vector_id]
            self.save()

    def get_all(self) -> Dict[str, List[float]]:
        out: Dict[str, List[float]] = {}
        for k, entry in self.store.items():
            vec = self._extract_vector(entry)
            if vec is not None:
                out[k] = vec
        return out

    def get_all_records(self) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for k in self.store.keys():
            rec = self.get_record(k)
            if rec is not None:
                out[k] = rec
        return out
