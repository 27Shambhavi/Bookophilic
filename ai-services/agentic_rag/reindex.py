"""One-time reindex utility to rebuild library embeddings safely with backups."""

from __future__ import annotations

import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parents[2]
AI_SERVICES_DIR = ROOT_DIR / "ai-services"
BACKEND_DIR = ROOT_DIR / "backend"
for path in (str(AI_SERVICES_DIR), str(BACKEND_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

from agentic_rag.embeddings import EmbeddingService, get_embedding_service
from agentic_rag.vector_store import SimpleVectorStoreBackend
from embeddings.vector_store import SimpleVectorStore


def backup_vector_file(filepath: str) -> Optional[str]:
    """Create a timestamped backup of vectors.json before reindexing."""
    if not os.path.exists(filepath):
        return None
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    backup_path = f"{filepath}.bak.{ts}"
    shutil.copy2(filepath, backup_path)
    return backup_path


def reindex_all_library_vectors(
    db_session: Any,
    embedder: Optional[EmbeddingService] = None,
    vector_filepath: Optional[str] = None,
) -> Dict[str, Any]:
    """Rebuild embeddings for Books, Notes, Flashcards, and PDFChunks with metadata."""
    from app.models.book_model import Book, PDFChunk
    from app.models.flashcard_model import Flashcard
    from app.models.note_model import Note

    embedder = embedder or get_embedding_service()
    raw_store = SimpleVectorStore(filepath=vector_filepath)
    backup_path = backup_vector_file(raw_store.filepath)
    backend = SimpleVectorStoreBackend(store=raw_store)

    items_to_embed: List[Dict[str, Any]] = []

    books = db_session.query(Book).all()
    book_title_map = {b.id: b.title for b in books}

    for b in books:
        text = (
            f"Book: '{b.title}' by {b.author}. "
            f"Genre: {b.genre.name if b.genre else 'General'}. "
            f"Description: {b.description or 'No synopsis'}"
        )
        items_to_embed.append(
            {
                "id": f"agent_user_{b.user_id}_book_{b.id}",
                "text": text,
                "metadata": {
                    "user_id": b.user_id,
                    "book_id": b.id,
                    "book_title": b.title,
                    "type": "book",
                    "page_number": None,
                    "chunk_index": 0,
                    "text": text,
                },
            }
        )

    for n in db_session.query(Note).all():
        title = book_title_map.get(n.book_id, "Unknown Book")
        text = f"Note on page {n.page_number or 'General'} of '{title}': {n.content}"
        items_to_embed.append(
            {
                "id": f"agent_user_{n.user_id}_book_{n.book_id}_note_{n.id}",
                "text": text,
                "metadata": {
                    "user_id": n.user_id,
                    "book_id": n.book_id,
                    "book_title": title,
                    "type": "note",
                    "note_id": n.id,
                    "page_number": n.page_number,
                    "chunk_index": 0,
                    "text": n.content,
                },
            }
        )

    for f in db_session.query(Flashcard).all():
        title = book_title_map.get(f.book_id, "Unknown Book")
        text = f"Flashcard from '{title}': Q: {f.question} | A: {f.answer}"
        items_to_embed.append(
            {
                "id": f"agent_user_{f.user_id}_book_{f.book_id}_card_{f.id}",
                "text": text,
                "metadata": {
                    "user_id": f.user_id,
                    "book_id": f.book_id,
                    "book_title": title,
                    "type": "flashcard",
                    "card_id": f.id,
                    "page_number": None,
                    "chunk_index": 0,
                    "text": text,
                },
            }
        )

    for c in db_session.query(PDFChunk).all():
        title = book_title_map.get(c.book_id, "Unknown Book")
        text = c.content
        if not text or not text.strip():
            continue
        items_to_embed.append(
            {
                "id": f"agent_user_{c.user_id}_book_{c.book_id}_chunk_{c.id}",
                "text": text,
                "metadata": {
                    "user_id": c.user_id,
                    "book_id": c.book_id,
                    "book_title": title,
                    "type": "pdf_chunk",
                    "chunk_id": c.id,
                    "page_number": c.page_number,
                    "chunk_index": c.chunk_index,
                    "text": text,
                },
            }
        )

    if items_to_embed:
        vectors = embedder.embed_batch([it["text"] for it in items_to_embed])
        batch_records = []
        for it, vec in zip(items_to_embed, vectors):
            batch_records.append(
                {
                    "id": it["id"],
                    "vector": vec,
                    "embedding_model": embedder.active_model_id,
                    "metadata": it["metadata"],
                }
            )
        backend.add_batch(batch_records)

    return {
        "backup_path": backup_path,
        "reindexed_count": len(items_to_embed),
        "embedding_model": embedder.active_model_id,
        "dimension": embedder.dimension,
    }


if __name__ == "__main__":
    from app.database.connection import SessionLocal

    db = SessionLocal()
    try:
        summary = reindex_all_library_vectors(db)
        print("Reindex complete:", summary)
    finally:
        db.close()
