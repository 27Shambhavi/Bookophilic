from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database.connection import get_db
from app.services.recommendation_service import RecommendationService
from app.models.user_model import User
from app.dependencies.auth import get_current_user

router = APIRouter(prefix="/recommendations", tags=["recommendations"])
rec_service = RecommendationService()


def _serialize_rec(r):
    return {
        "id": r.id,
        "user_id": r.user_id,
        "book_id": r.book_id,
        "recommended_title": r.recommended_title,
        "recommended_author": r.recommended_author,
        "reason": r.reason,
        "score": r.score,
        "created_at": r.created_at,
    }


@router.get("/")
def get_recommendations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    recs = rec_service.get_user_recommendations(db, current_user.id)
    return [_serialize_rec(r) for r in recs]


@router.post("/generate")
def generate_recommendations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    recs = rec_service.generate_and_save_recommendations(db, current_user.id)
    return {
        "message": f"Successfully generated {len(recs)} recommendations",
        "data": [_serialize_rec(r) for r in recs],
    }
