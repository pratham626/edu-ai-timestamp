import math
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload
from app.core.database import SessionLocal, get_db
from app.core.exceptions import ConfigurationRequirementError
from app.models import (
    ProcessingJob,
    ProcessingLog,
    Review,
    TimestampRevisionHistory,
    Topic,
    Transcript,
    Video,
    VideoBatch,
)
from app.schemas.analysis import BoundarySection, TopicOut, TranscriptOut, TranscriptSegmentOut, VideoReportResponse
from app.schemas.video import BulkDeleteRequest, BulkProcessRequest, PaginatedVideosResponse, VideoSummaryRow, VideoUpdate
from app.services.ai.language_utils import get_localized_section_labels
from app.services.media.ffmpeg_service import probe_media_metadata
from app.services.pipeline.orchestrator import process_video_pipeline
from app.services.storage import get_storage_adapter
from app.workers.local_runner import enqueue_local_job, is_redis_broker_reachable
from app.workers.tasks import dispatch_batch_jobs, process_single_video_task

router = APIRouter(prefix="/videos", tags=["Videos"])


def _run_video_background(video_id: int, job_id: int, force_retranscribe: bool) -> None:
    db = SessionLocal()
    try:
        video = db.query(Video).filter(Video.id == video_id).first()
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        if video:
            process_video_pipeline(db, video, job=job, force_retranscribe=force_retranscribe)
    except Exception:
        pass
    finally:
        db.close()


