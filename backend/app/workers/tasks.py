from datetime import datetime, timezone
from typing import Optional
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.exceptions import ConfigurationRequirementError
from app.models import ProcessingJob, Video, VideoBatch
from app.services.pipeline.orchestrator import process_video_pipeline
from app.workers.celery_app import celery_app
from app.workers.local_runner import enqueue_local_job, is_redis_broker_reachable


def _sync_batch_counters(db, batch_id: Optional[int]) -> None:
    if not batch_id:
        return
    batch = db.query(VideoBatch).filter(VideoBatch.id == batch_id).first()
    if not batch:
        return
    videos = db.query(Video).filter(Video.batch_id == batch_id).all()
    batch.total_videos = len(videos)
    batch.completed_videos = sum(1 for v in videos if v.processing_status == "completed")
    batch.failed_videos = sum(1 for v in videos if v.processing_status == "failed")
    pending_or_running = sum(1 for v in videos if v.processing_status in ("pending", "queued", "processing"))
    if batch.status not in ("paused", "cancelled") and pending_or_running == 0 and batch.total_videos > 0:
        batch.status = "partial_failure" if batch.failed_videos > 0 else "completed"
        batch.completed_at = datetime.now(timezone.utc)
    db.commit()


@celery_app.task(bind=True, max_retries=3)
def process_single_video_task(self, job_id: int, force_retranscribe: bool = False) -> dict:
    settings = get_settings()
    db = SessionLocal()
    try:
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        if not job:
            return {"status": "missing_job", "job_id": job_id}

        if job.status in ("cancelled", "paused"):
            return {"status": job.status, "job_id": job_id}

        if job.batch_id:
            batch = db.query(VideoBatch).filter(VideoBatch.id == job.batch_id).first()
            if batch and batch.status in ("paused", "cancelled"):
                job.status = batch.status
                db.commit()
                return {"status": f"batch_{batch.status}", "job_id": job_id}

        video = db.query(Video).filter(Video.id == job.video_id).first()
        if not video:
            job.status = "failed"
            job.error_message = "Associated video record not found."
            db.commit()
            return {"status": "failed", "job_id": job_id}

        try:
            process_video_pipeline(db, video, job=job, force_retranscribe=force_retranscribe)
            _sync_batch_counters(db, job.batch_id)
            return {"status": "completed", "video_id": video.id, "job_id": job.id}
        except ConfigurationRequirementError:
            _sync_batch_counters(db, job.batch_id)
            raise
        except Exception as exc:
            if job.retry_count < min(job.max_retries, settings.MAX_RETRIES):
                job.retry_count += 1
                db.commit()
                raise self.retry(exc=exc, countdown=10 * job.retry_count)
            _sync_batch_counters(db, job.batch_id)
            raise
    finally:
        db.close()


def dispatch_batch_jobs(db, batch: VideoBatch) -> int:
    """
    Queue up to `batch.batch_size` pending videos for Celery processing without
    overwhelming memory or scheduling all 19,000 videos simultaneously.
    """
    batch.status = "running"
    if not batch.started_at:
        batch.started_at = datetime.now(timezone.utc)

    pending_videos = (
        db.query(Video)
        .filter(Video.batch_id == batch.id, Video.processing_status.in_(["pending", "paused"]))
        .order_by(Video.id.asc())
        .limit(batch.batch_size)
        .all()
    )

    use_celery = is_redis_broker_reachable()
    queued_count = 0
    for video in pending_videos:
        # Prevent duplicate active jobs
        active_job = (
            db.query(ProcessingJob)
            .filter(ProcessingJob.video_id == video.id, ProcessingJob.status.in_(["pending", "queued", "running"]))
            .first()
        )
        if active_job:
            continue

        job = ProcessingJob(
            video_id=video.id,
            batch_id=batch.id,
            status="queued",
            current_stage="queued",
            max_retries=get_settings().MAX_RETRIES,
        )
        db.add(job)
        db.flush()

        video.processing_status = "queued"
        db.commit()

        if use_celery:
            try:
                async_res = process_single_video_task.delay(job.id)
                job.celery_task_id = async_res.id
                db.commit()
            except Exception:
                enqueue_local_job(job.id, max_workers=batch.worker_concurrency)
        else:
            enqueue_local_job(job.id, max_workers=batch.worker_concurrency)
        queued_count += 1

    db.commit()
    return queued_count
