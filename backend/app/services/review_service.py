from typing import Any, Dict, List
from sqlalchemy.orm import Session
from app.models import (
    AnalysisReport,
    Review,
    Timestamp,
    TimestampRevisionHistory,
    Topic,
    Video,
)
from app.schemas.review import ReviewSubmission


def submit_human_review(db: Session, video: Video, payload: ReviewSubmission) -> Dict[str, Any]:
    """
    Record a human review decision and optional manual corrections.
    Never overwrites the original AI baseline in AnalysisReport (intro_*, main_content_*, outro_*)
    or historical AI Timestamp/Topic rows; stores corrections in effective_* and Review/RevisionHistory.
    """
    report = db.query(AnalysisReport).filter(AnalysisReport.video_id == video.id).first()
    if not report:
        raise ValueError("Cannot review a video that has no analysis report yet.")

    original_snapshot = {
        "intro": {"start_time": report.intro_start, "end_time": report.intro_end, "duration": report.intro_duration},
        "main_content": {
            "start_time": report.main_content_start,
            "end_time": report.main_content_end,
            "duration": report.main_content_duration,
        },
        "outro": {"start_time": report.outro_start, "end_time": report.outro_end, "duration": report.outro_duration},
    }

    has_boundary_edits = any(
        val is not None
        for val in (
            payload.intro_start,
            payload.intro_end,
            payload.main_content_start,
            payload.main_content_end,
            payload.outro_start,
            payload.outro_end,
        )
    )

    if has_boundary_edits:
        # Update effective boundaries while keeping AI baseline intact
        if payload.intro_start is not None or payload.intro_end is not None:
            i_start = payload.intro_start if payload.intro_start is not None else (report.effective_intro_start or 0.0)
            i_end = payload.intro_end if payload.intro_end is not None else (report.effective_intro_end or 0.0)
            if i_end > i_start:
                report.effective_intro_start = round(i_start, 3)
                report.effective_intro_end = round(i_end, 3)
                report.effective_intro_duration = round(i_end - i_start, 3)
            else:
                report.effective_intro_start = None
                report.effective_intro_end = None
                report.effective_intro_duration = 0.0

        if payload.main_content_start is not None or payload.main_content_end is not None:
            m_start = payload.main_content_start if payload.main_content_start is not None else (report.effective_main_start or 0.0)
            m_end = payload.main_content_end if payload.main_content_end is not None else (report.effective_main_end or (video.duration_seconds or 0.0))
            if m_end <= m_start:
                raise ValueError("Main content start time must be less than end time.")
            report.effective_main_start = round(m_start, 3)
            report.effective_main_end = round(m_end, 3)
            report.effective_main_duration = round(m_end - m_start, 3)

        if payload.outro_start is not None or payload.outro_end is not None:
            o_start = payload.outro_start if payload.outro_start is not None else (report.effective_outro_start or 0.0)
            o_end = payload.outro_end if payload.outro_end is not None else (report.effective_outro_end or 0.0)
            if o_end > o_start:
                report.effective_outro_start = round(o_start, 3)
                report.effective_outro_end = round(o_end, 3)
                report.effective_outro_duration = round(o_end - o_start, 3)
            else:
                report.effective_outro_start = None
                report.effective_outro_end = None
                report.effective_outro_duration = 0.0

        # Deactivate prior active Timestamp rows and add new human_corrected rows (preserving AI rows!)
        db.query(Timestamp).filter(Timestamp.video_id == video.id, Timestamp.is_active == True).update({"is_active": False})
        for sec_type, s_val, e_val, d_val in (
            ("intro", report.effective_intro_start, report.effective_intro_end, report.effective_intro_duration),
            ("main_content", report.effective_main_start, report.effective_main_end, report.effective_main_duration),
            ("outro", report.effective_outro_start, report.effective_outro_end, report.effective_outro_duration),
        ):
            if s_val is not None and e_val is not None and d_val > 0:
                db.add(
                    Timestamp(
                        video_id=video.id,
                        section_type=sec_type,
                        start_time=s_val,
                        end_time=e_val,
                        duration=d_val,
                        source="human_corrected",
                        is_active=True,
                        confidence=1.0,
                        evidence={"corrected_by": payload.reviewer_name},
                    )
                )

    corrected_topics_dump: List[Dict[str, Any]] | None = None
    if payload.topics is not None:
        corrected_topics_dump = []
        db.query(Topic).filter(Topic.video_id == video.id, Topic.is_active == True).update({"is_active": False})
        for t in payload.topics:
            if t.end_time <= t.start_time:
                raise ValueError(f"Topic '{t.title}' must have start_time < end_time.")
            dur = round(t.end_time - t.start_time, 3)
            db.add(
                Topic(
                    video_id=video.id,
                    topic_number=t.topic_number,
                    title=t.title,
                    start_time=round(t.start_time, 3),
                    end_time=round(t.end_time, 3),
                    duration=dur,
                    description=t.description,
                    source="human_corrected",
                    is_active=True,
                    confidence=1.0,
                    evidence={"corrected_by": payload.reviewer_name},
                )
            )
            corrected_topics_dump.append({
                "topic_number": t.topic_number,
                "title": t.title,
                "start_time": round(t.start_time, 3),
                "end_time": round(t.end_time, 3),
                "duration": dur,
                "description": t.description,
            })

    review_record = Review(
        video_id=video.id,
        reviewer_name=payload.reviewer_name,
        decision=payload.decision,
        notes=payload.notes,
        corrected_intro_start=payload.intro_start,
        corrected_intro_end=payload.intro_end,
        corrected_main_start=payload.main_content_start,
        corrected_main_end=payload.main_content_end,
        corrected_outro_start=payload.outro_start,
        corrected_outro_end=payload.outro_end,
        corrected_topics_json=corrected_topics_dump,
        original_ai_snapshot=original_snapshot,
    )
    db.add(review_record)

    if payload.decision == "approved":
        video.review_status = "approved"
        video.requires_review = False
        report.requires_manual_review = False
    elif payload.decision == "corrected":
        video.review_status = "corrected"
        video.requires_review = False
        report.requires_manual_review = False
    elif payload.decision == "rejected":
        video.review_status = "rejected"
        video.requires_review = True
        report.requires_manual_review = True
    elif payload.decision == "reprocess_requested":
        video.review_status = "requires_review"
        video.requires_review = True

    if has_boundary_edits or corrected_topics_dump is not None:
        active_topics = (
            db.query(Topic)
            .filter(Topic.video_id == video.id, Topic.is_active == True)
            .order_by(Topic.topic_number)
            .all()
        )
        ver_count = db.query(TimestampRevisionHistory).filter(TimestampRevisionHistory.video_id == video.id).count()
        db.add(
            TimestampRevisionHistory(
                video_id=video.id,
                version_number=ver_count + 1,
                actor_type="human_reviewer",
                actor_name=payload.reviewer_name,
                boundaries_snapshot={
                    "intro": {
                        "start_time": report.effective_intro_start,
                        "end_time": report.effective_intro_end,
                        "duration": report.effective_intro_duration,
                    } if report.effective_intro_duration > 0 else None,
                    "main_content": {
                        "start_time": report.effective_main_start,
                        "end_time": report.effective_main_end,
                        "duration": report.effective_main_duration,
                    },
                    "outro": {
                        "start_time": report.effective_outro_start,
                        "end_time": report.effective_outro_end,
                        "duration": report.effective_outro_duration,
                    } if report.effective_outro_duration > 0 else None,
                },
                topics_snapshot=[
                    {
                        "topic_number": t.topic_number,
                        "title": t.title,
                        "start_time": t.start_time,
                        "end_time": t.end_time,
                        "duration": t.duration,
                        "description": t.description,
                    }
                    for t in active_topics
                ],
                reason=payload.notes or f"Reviewer decision: {payload.decision}",
            )
        )

    db.commit()
    db.refresh(review_record)
    return {
        "review_id": review_record.id,
        "video_id": video.id,
        "video_uid": video.video_uid,
        "decision": review_record.decision,
        "review_status": video.review_status,
    }