@router.get("", response_model=PaginatedVideosResponse)
def list_videos(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    search: Optional[str] = None,
    class_name: Optional[str] = None,
    subject: Optional[str] = None,
    language: Optional[str] = None,
    processing_status: Optional[str] = None,
    review_status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(Video).options(joinedload(Video.analysis_report))

    if search:
        like = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Video.video_uid.ilike(like),
                Video.external_id.ilike(like),
                Video.filename.ilike(like),
                Video.title.ilike(like),
                Video.chapter.ilike(like),
            )
        )
    if class_name:
        query = query.filter(Video.class_name == class_name)
    if subject:
        query = query.filter(Video.subject == subject)
    if language:
        query = query.filter(Video.language == language)
    if processing_status:
        query = query.filter(Video.processing_status == processing_status)
    if review_status:
        query = query.filter(Video.review_status == review_status)

    total = query.count()
    total_pages = max(1, math.ceil(total / page_size))
    rows = (
        query.order_by(Video.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = []
    for v in rows:
        rep = v.analysis_report
        items.append(
            VideoSummaryRow(
                id=v.id,
                video_uid=v.video_uid,
                external_id=v.external_id,
                filename=v.filename,
                title=v.title,
                class_name=v.class_name,
                subject=v.subject,
                chapter=v.chapter,
                language=v.language,
                medium=v.medium,
                duration_seconds=v.duration_seconds,
                intro_duration=rep.effective_intro_duration if rep else None,
                main_content_duration=rep.effective_main_duration if rep else None,
                outro_duration=rep.effective_outro_duration if rep else None,
                overall_confidence=rep.overall_confidence if rep else None,
                processing_status=v.processing_status,
                review_status=v.review_status,
                requires_review=v.requires_review,
                error_message=v.error_message,
                created_at=v.created_at,
                processed_at=v.processed_at,
            )
        )

    return PaginatedVideosResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{video_id}/report", response_model=VideoReportResponse)
def get_video_report(video_id: int, db: Session = Depends(get_db)):
    video = db.query(Video).options(joinedload(Video.analysis_report)).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")

    if video.duration_seconds is None:
        try:
            local_path = get_storage_adapter().resolve_local_path(video.storage_path)
            if local_path.exists():
                meta = probe_media_metadata(local_path)
                video.duration_seconds = meta.get("duration_seconds")
                video.fps = meta.get("fps")
                video.resolution = meta.get("resolution")
                video.has_audio = bool(meta.get("has_audio", True))
                db.commit()
        except Exception:
            pass

    transcript_row = db.query(Transcript).options(joinedload(Transcript.segments)).filter(Transcript.video_id == video.id).first()
    detected_lang = (
        (transcript_row.detected_language if transcript_row else None)
        or video.language
        or "English"
    )
    if detected_lang in ("hi", "hindi"):
        detected_lang = "Hindi"
    elif detected_lang in ("en", "english"):
        detected_lang = "English"
    elif detected_lang in ("hi-en", "hinglish"):
        detected_lang = "Hinglish"

    section_labels = get_localized_section_labels(detected_lang)

    rep = video.analysis_report
    sec_details = ((rep.ai_evidence or {}).get("section_details") or {}) if rep else {}

    def _sec_meta(key: str, present: bool) -> dict:
        d = sec_details.get(key) or {}
        return {
            "detection_status": d.get("detection_status") or ("detected" if present else "not_detected"),
            "confidence": d.get("confidence", rep.overall_confidence if (rep and present) else None),
            "uncertain": bool(d.get("uncertain", False)),
            "evidence": list(d.get("evidence") or ([] if present else [f"No {key.replace('_', ' ')} detected."])),
        }

    intro_ai_present = bool(rep and rep.intro_duration and rep.intro_duration > 0)
    main_ai_present = bool(rep and rep.main_content_duration and rep.main_content_duration > 0)
    outro_ai_present = bool(rep and rep.outro_duration and rep.outro_duration > 0)
    ai_boundaries = {
        "intro": BoundarySection(
            start_time=rep.intro_start if rep else None,
            end_time=rep.intro_end if rep else None,
            duration=rep.intro_duration if rep else 0.0,
            present=intro_ai_present,
            label=section_labels["intro"],
            **_sec_meta("intro", intro_ai_present),
        ),
        "main_content": BoundarySection(
            start_time=rep.main_content_start if rep else None,
            end_time=rep.main_content_end if rep else None,
            duration=rep.main_content_duration if rep else 0.0,
            present=main_ai_present,
            label=section_labels["main_content"],
            **_sec_meta("main_content", main_ai_present),
        ),
        "outro": BoundarySection(
            start_time=rep.outro_start if rep else None,
            end_time=rep.outro_end if rep else None,
            duration=rep.outro_duration if rep else 0.0,
            present=outro_ai_present,
            label=section_labels["outro"],
            **_sec_meta("outro", outro_ai_present),
        ),
    }
    intro_eff_present = bool(rep and rep.effective_intro_duration and rep.effective_intro_duration > 0)
    main_eff_present = bool(rep and rep.effective_main_duration and rep.effective_main_duration > 0)
    outro_eff_present = bool(rep and rep.effective_outro_duration and rep.effective_outro_duration > 0)
    effective_boundaries = {
        "intro": BoundarySection(
            start_time=rep.effective_intro_start if rep else None,
            end_time=rep.effective_intro_end if rep else None,
            duration=rep.effective_intro_duration if rep else 0.0,
            present=intro_eff_present,
            label=section_labels["intro"],
            **_sec_meta("intro", intro_eff_present),
        ),
        "main_content": BoundarySection(
            start_time=rep.effective_main_start if rep else None,
            end_time=rep.effective_main_end if rep else None,
            duration=rep.effective_main_duration if rep else 0.0,
            present=main_eff_present,
            label=section_labels["main_content"],
            **_sec_meta("main_content", main_eff_present),
        ),
        "outro": BoundarySection(
            start_time=rep.effective_outro_start if rep else None,
            end_time=rep.effective_outro_end if rep else None,
            duration=rep.effective_outro_duration if rep else 0.0,
            present=outro_eff_present,
            label=section_labels["outro"],
            **_sec_meta("outro", outro_eff_present),
        ),
    }

    topics_rows = (
        db.query(Topic)
        .filter(Topic.video_id == video.id, Topic.is_active == True)
        .order_by(Topic.topic_number.asc())
        .all()
    )
    topics = [
        TopicOut(
            id=t.id,
            topic_number=t.topic_number,
            title=t.title,
            start_time=t.start_time,
            end_time=t.end_time,
            duration=t.duration,
            description=t.description,
            source=t.source,
            confidence=t.confidence,
            evidence=t.evidence,
        )
        for t in topics_rows
    ]

    transcript_out = None
    if transcript_row:
        transcript_out = TranscriptOut(
            id=transcript_row.id,
            provider=transcript_row.provider,
            model_name=transcript_row.model_name,
            detected_language=transcript_row.detected_language,
            full_text=transcript_row.full_text,
            word_count=transcript_row.word_count,
            vad_silence_intervals=transcript_row.vad_silence_intervals,
            segments=[
                TranscriptSegmentOut(
                    id=s.id,
                    segment_index=s.segment_index,
                    start_time=s.start_time,
                    end_time=s.end_time,
                    text=s.text,
                    words_json=s.words_json,
                    classification_label=s.classification_label,
                    classification_confidence=s.classification_confidence,
                    classification_reason=s.classification_reason,
                    human_corrected_label=s.human_corrected_label,
                    assigned_topic_number=s.assigned_topic_number,
                )
                for s in transcript_row.segments
            ],
        )

    reviews = db.query(Review).filter(Review.video_id == video.id).order_by(Review.created_at.desc()).all()
    revisions = (
        db.query(TimestampRevisionHistory)
        .filter(TimestampRevisionHistory.video_id == video.id)
        .order_by(TimestampRevisionHistory.version_number.desc())
        .all()
    )
    logs = db.query(ProcessingLog).filter(ProcessingLog.video_id == video.id).order_by(ProcessingLog.created_at.desc()).limit(30).all()

    return VideoReportResponse(
        video={
            "id": video.id,
            "video_uid": video.video_uid,
            "external_id": video.external_id,
            "filename": video.filename,
            "title": video.title,
            "class_name": video.class_name,
            "subject": video.subject,
            "chapter": video.chapter,
            "language": video.language,
            "medium": video.medium,
            "duration_seconds": video.duration_seconds,
            "fps": video.fps,
            "resolution": video.resolution,
            "has_audio": video.has_audio,
            "processing_status": video.processing_status,
            "review_status": video.review_status,
            "requires_review": video.requires_review,
            "error_message": video.error_message,
            "stream_url": f"/api/v1/videos/{video.id}/stream",
        },
        detected_language=detected_lang,
        section_labels=section_labels,
        ai_boundaries=ai_boundaries,
        effective_boundaries=effective_boundaries,
        topics=topics,
        transcript=transcript_out,
        overall_confidence=rep.overall_confidence if rep else 0.0,
        requires_manual_review=rep.requires_manual_review if rep else video.requires_review,
        review_reasons=rep.review_reasons or [] if rep else [],
        validation_report=rep.validation_report if rep else None,
        visual_analysis=rep.visual_analysis if rep else None,
        ai_evidence=rep.ai_evidence if rep else None,
        reviews=[
            {
                "id": r.id,
                "reviewer_name": r.reviewer_name,
                "decision": r.decision,
                "notes": r.notes,
                "created_at": r.created_at.isoformat(),
            }
            for r in reviews
        ],
        revision_history=[
            {
                "version_number": rev.version_number,
                "actor_type": rev.actor_type,
                "actor_name": rev.actor_name,
                "boundaries_snapshot": rev.boundaries_snapshot,
                "topics_count": len(rev.topics_snapshot or []),
                "reason": rev.reason,
                "created_at": rev.created_at.isoformat(),
            }
            for rev in revisions
        ],
        logs=[
            {
                "id": l.id,
                "stage": l.stage,
                "level": l.level,
                "message": l.message,
                "created_at": l.created_at.isoformat(),
            }
            for l in logs
        ],
    )


@router.get("/{video_id}/stream")
def stream_video(video_id: int, db: Session = Depends(get_db)):
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")
    storage = get_storage_adapter()
    local_path = storage.resolve_local_path(video.storage_path)
    if not local_path.exists():
        raise HTTPException(status_code=404, detail=f"Video media file not found at {local_path}")
    return FileResponse(path=local_path, filename=video.filename, media_type=f"video/{video.format or 'mp4'}")


@router.patch("/{video_id}")
def update_video_metadata(video_id: int, payload: VideoUpdate, db: Session = Depends(get_db)):
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(video, field, val)
    db.commit()
    db.refresh(video)
    return {"id": video.id, "video_uid": video.video_uid, "updated": True}


@router.post("/{video_id}/process")
def trigger_video_processing(
    video_id: int,
    background_tasks: BackgroundTasks,
    sync: bool = Query(False),
    force_retranscribe: bool = Query(False),
    use_feedback: Optional[bool] = Query(None),
    db: Session = Depends(get_db),
):
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")

    active_job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.video_id == video.id, ProcessingJob.status.in_(["queued", "running"]))
        .first()
    )
    if active_job:
        raise HTTPException(status_code=409, detail="A processing job is already active for this video.")

    job = ProcessingJob(
        video_id=video.id,
        batch_id=video.batch_id,
        status="queued",
        current_stage="queued",
    )
    db.add(job)
    video.processing_status = "queued"
    db.commit()
    db.refresh(job)

    if sync:
        try:
            process_video_pipeline(
                db,
                video,
                job=job,
                force_retranscribe=force_retranscribe,
                use_feedback_learning=use_feedback,
            )
            return {"status": "completed", "video_id": video.id, "job_id": job.id}
        except ConfigurationRequirementError as exc:
            raise HTTPException(status_code=424, detail=exc.message)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    if is_redis_broker_reachable():
        try:
            res = process_single_video_task.delay(job.id, force_retranscribe=force_retranscribe)
            job.celery_task_id = res.id
            db.commit()
        except Exception:
            enqueue_local_job(job.id, force_retranscribe=force_retranscribe)
    else:
        enqueue_local_job(job.id, force_retranscribe=force_retranscribe)

    return {"status": "queued", "video_id": video.id, "job_id": job.id}


