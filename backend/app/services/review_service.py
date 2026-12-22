from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from app.models import (
    AnalysisReport,
    Review,
    Timestamp,
    TimestampRevisionHistory,
    Topic,
    Transcript,
    TranscriptSegment,
    Video,
)
from app.models.feedback import UserCorrection
from app.schemas.review import ReviewSubmission
from app.services.ai.feedback_learning_engine import detect_contradictions
from app.services.ai.provider_registry import get_active_provider_config


def _excerpt_for_window(
    segments: List[TranscriptSegment],
    start_t: Optional[float],
    end_t: Optional[float],
    fallback_full_text: str = "",
) -> str:
    if segments:
        if start_t is not None and end_t is not None and end_t > start_t:
            hits = [
                (s.text or "").strip()
                for s in segments
                if s.end_time > start_t and s.start_time < end_t and (s.text or "").strip()
            ]
            if hits:
                return " ".join(hits)[:600]
        if start_t is not None:
            hits = [
                (s.text or "").strip()
                for s in segments
                if s.end_time >= max(0.0, start_t - 5.0) and s.start_time <= start_t + 30.0 and (s.text or "").strip()
            ]
            if hits:
                return " ".join(hits)[:600]
        return " ".join((s.text or "").strip() for s in segments[:4])[:600]
    return (fallback_full_text or "")[:600]


def _diff_float(a: Optional[float], b: Optional[float], eps: float = 0.05) -> bool:
    if a is None and b is None:
        return False
    if a is None or b is None:
        return True
    return abs(float(a) - float(b)) > eps


