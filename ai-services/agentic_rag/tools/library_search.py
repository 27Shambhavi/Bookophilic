"""Document RAG tool over a user's personal Bookophilic library."""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Sequence

from agentic_rag.embeddings import EmbeddingService, get_embedding_service
from agentic_rag.vector_store import SimpleVectorStoreBackend, VectorStore


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()[:16]


class LibrarySearchTool:
    """User-scoped retrieval over Books, PDFChunks, Notes, and Flashcards."""

    def __init__(
        self,
        vector_store: Optional[VectorStore] = None,
        embedder: Optional[EmbeddingService] = None,
    ):
        self.vector_store = vector_store or SimpleVectorStoreBackend()
        self.embedder = embedder or get_embedding_service()

    def _ensure_user_indexed(self, db: Any, user_id: int) -> None:
        from app.models.book_model import Book, PDFChunk
        from app.models.flashcard_model import Flashcard
        from app.models.note_model import Note

        books = db.query(Book).filter(Book.user_id == user_id).all()
        notes = db.query(Note).filter(Note.user_id == user_id).all()
        flashcards = db.query(Flashcard).filter(Flashcard.user_id == user_id).all()
        chunks = db.query(PDFChunk).filter(PDFChunk.user_id == user_id).all()

        book_title_map = {b.id: b.title for b in books}
        existing = {
            rec["id"]: rec.get("metadata", {})
            for rec in self.vector_store.filter_by_metadata({"user_id": user_id})
        }

        candidates: List[Dict[str, Any]] = []

        for b in books:
            doc_id = f"agent_user_{user_id}_book_{b.id}"
            text = (
                f"Book: '{b.title}' by {b.author}. "
                f"Genre: {b.genre.name if b.genre else 'General'}. "
                f"Description: {b.description or 'No synopsis'}"
            )
            candidates.append(
                {
                    "id": doc_id,
                    "text": text,
                    "metadata": {
                        "user_id": user_id,
                        "book_id": b.id,
                        "book_title": b.title,
                        "type": "book",
                        "page_number": None,
                        "chunk_index": 0,
                        "text": text,
                        "text_hash": _text_hash(text),
                    },
                }
            )

        for n in notes:
            doc_id = f"agent_user_{user_id}_book_{n.book_id}_note_{n.id}"
            title = book_title_map.get(n.book_id, "Unknown Book")
            text = f"Note on page {n.page_number or 'General'} of '{title}': {n.content}"
            candidates.append(
                {
                    "id": doc_id,
                    "text": text,
                    "metadata": {
                        "user_id": user_id,
                        "book_id": n.book_id,
                        "book_title": title,
                        "type": "note",
                        "note_id": n.id,
                        "page_number": n.page_number,
                        "chunk_index": 0,
                        "text": n.content,
                        "text_hash": _text_hash(text),
                    },
                }
            )

        for f in flashcards:
            doc_id = f"agent_user_{user_id}_book_{f.book_id}_card_{f.id}"
            title = book_title_map.get(f.book_id, "Unknown Book")
            text = f"Flashcard from '{title}': Q: {f.question} | A: {f.answer}"
            candidates.append(
                {
                    "id": doc_id,
                    "text": text,
                    "metadata": {
                        "user_id": user_id,
                        "book_id": f.book_id,
                        "book_title": title,
                        "type": "flashcard",
                        "card_id": f.id,
                        "page_number": None,
                        "chunk_index": 0,
                        "text": text,
                        "text_hash": _text_hash(text),
                    },
                }
            )

        for c in chunks:
            if not c.content or not c.content.strip():
                continue
            doc_id = f"agent_user_{user_id}_book_{c.book_id}_chunk_{c.id}"
            title = book_title_map.get(c.book_id, "Unknown Book")
            page_num = c.page_number if c.page_number is not None else (c.chunk_index + 1)
            candidates.append(
                {
                    "id": doc_id,
                    "text": c.content,
                    "metadata": {
                        "user_id": user_id,
                        "book_id": c.book_id,
                        "book_title": title,
                        "type": "pdf_chunk",
                        "chunk_id": c.id,
                        "page_number": page_num,
                        "chunk_index": c.chunk_index,
                        "text": c.content,
                        "text_hash": _text_hash(c.content),
                    },
                }
            )

        to_index = [
            item
            for item in candidates
            if item["id"] not in existing
            or existing[item["id"]].get("text_hash") != item["metadata"]["text_hash"]
        ]
        if not to_index:
            return

        vectors = self.embedder.embed_batch([item["text"] for item in to_index])
        batch = []
        for item, vec in zip(to_index, vectors):
            batch.append(
                {
                    "id": item["id"],
                    "vector": vec,
                    "embedding_model": self.embedder.active_model_id,
                    "metadata": item["metadata"],
                }
            )
        self.vector_store.add_batch(batch)

    def search(
        self,
        db: Any,
        user_id: int,
        query: str,
        book_ids: Optional[Sequence[int]] = None,
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        """Search the user's library (Books, Notes, Flashcards, PDFChunks)."""
        if not query or not query.strip():
            return []

        if db is not None:
            self._ensure_user_indexed(db, user_id)

        query_vec = self.embedder.embed_text(query)
        filters: Dict[str, Any] = {"user_id": user_id}
        if book_ids:
            cleaned_ids = [int(bid) for bid in book_ids if bid is not None]
            if len(cleaned_ids) == 1:
                filters["book_id"] = cleaned_ids[0]
            elif len(cleaned_ids) > 1:
                filters["book_id"] = cleaned_ids

        # Fetch more candidates if we want to filter out web docs (type != 'web')
        raw_hits = self.vector_store.search(
            query_vector=query_vec,
            top_k=max(top_k * 3, 15),
            filters=filters,
            embedding_model=self.embedder.active_model_id,
        )

        results: List[Dict[str, Any]] = []
        for hit in raw_hits:
            meta = hit.get("metadata", {})
            if meta.get("type") == "web":
                continue
            # Defensive user isolation check
            if meta.get("user_id") != user_id:
                continue

            page_number = meta.get("page_number")
            chunk_index = meta.get("chunk_index", 0)
            if meta.get("type") == "pdf_chunk" and page_number is None:
                page_number = chunk_index + 1

            results.append(
                {
                    "doc_id": hit["id"],
                    "text": meta.get("text", ""),
                    "source_type": meta.get("type", "library"),
                    "book_id": meta.get("book_id"),
                    "book_title": meta.get("book_title", "Library Item"),
                    "page_number": page_number,
                    "chunk_index": chunk_index,
                    "score": round(float(hit["score"]), 4),
                }
            )
            if len(results) >= top_k:
                break

        return results