@router.post("/process-bulk")
def process_bulk_videos(payload: BulkProcessRequest, db: Session = Depends(get_db)):
    """Queue and start processing multiple/all pending or failed videos in controlled batches."""
    statuses = []
    if payload.include_pending:
        statuses.extend(["pending", "paused"])
    if payload.include_failed:
        statuses.append("failed")

    query = db.query(Video)
    if payload.video_ids:
        query = query.filter(Video.id.in_(payload.video_ids))
        if statuses:
            query = query.filter(Video.processing_status.in_(statuses + ["completed"] if payload.force_retranscribe else statuses))
    else:
        if not statuses:
            statuses = ["pending"]
        query = query.filter(Video.processing_status.in_(statuses))

    target_videos = query.order_by(Video.id.asc()).all()
    if not target_videos:
        return {"batch_id": None, "queued_jobs": 0, "total_targeted": 0, "message": "No matching videos to process."}

    batch = VideoBatch(
        name=f"Bulk Analysis ({len(target_videos)} videos)",
        source_type="bulk",
        batch_size=payload.batch_size,
        worker_concurrency=payload.worker_concurrency,
        total_videos=len(target_videos),
    )
    db.add(batch)
    db.flush()

    for v in target_videos:
        v.batch_id = batch.id
        if v.processing_status in ("failed", "completed"):
            v.processing_status = "pending"
            v.error_message = None
    db.commit()

    queued = dispatch_batch_jobs(db, batch)
    return {
        "batch_id": batch.id,
        "batch_uid": batch.batch_uid,
        "total_targeted": len(target_videos),
        "queued_jobs": queued,
        "status": batch.status,
    }