def _capture_user_corrections(
    db: Session,
    *,
    video: Video,
    report: AnalysisReport,
    payload: ReviewSubmission,
    orig_meta: Dict[str, Optional[str]],
    orig_ai_topics: List[Topic],
    orig_boundaries: Dict[str, Any],
    segments: List[TranscriptSegment],
    full_transcript_text: str,
) -> List[UserCorrection]:
    """
    Create structured UserCorrection records for every difference between original AI output
    and the reviewer's saved corrections. Never overwrites original AI predictions.
    """
    cfg = get_active_provider_config(db)
    pmeta = report.pipeline_metadata or {}
    model_name = str(pmeta.get("model_used") or cfg.get("llm_model") or "qwen3-4b")
    model_version = str(cfg.get("processing_params", {}).get("model_version") or "qwen3-4b-local-v1")

    val_status = payload.validation_status if payload.validation_status in ("validated", "pending_validation") else "validated"
    split = payload.dataset_split if payload.dataset_split in ("train", "holdout_validation") else "train"
    reason = payload.correction_reason or payload.notes
    eff_lang = video.language or orig_meta.get("language") or "English"
    eff_med = video.medium or orig_meta.get("medium")
    video_name = video.title or video.filename

    created: List[UserCorrection] = []

    def _add_corr(**kwargs: Any) -> None:
        row = UserCorrection(
            video_id=video.id,
            video_uid=video.video_uid,
            video_name=video_name,
            video_filename=video.filename,
            video_duration=video.duration_seconds,
            original_class=orig_meta.get("class_name"),
            corrected_class=video.class_name,
            original_subject=orig_meta.get("subject"),
            corrected_subject=video.subject,
            language=eff_lang,
            medium=eff_med,
            correction_reason=reason,
            confidence_before_correction=report.overall_confidence,
            model_name=model_name,
            model_version=model_version,
            validation_status=val_status,
            dataset_split=split,
            reviewer_name=payload.reviewer_name,
            **kwargs,
        )
        db.add(row)
        created.append(row)

    # 1. Introduction start/end correction
    if payload.intro_start is not None or payload.intro_end is not None:
        ai_i = orig_boundaries["intro"]
        if _diff_float(ai_i["start_time"], report.effective_intro_start) or _diff_float(ai_i["end_time"], report.effective_intro_end):
            excerpt = _excerpt_for_window(
                segments,
                report.effective_intro_start if report.effective_intro_start is not None else ai_i["start_time"],
                max(report.effective_intro_end or 0.0, ai_i["end_time"] or 0.0, 20.0),
                full_transcript_text,
            )
            _add_corr(
                field_name="intro_timestamps",
                correction_type="intro_boundary",
                original_ai_prediction=ai_i,
                corrected_value={
                    "start_time": report.effective_intro_start,
                    "end_time": report.effective_intro_end,
                    "duration": report.effective_intro_duration,
                },
                original_timestamps=ai_i,
                corrected_timestamps={
                    "start_time": report.effective_intro_start,
                    "end_time": report.effective_intro_end,
                    "duration": report.effective_intro_duration,
                },
                original_start_time=ai_i["start_time"],
                original_end_time=ai_i["end_time"],
                corrected_start_time=report.effective_intro_start,
                corrected_end_time=report.effective_intro_end,
                topic_name=video.chapter or "Introduction",
                transcript_excerpt=excerpt,
                related_transcript=excerpt,
            )

    # 2. Main content boundary correction
    if payload.main_content_start is not None or payload.main_content_end is not None:
        ai_m = orig_boundaries["main_content"]
        if _diff_float(ai_m["start_time"], report.effective_main_start) or _diff_float(ai_m["end_time"], report.effective_main_end):
            excerpt = _excerpt_for_window(
                segments,
                min(x for x in (ai_m["start_time"], report.effective_main_start) if x is not None),
                max(x for x in (ai_m["start_time"], report.effective_main_start) if x is not None) + 25.0,
                full_transcript_text,
            )
            _add_corr(
                field_name="main_content_timestamps",
                correction_type="chapter_boundary",
                original_ai_prediction=ai_m,
                corrected_value={
                    "start_time": report.effective_main_start,
                    "end_time": report.effective_main_end,
                    "duration": report.effective_main_duration,
                },
                original_timestamps=ai_m,
                corrected_timestamps={
                    "start_time": report.effective_main_start,
                    "end_time": report.effective_main_end,
                    "duration": report.effective_main_duration,
                },
                original_start_time=ai_m["start_time"],
                original_end_time=ai_m["end_time"],
                corrected_start_time=report.effective_main_start,
                corrected_end_time=report.effective_main_end,
                topic_name=video.chapter or "Main Educational Content",
                transcript_excerpt=excerpt,
                related_transcript=excerpt,
            )

    # 3. Outro start/end correction
    if payload.outro_start is not None or payload.outro_end is not None:
        ai_o = orig_boundaries["outro"]
        if _diff_float(ai_o["start_time"], report.effective_outro_start) or _diff_float(ai_o["end_time"], report.effective_outro_end):
            s_win = report.effective_outro_start if report.effective_outro_start is not None else (ai_o["start_time"] or max(0.0, (video.duration_seconds or 30.0) - 25.0))
            e_win = report.effective_outro_end if report.effective_outro_end is not None else (ai_o["end_time"] or video.duration_seconds)
            excerpt = _excerpt_for_window(segments, s_win, e_win, full_transcript_text)
            _add_corr(
                field_name="outro_timestamps",
                correction_type="outro_boundary",
                original_ai_prediction=ai_o,
                corrected_value={
                    "start_time": report.effective_outro_start,
                    "end_time": report.effective_outro_end,
                    "duration": report.effective_outro_duration,
                },
                original_timestamps=ai_o,
                corrected_timestamps={
                    "start_time": report.effective_outro_start,
                    "end_time": report.effective_outro_end,
                    "duration": report.effective_outro_duration,
                },
                original_start_time=ai_o["start_time"],
                original_end_time=ai_o["end_time"],
                corrected_start_time=report.effective_outro_start,
                corrected_end_time=report.effective_outro_end,
                topic_name=video.chapter or "Outro / Conclusion",
                transcript_excerpt=excerpt,
                related_transcript=excerpt,
            )

    # 4. Topic alignment & chapter boundary corrections
    if payload.topics is not None:
        ai_by_num = {t.topic_number: t for t in orig_ai_topics}
        for idx, t in enumerate(payload.topics):
            orig_t = ai_by_num.get(t.topic_number) or (orig_ai_topics[idx] if idx < len(orig_ai_topics) else None)
            title_changed = orig_t is None or orig_t.title.strip() != t.title.strip()
            time_changed = (
                orig_t is None
                or _diff_float(orig_t.start_time, t.start_time)
                or _diff_float(orig_t.end_time, t.end_time)
            )
            if title_changed or time_changed:
                excerpt = _excerpt_for_window(segments, t.start_time, t.end_time, full_transcript_text)
                orig_obj = (
                    {
                        "topic_number": orig_t.topic_number,
                        "title": orig_t.title,
                        "start_time": orig_t.start_time,
                        "end_time": orig_t.end_time,
                    }
                    if orig_t
                    else None
                )
                new_obj = {
                    "topic_number": t.topic_number,
                    "title": t.title,
                    "start_time": round(t.start_time, 3),
                    "end_time": round(t.end_time, 3),
                }
                _add_corr(
                    field_name="topic_alignment",
                    correction_type="topic_alignment",
                    original_ai_prediction=orig_obj,
                    corrected_value=new_obj,
                    original_topic=orig_t.title if orig_t else None,
                    corrected_topic=t.title,
                    topic_name=t.title,
                    original_timestamps=orig_obj,
                    corrected_timestamps=new_obj,
                    original_start_time=orig_t.start_time if orig_t else None,
                    original_end_time=orig_t.end_time if orig_t else None,
                    corrected_start_time=round(t.start_time, 3),
                    corrected_end_time=round(t.end_time, 3),
                    transcript_excerpt=excerpt,
                    related_transcript=excerpt,
                )

    # 5. Segment category classification, timing, and transcript-to-topic mapping corrections
    if payload.segment_corrections:
        seg_by_idx = {s.segment_index: s for s in segments}
        for sc in payload.segment_corrections:
            seg_row = seg_by_idx.get(sc.segment_index)
            if not seg_row:
                continue
            seg_text = (seg_row.text or "")[:600]
            seg_reason = sc.correction_reason or reason

            # 5a Category classification edit (never overwrites original seg_row.classification_label)
            if sc.classification_label and sc.classification_label != (seg_row.human_corrected_label or seg_row.classification_label):
                old_label = seg_row.classification_label
                seg_row.human_corrected_label = sc.classification_label
                created_row = UserCorrection(
                    video_id=video.id,
                    video_uid=video.video_uid,
                    video_name=video_name,
                    video_filename=video.filename,
                    video_duration=video.duration_seconds,
                    field_name="category_classification",
                    correction_type="category_classification",
                    original_ai_prediction={"segment_index": sc.segment_index, "label": old_label},
                    corrected_value={"segment_index": sc.segment_index, "label": sc.classification_label},
                    original_class=orig_meta.get("class_name"),
                    corrected_class=video.class_name,
                    original_subject=orig_meta.get("subject"),
                    corrected_subject=video.subject,
                    topic_name=sc.topic_name or video.chapter,
                    original_start_time=seg_row.start_time,
                    original_end_time=seg_row.end_time,
                    corrected_start_time=sc.start_time if sc.start_time is not None else seg_row.start_time,
                    corrected_end_time=sc.end_time if sc.end_time is not None else seg_row.end_time,
                    language=eff_lang,
                    medium=eff_med,
                    transcript_excerpt=seg_text,
                    related_transcript=seg_text,
                    correction_reason=seg_reason,
                    confidence_before_correction=seg_row.classification_confidence or report.overall_confidence,
                    model_name=model_name,
                    model_version=model_version,
                    validation_status=val_status,
                    dataset_split=split,
                    reviewer_name=payload.reviewer_name,
                )
                db.add(created_row)
                created.append(created_row)

            # 5b Segment start/end timing edit
            if (sc.start_time is not None and _diff_float(seg_row.start_time, sc.start_time)) or (
                sc.end_time is not None and _diff_float(seg_row.end_time, sc.end_time)
            ):
                new_s = round(sc.start_time if sc.start_time is not None else seg_row.start_time, 3)
                new_e = round(sc.end_time if sc.end_time is not None else seg_row.end_time, 3)
                if new_e > new_s:
                    _add_corr(
                        field_name="segment_timestamps",
                        correction_type="segment_timing",
                        original_ai_prediction={"segment_index": sc.segment_index, "start_time": seg_row.start_time, "end_time": seg_row.end_time},
                        corrected_value={"segment_index": sc.segment_index, "start_time": new_s, "end_time": new_e},
                        original_start_time=seg_row.start_time,
                        original_end_time=seg_row.end_time,
                        corrected_start_time=new_s,
                        corrected_end_time=new_e,
                        topic_name=sc.topic_name or video.chapter,
                        transcript_excerpt=seg_text,
                        related_transcript=seg_text,
                    )

            # 5c Transcript-to-topic mapping edit
            if sc.assigned_topic_number is not None and sc.assigned_topic_number != seg_row.assigned_topic_number:
                old_top = seg_row.assigned_topic_number
                seg_row.assigned_topic_number = sc.assigned_topic_number
                _add_corr(
                    field_name="transcript_topic_mapping",
                    correction_type="transcript_topic_mapping",
                    original_ai_prediction={"segment_index": sc.segment_index, "topic_number": old_top},
                    corrected_value={"segment_index": sc.segment_index, "topic_number": sc.assigned_topic_number, "topic_name": sc.topic_name},
                    original_topic=str(old_top) if old_top is not None else None,
                    corrected_topic=sc.topic_name or f"Topic {sc.assigned_topic_number}",
                    topic_name=sc.topic_name or f"Topic {sc.assigned_topic_number}",
                    original_start_time=seg_row.start_time,
                    original_end_time=seg_row.end_time,
                    transcript_excerpt=seg_text,
                    related_transcript=seg_text,
                )

    # 6. Metadata classification corrections (Class, Subject, Chapter, Language, Medium)
    base_excerpt = _excerpt_for_window(segments, 0.0, 45.0, full_transcript_text)
    meta_pairs = [
        ("class_name", orig_meta.get("class_name"), video.class_name),
        ("subject", orig_meta.get("subject"), video.subject),
        ("chapter", orig_meta.get("chapter"), video.chapter),
        ("language", orig_meta.get("language"), video.language),
        ("medium", orig_meta.get("medium"), video.medium),
    ]
    for field_name, old_val, new_val in meta_pairs:
        if new_val is not None and (old_val or "").strip() != (new_val or "").strip():
            _add_corr(
                field_name=field_name,
                correction_type="category_classification" if field_name in ("class_name", "subject") else "metadata_correction",
                original_ai_prediction=old_val,
                corrected_value=new_val,
                topic_name=video.chapter or video.title,
                transcript_excerpt=base_excerpt,
                related_transcript=base_excerpt,
            )

    return created


