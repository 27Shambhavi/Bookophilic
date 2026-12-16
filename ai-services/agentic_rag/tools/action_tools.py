"""Thin action tool wrappers reusing existing Bookophilic backend & AI services."""

from __future__ import annotations

from typing import Any, Dict, List, Optional


class ActionTools:
    """Validated wrappers around FlashcardService, SM-2 schedules, RecommendationService, and InsightAgent."""

    @staticmethod
    def generate_flashcards(
        db: Any,
        user_id: int,
        book_id: Optional[int] = None,
        text: Optional[str] = None,
        count: int = 5,
    ) -> Dict[str, Any]:
        from app.models.book_model import Book
        from app.services.flashcard_service import FlashcardService

        safe_count = max(1, min(10, int(count or 5)))
        service = FlashcardService()

        target_book = None
        if book_id is not None:
            target_book = (
                db.query(Book)
                .filter(Book.id == int(book_id), Book.user_id == user_id)
                .first()
            )
            if not target_book:
                return {
                    "ok": False,
                    "error": f"Book id {book_id} was not found in your library.",
                    "cards": [],
                }
        else:
            target_book = (
                db.query(Book)
                .filter(Book.user_id == user_id)
                .order_by(Book.created_at.desc())
                .first()
            )
            if not target_book:
                return {
                    "ok": False,
                    "error": "No books found in your library. Add a book first to attach generated flashcards.",
                    "cards": [],
                }

        if text and text.strip():
            created = service.generate_ai_flashcards(
                db=db,
                book_id=target_book.id,
                user_id=user_id,
                text_content=text.strip(),
                count=safe_count,
            )
        else:
            created = service.generate_flashcards_from_pdf_chunks(
                db=db,
                book_id=target_book.id,
                user_id=user_id,
                count=safe_count,
            )

        return {
            "ok": True,
            "book_id": target_book.id,
            "book_title": target_book.title,
            "count": len(created),
            "cards": [
                {
                    "id": c.id,
                    "book_id": c.book_id,
                    "question": c.question,
                    "answer": c.answer,
                    "difficulty": c.difficulty,
                }
                for c in created
            ],
        }

    @staticmethod
    def get_due_reviews_and_weak_topics(db: Any, user_id: int, limit: int = 10) -> Dict[str, Any]:
        from app.models.book_model import Book
        from app.models.flashcard_model import Flashcard, RevisionSchedule
        from app.services.flashcard_service import FlashcardService

        service = FlashcardService()
        stats = service.get_user_stats(db, user_id)
        due_cards = service.get_due_flashcards(db, user_id)[:limit]

        # Weak topics: lowest SM-2 ease_factor or repetitions == 0
        weak_rows = (
            db.query(Flashcard, RevisionSchedule)
            .join(RevisionSchedule, RevisionSchedule.flashcard_id == Flashcard.id)
            .filter(Flashcard.user_id == user_id)
            .order_by(RevisionSchedule.ease_factor.asc(), RevisionSchedule.repetitions.asc())
            .limit(limit)
            .all()
        )

        book_titles = {
            b.id: b.title for b in db.query(Book).filter(Book.user_id == user_id).all()
        }

        due_list: List[Dict[str, Any]] = []
        for card in due_cards:
            sched = card.revision_schedule
            due_list.append(
                {
                    "id": card.id,
                    "book_id": card.book_id,
                    "book_title": book_titles.get(card.book_id, "Unknown Book"),
                    "question": card.question,
                    "interval_days": sched.interval_days if sched else 1,
                    "ease_factor": round(sched.ease_factor, 2) if sched else 2.5,
                    "repetitions": sched.repetitions if sched else 0,
                }
            )

        weak_list: List[Dict[str, Any]] = []
        for card, sched in weak_rows:
            if sched.ease_factor < 2.35 or sched.repetitions == 0:
                weak_list.append(
                    {
                        "id": card.id,
                        "book_id": card.book_id,
                        "book_title": book_titles.get(card.book_id, "Unknown Book"),
                        "question": card.question,
                        "ease_factor": round(sched.ease_factor, 2),
                        "repetitions": sched.repetitions,
                        "interval_days": sched.interval_days,
                    }
                )

        return {
            "ok": True,
            "stats": stats,
            "due_cards": due_list,
            "weak_topics": weak_list,
        }

    @staticmethod
    def recommend_books(db: Any, user_id: int, count: int = 5) -> Dict[str, Any]:
        from app.services.recommendation_service import RecommendationService

        safe_count = max(1, min(10, int(count or 5)))
        service = RecommendationService()
        recs = service.generate_and_save_recommendations(db, user_id, count=safe_count)
        return {
            "ok": True,
            "count": len(recs),
            "recommendations": [
                {
                    "id": r.id,
                    "book_id": r.book_id,
                    "title": r.recommended_title,
                    "author": r.recommended_author,
                    "reason": r.reason,
                    "score": round(float(r.score), 3),
                }
                for r in recs
            ],
        }

    @staticmethod
    def mentor_reply(
        mentor_name: Optional[str],
        question: str,
        db: Any = None,
        user_id: Optional[int] = None,
        llm_client: Any = None,
    ) -> Dict[str, Any]:
        from agents.insight_agent import InsightAgent
        from app.services.analytics_service import AnalyticsService
        from shared.constants import INSIGHT_SYSTEM_PROMPT

        mentor = (mentor_name or "").strip() or "Socrates"
        if not question or not question.strip():
            return {"ok": False, "mentor": mentor, "error": "Question cannot be empty.", "reply": ""}

        coaching_context = ""
        if db is not None and user_id is not None:
            analytics = AnalyticsService()
            coaching_context = analytics.get_ai_coaching_insights(db, user_id, mentor=mentor)
        else:
            agent = InsightAgent()
            coaching_context = agent.generate_reading_insights([], "Reader", mentor_name=mentor)

        if llm_client is not None:
            prompt = (
                f"You are speaking in the authentic philosophical voice, style, and wisdom of {mentor}.\n"
                f"Reader's reflection/coaching context:\n{coaching_context}\n\n"
                f"Reader's Question: {question.strip()}\n\n"
                "Provide a thoughtful, concise, book-oriented philosophical response grounded in the reader's growth."
            )
            meta = llm_client.generate_with_meta(prompt, system=INSIGHT_SYSTEM_PROMPT)
            if meta.get("ok"):
                return {
                    "ok": True,
                    "mentor": mentor,
                    "reply": meta["text"],
                    "coaching_context": coaching_context,
                    "provider_used": meta.get("provider_used", "none"),
                }

        return {
            "ok": True,
            "mentor": mentor,
            "reply": coaching_context,
            "coaching_context": coaching_context,
            "provider_used": "insight_agent",
        }
