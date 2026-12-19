from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models import Video
from app.schemas.review import ReviewSubmission
from app.services.review_service import submit_human_review

router = APIRouter(prefix="/reviews", tags=["Human Verification"])


@router.post("/videos/{video_id}")
def review_video(video_id: int, payload: ReviewSubmission, db: Session = Depends(get_db)):
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")
    if payload.decision not in {"approved", "rejected", "corrected", "reprocess_requested"}:
        raise HTTPException(status_code=400, detail="Invalid review decision.")
    try:
        return submit_human_review(db, video, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