def submit_human_review(db: Session, video: Video, payload: ReviewSubmission) -> Dict[str, Any]:
    """
    Record a human review decision and automatic structured feedback corrections.
    Never overwrites the original AI baseline in AnalysisReport (intro_*, main_content_*, outro_*)
    or historical AI Timestamp/Topic rows; stores corrections in effective_* and user_corrections.
    """
    report = db.query(AnalysisReport).filter(AnalysisReport.video_id == video.id).first()
    if not report:
        raise ValueError("Cannot review a video that has no analysis report yet.")

    orig_meta = {
        "class_name": video.class_name,
        "subject": video.subject,
        "chapter": video.chapter,
        "language": video.language,
        "medium": video.medium,
    }
    orig_ai_topics = (
        db.query(Topic)
        .filter(Topic.video_id == video.id, Topic.source == "ai")
        .order_by(Topic.topic_number.asc(), Topic.id.asc())
        .all()
    )

    original_snapshot = {
        "intro": {"start_time": report.intro_start, "end_time": report.intro_end, "duration": report.intro_duration},
        "main_content": {
            "start_time": report.main_content_start,
            "end_time": report.main_content_end,
            "duration": report.main_content_duration,
        },
        "outro": {"start_time": report.outro_start, "end_time": report.outro_end, "duration": report.outro_duration},
    }

    # Update editable metadata fields if supplied
    for attr in ("class_name", "subject", "chapter", "language", "medium"):
        new_val = getattr(payload, attr, None)
        if new_val is not None:
            setattr(video, attr, new_val.strip() if isinstance(new_val, str) else new_val)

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

    transcript_row = db.query(Transcript).filter(Transcript.video_id == video.id).first()
    segments = (
        db.query(TranscriptSegment)
        .filter(TranscriptSegment.transcript_id == transcript_row.id)
        .order_by(TranscriptSegment.segment_index.asc())
        .all()
        if transcript_row
        else []
    )
    full_tx = transcript_row.full_text if transcript_row else ""

    saved_corrections: List[UserCorrection] = []
    if payload.decision == "corrected" or payload.segment_corrections:
        saved_corrections = _capture_user_corrections(
            db,
            video=video,
            report=report,
            payload=payload,
            orig_meta=orig_meta,
            orig_ai_topics=orig_ai_topics,
            orig_boundaries=original_snapshot,
            segments=segments,
            full_transcript_text=full_tx,
        )

    if has_boundary_edits or corrected_topics_dump is not None or payload.segment_corrections:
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
                reason=payload.correction_reason or payload.notes or f"Reviewer decision: {payload.decision}",
            )
        )

    db.commit()
    conflicts = detect_contradictions(db, commit=True) if saved_corrections else []
    db.refresh(review_record)
    for c in saved_corrections:
        db.refresh(c)

    return {
        "review_id": review_record.id,
        "video_id": video.id,
        "video_uid": video.video_uid,
        "decision": review_record.decision,
        "review_status": video.review_status,
        "corrections_saved": len(saved_corrections),
        "correction_ids": [c.correction_id for c in saved_corrections],
        "contradictions_detected": len(conflicts),
        "feedback_saved": len(saved_corrections) > 0,
        "model_weights_modified": False,
        "feedback_message": (
            f"Saved {len(saved_corrections)} structured feedback correction(s) permanently to SQLite user_corrections table. "
            "Original AI baseline preserved; Qwen3 model weights were NOT altered."
            if saved_corrections
            else f"Saved review decision: {review_record.decision}. Original AI baseline preserved."
        ),
    }