@router.post("/delete-bulk")
def delete_bulk_videos(payload: BulkDeleteRequest, db: Session = Depends(get_db)):
    """
    Delete multiple selected videos from the catalog in one operation.
    Preserves original source video files on disk by default unless delete_source_files=true.
    """
    videos = db.query(Video).filter(Video.id.in_(payload.video_ids)).all()
    if not videos:
        return {
            "deleted_count": 0,
            "deleted_ids": [],
            "source_files_deleted": 0,
            "source_files_preserved": 0,
        }

    storage = get_storage_adapter()
    deleted_ids = []
    source_deleted = 0
    for video in videos:
        if payload.delete_source_files and video.storage_path:
            try:
                lp = storage.resolve_local_path(video.storage_path)
                if lp.exists():
                    lp.unlink()
                    source_deleted += 1
            except Exception:
                pass
        deleted_ids.append(video.id)
        db.delete(video)

    db.commit()
    return {
        "deleted_count": len(deleted_ids),
        "deleted_ids": deleted_ids,
        "source_files_deleted": source_deleted,
        "source_files_preserved": len(deleted_ids) - source_deleted,
    }


@router.delete("/{video_id}")
def delete_video(
    video_id: int,
    delete_source_file: bool = Query(False),
    db: Session = Depends(get_db),
):
    """
    Remove a video and its associated catalog records from the database.
    Preserves the original source video file on disk by default unless delete_source_file=true.
    """
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")

    source_deleted = False
    if delete_source_file and video.storage_path:
        try:
            lp = get_storage_adapter().resolve_local_path(video.storage_path)
            if lp.exists():
                lp.unlink()
                source_deleted = True
        except Exception:
            source_deleted = False

    video_name = video.title or video.filename
    db.delete(video)
    db.commit()
    return {
        "deleted": True,
        "video_id": video_id,
        "video_name": video_name,
        "source_file_deleted": source_deleted,
        "source_file_preserved": not source_deleted,
    }
