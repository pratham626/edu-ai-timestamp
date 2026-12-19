from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models import ProcessingJob, ProcessingLog, Video, VideoBatch
from app.schemas.video import DashboardStats

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/stats", response_model=DashboardStats)
def get_dashboard_stats(db: Session = Depends(get_db)):
    total = db.query(func.count(Video.id)).scalar() or 0
    completed = db.query(func.count(Video.id)).filter(Video.processing_status == "completed").scalar() or 0
    pending = db.query(func.count(Video.id)).filter(Video.processing_status.in_(["pending", "queued"])).scalar() or 0
    processing = db.query(func.count(Video.id)).filter(Video.processing_status == "processing").scalar() or 0
    failed = db.query(func.count(Video.id)).filter(Video.processing_status == "failed").scalar() or 0
    req_review = db.query(func.count(Video.id)).filter(Video.requires_review == True).scalar() or 0
    approved = db.query(func.count(Video.id)).filter(Video.review_status.in_(["approved", "corrected"])).scalar() or 0

    finished = completed + failed
    success_rate = round((completed / finished) * 100.0, 2) if finished > 0 else 0.0
    progress_pct = round((finished / total) * 100.0, 2) if total > 0 else 0.0

    avg_time = (
        db.query(func.avg(ProcessingJob.processing_time_seconds))
        .filter(ProcessingJob.status == "completed", ProcessingJob.processing_time_seconds.isnot(None))
        .scalar()
    )
    avg_sec = round(float(avg_time), 2) if avg_time else 0.0
    from app.services.ai.provider_registry import get_active_provider_config
    cfg = get_active_provider_config(db)
    concurrency = max(1, int(cfg.get("processing_params", {}).get("worker_concurrency", 2)))
    speed_vph = round((3600.0 / avg_sec) * concurrency, 1) if avg_sec > 0 else 0.0
    remaining_videos = pending + processing
    eta_sec = round((remaining_videos * avg_sec) / concurrency, 1) if avg_sec > 0 and remaining_videos > 0 else (0.0 if remaining_videos == 0 else None)

    recent_logs = (
        db.query(ProcessingLog)
        .order_by(ProcessingLog.created_at.desc())
        .limit(15)
        .all()
    )
    recent_activity = [
        {
            "id": log.id,
            "video_id": log.video_id,
            "stage": log.stage,
            "level": log.level,
            "message": log.message,
            "created_at": log.created_at.isoformat(),
        }
        for log in recent_logs
    ]

    recent_jobs = (
        db.query(ProcessingJob)
        .order_by(ProcessingJob.created_at.desc())
        .limit(12)
        .all()
    )
    processing_history = [
        {
            "job_id": j.id,
            "video_id": j.video_id,
            "status": j.status,
            "stage": j.current_stage,
            "progress_percent": j.progress_percent,
            "processing_time_seconds": j.processing_time_seconds,
            "created_at": j.created_at.isoformat(),
            "completed_at": j.completed_at.isoformat() if j.completed_at else None,
        }
        for j in recent_jobs
    ]

    batches = db.query(VideoBatch).order_by(VideoBatch.created_at.desc()).limit(8).all()
    batch_summary = [
        {
            "id": b.id,
            "batch_uid": b.batch_uid,
            "name": b.name,
            "status": b.status,
            "total_videos": b.total_videos,
            "completed_videos": b.completed_videos,
            "failed_videos": b.failed_videos,
        }
        for b in batches
    ]

    failed_videos = (
        db.query(Video.error_message, func.count(Video.id))
        .filter(Video.processing_status == "failed", Video.error_message.isnot(None))
        .group_by(Video.error_message)
        .order_by(func.count(Video.id).desc())
        .limit(8)
        .all()
    )
    error_statistics = [
        {"error": (err[:140] + "...") if len(err) > 140 else err, "count": cnt}
        for err, cnt in failed_videos
    ]

    classes = sorted([r[0] for r in db.query(Video.class_name).distinct().all() if r[0]])
    subjects = sorted([r[0] for r in db.query(Video.subject).distinct().all() if r[0]])
    languages = sorted([r[0] for r in db.query(Video.language).distinct().all() if r[0]])

    return DashboardStats(
        total_videos=total,
        completed_videos=completed,
        pending_videos=pending,
        processing_videos=processing,
        failed_videos=failed,
        videos_requiring_review=req_review,
        approved_videos=approved,
        processing_success_rate=success_rate,
        overall_progress_percent=progress_pct,
        avg_processing_time_seconds=avg_sec,
        processing_speed_videos_per_hour=speed_vph,
        estimated_remaining_seconds=eta_sec,
        recent_activity=recent_activity,
        processing_history=processing_history,
        batch_summary=batch_summary,
        error_statistics=error_statistics,
        filter_options={
            "classes": classes,
            "subjects": subjects,
            "languages": languages,
        },
    )
