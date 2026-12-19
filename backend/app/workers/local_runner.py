from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import socket
import threading
from urllib.parse import urlparse
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import ProcessingJob, Video, VideoBatch
from app.services.pipeline.orchestrator import process_video_pipeline


_executor_lock = threading.Lock()
_executor: ThreadPoolExecutor | None = None
_executor_workers: int = 0


def _get_executor(max_workers: int) -> ThreadPoolExecutor:
    global _executor, _executor_workers
    with _executor_lock:
        if _executor is None or _executor_workers != max_workers:
            _executor = ThreadPoolExecutor(max_workers=max(1, max_workers), thread_name_prefix="edustamp-worker")
            _executor_workers = max(1, max_workers)
        return _executor


def is_redis_broker_reachable(timeout_sec: float = 0.25) -> bool:
    """Fast TCP probe to detect whether Redis is running before calling Celery .delay()."""
    try:
        parsed = urlparse(get_settings().CELERY_BROKER_URL)
        host = parsed.hostname or "localhost"
        port = parsed.port or 6379
        with socket.create_connection((host, port), timeout=timeout_sec):
            return True
    except OSError:
        return False


def _sync_batch_state(db, batch_id: int | None) -> None:
    if not batch_id:
        return
    batch = db.query(VideoBatch).filter(VideoBatch.id == batch_id).first()
    if not batch:
        return
    videos = db.query(Video).filter(Video.batch_id == batch_id).all()
    batch.total_videos = len(videos)
    batch.completed_videos = sum(1 for v in videos if v.processing_status == "completed")
    batch.failed_videos = sum(1 for v in videos if v.processing_status == "failed")
    in_flight = sum(1 for v in videos if v.processing_status in ("queued", "processing"))
    pending_left = sum(1 for v in videos if v.processing_status == "pending")

    if batch.status == "running" and in_flight == 0 and pending_left > 0:
        from app.workers.tasks import dispatch_batch_jobs
        dispatch_batch_jobs(db, batch)
        return

    if batch.status not in ("paused", "cancelled") and in_flight == 0 and pending_left == 0 and batch.total_videos > 0:
        batch.status = "partial_failure" if batch.failed_videos > 0 else "completed"
        batch.completed_at = datetime.now(timezone.utc)
    db.commit()


def _execute_job_in_thread(job_id: int, force_retranscribe: bool = False) -> None:
    db = SessionLocal()
    try:
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        if not job or job.status in ("cancelled", "paused"):
            return

        if job.batch_id:
            batch = db.query(VideoBatch).filter(VideoBatch.id == job.batch_id).first()
            if batch and batch.status in ("paused", "cancelled"):
                job.status = batch.status
                db.commit()
                return

        video = db.query(Video).filter(Video.id == job.video_id).first()
        if not video:
            job.status = "failed"
            job.error_message = "Associated video record not found."
            db.commit()
            return

        try:
            process_video_pipeline(db, video, job=job, force_retranscribe=force_retranscribe)
        except Exception:
            # orchestrator already persisted failed state & error message
            pass
        finally:
            _sync_batch_state(db, job.batch_id)
    finally:
        db.close()


def enqueue_local_job(job_id: int, force_retranscribe: bool = False, max_workers: int = 2) -> None:
    executor = _get_executor(max_workers)
    executor.submit(_execute_job_in_thread, job_id, force_retranscribe)
