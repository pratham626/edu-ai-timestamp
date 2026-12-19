from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models import ProcessingJob, ProcessingLog, Video, VideoBatch
from app.schemas.batch import BatchControlRequest, BatchCreateRequest, BatchOut
from app.workers.tasks import dispatch_batch_jobs

router = APIRouter(prefix="/batches", tags=["Batches & Jobs"])


@router.get("", response_model=List[BatchOut])
def list_batches(db: Session = Depends(get_db)):
    batches = db.query(VideoBatch).order_by(VideoBatch.created_at.desc()).all()
    return [
        BatchOut(
            id=b.id,
            batch_uid=b.batch_uid,
            name=b.name,
            description=b.description,
            source_type=b.source_type,
            status=b.status,
            batch_size=b.batch_size,
            worker_concurrency=b.worker_concurrency,
            total_videos=b.total_videos,
            completed_videos=b.completed_videos,
            failed_videos=b.failed_videos,
            created_at=b.created_at,
            started_at=b.started_at,
            completed_at=b.completed_at,
        )
        for b in batches
    ]


@router.post("", response_model=BatchOut)
def create_batch(payload: BatchCreateRequest, db: Session = Depends(get_db)):
    batch = VideoBatch(
        name=payload.name,
        description=payload.description,
        source_type="manual",
        batch_size=payload.batch_size,
        worker_concurrency=payload.worker_concurrency,
    )
    db.add(batch)
    db.flush()

    if payload.video_ids:
        videos = db.query(Video).filter(Video.id.in_(payload.video_ids)).all()
    else:
        videos = db.query(Video).filter(Video.processing_status == "pending", Video.batch_id.is_(None)).limit(payload.batch_size).all()

    for v in videos:
        v.batch_id = batch.id
    batch.total_videos = len(videos)
    db.commit()
    db.refresh(batch)

    return BatchOut(
        id=batch.id,
        batch_uid=batch.batch_uid,
        name=batch.name,
        description=batch.description,
        source_type=batch.source_type,
        status=batch.status,
        batch_size=batch.batch_size,
        worker_concurrency=batch.worker_concurrency,
        total_videos=batch.total_videos,
        completed_videos=batch.completed_videos,
        failed_videos=batch.failed_videos,
        created_at=batch.created_at,
        started_at=batch.started_at,
        completed_at=batch.completed_at,
    )


@router.post("/{batch_id}/start")
def start_batch(batch_id: int, payload: Optional[BatchControlRequest] = None, db: Session = Depends(get_db)):
    batch = db.query(VideoBatch).filter(VideoBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    if payload:
        if payload.batch_size is not None:
            batch.batch_size = payload.batch_size
        if payload.worker_concurrency is not None:
            batch.worker_concurrency = payload.worker_concurrency
    queued = dispatch_batch_jobs(db, batch)
    return {"batch_id": batch.id, "status": batch.status, "queued_jobs": queued}


@router.post("/{batch_id}/pause")
def pause_batch(batch_id: int, db: Session = Depends(get_db)):
    batch = db.query(VideoBatch).filter(VideoBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    batch.status = "paused"
    db.query(ProcessingJob).filter(
        ProcessingJob.batch_id == batch.id,
        ProcessingJob.status.in_(["pending", "queued"]),
    ).update({"status": "paused"}, synchronize_session=False)
    db.query(Video).filter(
        Video.batch_id == batch.id,
        Video.processing_status == "queued",
    ).update({"processing_status": "paused"}, synchronize_session=False)
    db.commit()
    return {"batch_id": batch.id, "status": "paused"}


@router.post("/{batch_id}/resume")
def resume_batch(batch_id: int, db: Session = Depends(get_db)):
    batch = db.query(VideoBatch).filter(VideoBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    db.query(Video).filter(
        Video.batch_id == batch.id,
        Video.processing_status == "paused",
    ).update({"processing_status": "pending"}, synchronize_session=False)
    db.commit()
    queued = dispatch_batch_jobs(db, batch)
    return {"batch_id": batch.id, "status": batch.status, "resumed_jobs": queued}


@router.post("/{batch_id}/retry-failed")
def retry_failed_in_batch(batch_id: int, db: Session = Depends(get_db)):
    batch = db.query(VideoBatch).filter(VideoBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    updated = (
        db.query(Video)
        .filter(Video.batch_id == batch.id, Video.processing_status == "failed")
        .update({"processing_status": "pending", "error_message": None}, synchronize_session=False)
    )
    db.commit()
    queued = dispatch_batch_jobs(db, batch)
    return {"batch_id": batch.id, "reset_failed_videos": updated, "queued_jobs": queued}


@router.post("/{batch_id}/cancel-pending")
def cancel_pending_in_batch(batch_id: int, db: Session = Depends(get_db)):
    batch = db.query(VideoBatch).filter(VideoBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    batch.status = "cancelled"
    cancelled_jobs = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.batch_id == batch.id, ProcessingJob.status.in_(["pending", "queued", "paused"]))
        .update({"status": "cancelled"}, synchronize_session=False)
    )
    cancelled_videos = (
        db.query(Video)
        .filter(Video.batch_id == batch.id, Video.processing_status.in_(["pending", "queued", "paused"]))
        .update({"processing_status": "cancelled"}, synchronize_session=False)
    )
    db.commit()
    return {"batch_id": batch.id, "cancelled_jobs": cancelled_jobs, "cancelled_videos": cancelled_videos}


@router.get("/logs")
def get_processing_logs(
    video_id: Optional[int] = Query(None),
    level: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = db.query(ProcessingLog)
    if video_id is not None:
        query = query.filter(ProcessingLog.video_id == video_id)
    if level:
        query = query.filter(ProcessingLog.level == level.upper())
    logs = query.order_by(ProcessingLog.created_at.desc()).limit(limit).all()
    return [
        {
            "id": l.id,
            "video_id": l.video_id,
            "job_id": l.job_id,
            "stage": l.stage,
            "level": l.level,
            "message": l.message,
            "details": l.details,
            "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]
