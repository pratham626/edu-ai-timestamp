from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any, Dict, Optional
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.exceptions import ConfigurationRequirementError, MediaProcessingError
from app.models import (
    AnalysisReport,
    ProcessingJob,
    ProcessingLog,
    Timestamp,
    TimestampRevisionHistory,
    Topic,
    Transcript,
    TranscriptSegment,
    Video,
)
from app.services.ai.feedback_learning_engine import (
    record_feedback_applications,
    retrieve_relevant_feedback,
)
from app.services.ai.language_utils import (
    contains_urdu_script,
    detect_spoken_language,
    get_localized_section_labels,
)
from app.services.ai.llm_classifier import classify_transcript_segments, generate_topics_from_segments
from app.services.ai.provider_registry import get_active_provider_config
from app.services.ai.transcription import transcribe_audio
from app.services.ai.vision_analyzer import classify_keyframes_with_vision
from app.services.media.ffmpeg_service import extract_audio_wav, probe_media_metadata
from app.services.media.scene_service import analyze_video_scenes_and_frames
from app.services.media.vad_service import detect_silence_and_speech_activity
from app.services.pipeline.boundary_detector import detect_boundaries
from app.services.pipeline.validator import validate_timeline
from app.services.storage import get_storage_adapter


def _log(
    db: Session,
    video_id: int,
    video_uid: str,
    job_id: Optional[int],
    stage: str,
    message: str,
    level: str = "INFO",
    details: Optional[Dict[str, Any]] = None,
) -> None:
    db.add(
        ProcessingLog(
            video_id=video_id,
            job_id=job_id,
            stage=stage,
            level=level,
            message=message,
            details=details,
        )
    )
    db.commit()

    # Append to per-video local log file
    try:
        log_file = get_settings().logs_dir / f"{video_uid}.log"
        ts = datetime.now(timezone.utc).isoformat()
        with open(log_file, "a", encoding="utf-8") as lf:
            lf.write(f"{ts} [{level}] ({stage}) {message}\n")
    except Exception:
        pass


def process_video_pipeline(
    db: Session,
    video: Video,
    job: Optional[ProcessingJob] = None,
    force_retranscribe: bool = False,
    use_feedback_learning: Optional[bool] = None,
) -> AnalysisReport:
    """
    Execute the complete 5-stage 100% local AI analysis pipeline for a single video.
    Reuses cached transcription in DB or local transcripts folder unless force_retranscribe=True.
    """
    settings = get_settings()
    provider_cfg = get_active_provider_config(db)
    params = provider_cfg.get("processing_params", {})
    storage = get_storage_adapter(settings)

    start_wall = time.monotonic()
    if job is None:
        job = ProcessingJob(
            video_id=video.id,
            batch_id=video.batch_id,
            status="running",
            current_stage="audio_extraction",
            progress_percent=10.0,
            started_at=datetime.now(timezone.utc),
        )
        db.add(job)
        db.flush()
    else:
        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        job.current_stage = "audio_extraction"
        job.progress_percent = 10.0
    video.processing_status = "processing"
    video.error_message = None
    db.commit()

    try:
        local_video_path = storage.resolve_local_path(video.storage_path)
        if not local_video_path.exists():
            raise MediaProcessingError(f"Video file does not exist at {local_video_path}")

        # STAGE A1: Probe metadata & extract WAV audio locally
        _log(db, video.id, video.video_uid, job.id if job else None, "audio_extraction", f"Probing media and extracting audio from {video.filename}")
        media_meta = probe_media_metadata(local_video_path)
        duration_seconds = float(media_meta["duration_seconds"])
        video.duration_seconds = duration_seconds
        video.fps = media_meta.get("fps")
        video.resolution = media_meta.get("resolution")
        video.has_audio = bool(media_meta.get("has_audio", True))
        db.commit()

        wav_path = settings.audio_dir / f"{video.video_uid}.wav"
        if not wav_path.exists() or force_retranscribe:
            extract_audio_wav(local_video_path, wav_path, timeout_seconds=settings.FFMPEG_TIMEOUT_SECONDS)
        video.audio_path = str(wav_path)
        db.commit()

        # STAGE A2: VAD & Silence detection
        if job:
            job.current_stage = "vad_and_transcription"
            job.progress_percent = 25.0
            db.commit()

        vad_result = detect_silence_and_speech_activity(
            wav_path,
            noise_threshold_db=float(params.get("vad_silence_threshold_db", -35.0)),
            min_silence_duration=float(params.get("min_silence_duration_sec", 0.7)),
        )

        # STAGE A3: Local Speech Transcription (reuse persisted DB or JSON file cache unless legacy Urdu/unclassified)
        transcript_cache_file = settings.transcripts_dir / f"{video.video_uid}.json"
        existing_transcript = db.query(Transcript).filter(Transcript.video_id == video.id).first()

        reuse_db = (
            existing_transcript is not None
            and not force_retranscribe
            and existing_transcript.detected_language in ("Hindi", "English", "Hinglish")
            and not contains_urdu_script(existing_transcript.full_text or "")
        )

        if reuse_db:
            _log(db, video.id, video.video_uid, job.id if job else None, "transcription", "Reusing existing persisted transcript.")
            raw_segments = [
                {
                    "segment_index": s.segment_index,
                    "start_time": s.start_time,
                    "end_time": s.end_time,
                    "text": s.text,
                    "words_json": s.words_json,
                    "avg_logprob": s.avg_logprob,
                    "no_speech_prob": s.no_speech_prob,
                }
                for s in existing_transcript.segments
            ]
            transcript_record = existing_transcript
            detected_lang = existing_transcript.detected_language
        else:
            cache_valid = False
            if transcript_cache_file.exists() and not force_retranscribe:
                cached = json.loads(transcript_cache_file.read_text(encoding="utf-8"))
                if (
                    cached.get("detected_language") in ("Hindi", "English", "Hinglish")
                    and not contains_urdu_script(cached.get("full_text", ""))
                ):
                    _log(db, video.id, video.video_uid, job.id if job else None, "transcription", f"Loading cached transcript from {transcript_cache_file.name}")
                    tx_result = cached
                    cache_valid = True

            if not cache_valid:
                tx_result = transcribe_audio(
                    wav_path=wav_path,
                    provider=provider_cfg["transcription_provider"],
                    model_name=provider_cfg["transcription_model"],
                    language=video.language or provider_cfg.get("default_language"),
                    device_preference=params.get("whisper_device", settings.WHISPER_DEVICE),
                )
                transcript_cache_file.write_text(json.dumps(tx_result, indent=2, ensure_ascii=False), encoding="utf-8")

            if existing_transcript:
                db.delete(existing_transcript)
                db.flush()

            detected_lang = tx_result.get("detected_language")
            if detected_lang not in ("Hindi", "English", "Hinglish"):
                detected_lang = detect_spoken_language(
                    tx_result.get("segments", []),
                    whisper_lang=detected_lang,
                    metadata_language=video.language,
                )

            transcript_record = Transcript(
                video_id=video.id,
                provider=tx_result["provider"],
                model_name=tx_result["model_name"],
                detected_language=detected_lang,
                full_text=tx_result.get("full_text", ""),
                word_count=tx_result.get("word_count", 0),
                vad_silence_intervals=vad_result.get("silence_intervals", []),
                audio_duration_seconds=vad_result.get("total_duration"),
            )
            db.add(transcript_record)
            db.flush()
            raw_segments = tx_result.get("segments", [])
            for seg in raw_segments:
                db.add(
                    TranscriptSegment(
                        transcript_id=transcript_record.id,
                        segment_index=seg["segment_index"],
                        start_time=seg["start_time"],
                        end_time=seg["end_time"],
                        text=seg["text"],
                        words_json=seg.get("words_json"),
                        avg_logprob=seg.get("avg_logprob"),
                        no_speech_prob=seg.get("no_speech_prob"),
                    )
                )
            db.commit()

        # Persist canonical detected language (Hindi / English / Hinglish) cleanly
        if video.language in (None, "", "auto", "hi", "en", "hi-en", "ur"):
            video.language = detected_lang
            db.commit()

        # STAGE B: Local Educational Content Classification (LM Studio -> llama.cpp -> Rule-Based)
        if job:
            job.current_stage = "classification"
            job.progress_percent = 50.0
            db.commit()

        video_meta = {
            "title": video.title,
            "class_name": video.class_name,
            "subject": video.subject,
            "chapter": video.chapter,
            "language": video.language or detected_lang,
            "medium": video.medium,
            "detected_language": detected_lang,
            "duration_seconds": duration_seconds,
        }

        feedback_enabled = (
            use_feedback_learning
            if use_feedback_learning is not None
            else bool(params.get("feedback_learning_enabled", True))
        )
        retrieved_feedback = []
        if feedback_enabled:
            retrieved_feedback = retrieve_relevant_feedback(
                db,
                video_metadata=video_meta,
                segments=raw_segments,
                exclude_video_id=video.id,
                max_examples=int(params.get("feedback_max_examples", 5)),
                min_relevance=float(params.get("feedback_min_relevance", 0.20)),
                require_validated=bool(params.get("feedback_require_validated", False)),
            )
            if retrieved_feedback:
                _log(
                    db,
                    video.id,
                    video.video_uid,
                    job.id if job else None,
                    "feedback_retrieval",
                    f"Retrieved {len(retrieved_feedback)} relevant local feedback example(s) for Qwen3 context (model weights unchanged).",
                    details={"correction_ids": [ex["correction_id"] for ex in retrieved_feedback]},
                )

        classified_segments, llm_meta = classify_transcript_segments(
            segments=raw_segments,
            video_metadata=video_meta,
            provider=provider_cfg["llm_provider"],
            model_name=provider_cfg["llm_model"],
            priority_chain=provider_cfg["local_provider_priority"],
            lm_studio_base_url=provider_cfg["lm_studio_base_url"],
            llama_cpp_model=provider_cfg["llama_cpp_model"],
            llama_cpp_base_url=provider_cfg["llama_cpp_base_url"],
            llama_cpp_model_path=provider_cfg["llama_cpp_model_path"],
            feedback_examples=retrieved_feedback,
        )
        if llm_meta.get("fallback_used"):
            _log(db, video.id, video.video_uid, job.id if job else None, "classification", llm_meta.get("fallback_reason") or "Rule-based fallback active", level="WARNING")

        cls_map = {s["segment_index"]: s for s in classified_segments}
        for seg_row in db.query(TranscriptSegment).filter(TranscriptSegment.transcript_id == transcript_record.id).all():
            cls = cls_map.get(seg_row.segment_index)
            if cls:
                seg_row.classification_label = cls.get("classification_label")
                seg_row.classification_confidence = cls.get("classification_confidence")
                seg_row.classification_reason = cls.get("classification_reason")
        db.commit()

        # STAGE C: Local Visual Analysis (PySceneDetect + OpenCV)
        if job:
            job.current_stage = "vision"
            job.progress_percent = 70.0
            db.commit()

        frames_dir = settings.frames_dir / video.video_uid
        scene_result = analyze_video_scenes_and_frames(
            video_path=local_video_path,
            frames_output_dir=frames_dir,
            scene_threshold=float(params.get("scene_threshold", 27.0)),
            max_frames=int(params.get("max_vision_frames_per_video", 18)),
        )
        classified_frames = classify_keyframes_with_vision(
            frames=scene_result.get("frames", []),
            duration_seconds=duration_seconds,
            provider=provider_cfg["vision_provider"],
        )

        # STAGE D: Boundary Detection
        if job:
            job.current_stage = "boundary_detection"
            job.progress_percent = 82.0
            db.commit()

        boundary_result = detect_boundaries(
            duration_seconds=duration_seconds,
            classified_segments=classified_segments,
            vad_result=vad_result,
            scene_result=scene_result,
            classified_frames=classified_frames,
            confidence_review_threshold=float(params.get("confidence_review_threshold", 0.72)),
        )

        main_sec = boundary_result["main_content"]
        main_segments = [
            s for s in classified_segments
            if s["end_time"] > main_sec["start_time"] and s["start_time"] < main_sec["end_time"]
        ]

        # Topic-Wise Timestamp Generation (LM Studio / llama.cpp / Local Rule-Based Segmentation)
        topics = generate_topics_from_segments(
            main_segments=main_segments,
            main_start=main_sec["start_time"],
            main_end=main_sec["end_time"],
            video_metadata=video_meta,
            provider=provider_cfg["llm_provider"],
            model_name=provider_cfg["llm_model"],
            scenes=scene_result.get("scenes", []),
            silence_intervals=vad_result.get("silence_intervals", []),
            priority_chain=provider_cfg["local_provider_priority"],
            lm_studio_base_url=provider_cfg["lm_studio_base_url"],
            llama_cpp_model=provider_cfg["llama_cpp_model"],
            llama_cpp_base_url=provider_cfg["llama_cpp_base_url"],
            llama_cpp_model_path=provider_cfg["llama_cpp_model_path"],
            feedback_examples=retrieved_feedback,
        )

        if feedback_enabled and retrieved_feedback:
            record_feedback_applications(
                db,
                video_id=video.id,
                job_id=job.id if job else None,
                examples=retrieved_feedback,
                provider_used=str(llm_meta.get("provider_used") or provider_cfg["llm_provider"]),
                applied_stage="classification_and_topics",
            )

        # STAGE E: Final Validation
        if job:
            job.current_stage = "validation"
            job.progress_percent = 92.0
            db.commit()

        validation = validate_timeline(
            duration_seconds=duration_seconds,
            boundaries={
                "intro": boundary_result["intro"],
                "main_content": boundary_result["main_content"],
                "outro": boundary_result["outro"],
            },
            topics=topics,
            media_metadata=media_meta,
        )

        requires_review = (
            boundary_result["requires_manual_review"]
            or not validation["is_valid"]
            or not validation["av_synchronized"]
            or (llm_meta.get("fallback_used", False) and boundary_result["overall_confidence"] < 0.80)
        )
        review_reasons = list(boundary_result.get("review_reasons", []))
        if llm_meta.get("fallback_used") and llm_meta.get("fallback_reason"):
            if llm_meta["fallback_reason"] not in review_reasons:
                review_reasons.append(llm_meta["fallback_reason"])
        if not validation["is_valid"]:
            review_reasons.extend(validation["errors"])
        if not validation["av_synchronized"]:
            review_reasons.extend(validation["warnings"])

        # Persist AI Timestamps
        db.query(Timestamp).filter(Timestamp.video_id == video.id, Timestamp.source == "ai").update({"is_active": False})
        for sec_type in ("intro", "main_content", "outro"):
            sec = boundary_result.get(sec_type)
            if sec:
                db.add(
                    Timestamp(
                        video_id=video.id,
                        section_type=sec_type,
                        start_time=sec["start_time"],
                        end_time=sec["end_time"],
                        duration=sec["duration"],
                        source="ai",
                        is_active=True,
                        confidence=boundary_result["overall_confidence"],
                        evidence=boundary_result["evidence"],
                    )
                )

        # Deactivate ALL previous active AI topics cleanly before inserting fresh subdivisions (prevents duplicate rows!)
        db.query(Topic).filter(Topic.video_id == video.id, Topic.source == "ai", Topic.is_active == True).update(
            {"is_active": False}, synchronize_session=False
        )
        seen_topic_spans = set()
        for t in topics:
            span_key = (round(float(t["start_time"]), 2), round(float(t["end_time"]), 2))
            if span_key in seen_topic_spans:
                continue
            seen_topic_spans.add(span_key)
            db.add(
                Topic(
                    video_id=video.id,
                    topic_number=t["topic_number"],
                    title=t["title"],
                    start_time=t["start_time"],
                    end_time=t["end_time"],
                    duration=t["duration"],
                    description=t.get("description"),
                    source="ai",
                    is_active=True,
                    confidence=t.get("confidence"),
                    evidence=t.get("evidence"),
                )
            )

        intro_sec = boundary_result.get("intro")
        outro_sec = boundary_result.get("outro")
        report = db.query(AnalysisReport).filter(AnalysisReport.video_id == video.id).first()
        if not report:
            report = AnalysisReport(video_id=video.id)
            db.add(report)

        report.intro_start = intro_sec["start_time"] if intro_sec else None
        report.intro_end = intro_sec["end_time"] if intro_sec else None
        report.intro_duration = intro_sec["duration"] if intro_sec else 0.0
        report.main_content_start = main_sec["start_time"]
        report.main_content_end = main_sec["end_time"]
        report.main_content_duration = main_sec["duration"]
        report.outro_start = outro_sec["start_time"] if outro_sec else None
        report.outro_end = outro_sec["end_time"] if outro_sec else None
        report.outro_duration = outro_sec["duration"] if outro_sec else 0.0

        report.effective_intro_start = report.intro_start
        report.effective_intro_end = report.intro_end
        report.effective_intro_duration = report.intro_duration
        report.effective_main_start = report.main_content_start
        report.effective_main_end = report.main_content_end
        report.effective_main_duration = report.main_content_duration
        report.effective_outro_start = report.outro_start
        report.effective_outro_end = report.outro_end
        report.effective_outro_duration = report.outro_duration

        report.overall_confidence = boundary_result["overall_confidence"]
        report.requires_manual_review = requires_review
        report.review_reasons = review_reasons
        report.validation_report = validation
        report.visual_analysis = {
            "scene_count": scene_result["scene_count"],
            "scenes": scene_result["scenes"],
            "frames": [{k: v for k, v in f.items() if k != "image_path"} for f in classified_frames],
        }
        report.ai_evidence = {
            "boundary_evidence": boundary_result["evidence"],
            "section_details": boundary_result.get("section_details", {}),
            "analysis_mode": llm_meta.get("analysis_mode"),
            "fallback_used": llm_meta.get("fallback_used"),
            "feedback_learning_enabled": feedback_enabled,
            "feedback_examples_used": len(retrieved_feedback),
            "feedback_corrections_applied": [
                {
                    "correction_id": ex["correction_id"],
                    "field_name": ex["field_name"],
                    "relevance_score": ex["relevance_score"],
                    "validation_status": ex["validation_status"],
                }
                for ex in retrieved_feedback
            ],
            "model_weights_modified": False,
            "vad_summary": {
                "speech_ratio": vad_result.get("speech_ratio"),
                "silence_count": len(vad_result.get("silence_intervals", [])),
            },
        }
        elapsed = round(time.monotonic() - start_wall, 3)
        report.pipeline_metadata = {
            "transcription_provider": transcript_record.provider,
            "llm_provider": llm_meta.get("analysis_mode"),
            "model_used": llm_meta.get("model_used") or provider_cfg["llm_model"],
            "model_version": params.get("model_version", "qwen3-4b-local-v1"),
            "vision_provider": classified_frames[0].get("visual_provider", "opencv_local") if classified_frames else "opencv_local",
            "feedback_learning_enabled": feedback_enabled,
            "feedback_examples_used": len(retrieved_feedback),
            "model_weights_modified": False,
            "elapsed_seconds": elapsed,
        }

        existing_versions = db.query(TimestampRevisionHistory).filter(TimestampRevisionHistory.video_id == video.id).count()
        db.add(
            TimestampRevisionHistory(
                video_id=video.id,
                version_number=existing_versions + 1,
                actor_type="ai_pipeline",
                actor_name=f"local:{llm_meta.get('analysis_mode')}",
                boundaries_snapshot={
                    "intro": intro_sec,
                    "main_content": main_sec,
                    "outro": outro_sec,
                },
                topics_snapshot=topics,
                reason=f"Local 5-stage analysis ({llm_meta.get('analysis_mode')}; feedback_examples={len(retrieved_feedback)})",
            )
        )

        # Save local JSON report artifact
        section_labels = get_localized_section_labels(detected_lang)
        local_report_payload = {
            "video_uid": video.video_uid,
            "filename": video.filename,
            "detected_language": detected_lang,
            "duration_seconds": duration_seconds,
            "analysis_mode": llm_meta.get("analysis_mode"),
            "fallback_used": llm_meta.get("fallback_used"),
            "feedback_learning_enabled": feedback_enabled,
            "feedback_examples_used": len(retrieved_feedback),
            "model_weights_modified": False,
            "section_labels": section_labels,
            "boundaries": {
                "intro": intro_sec if intro_sec else "Not Present",
                "main_content": main_sec,
                "outro": outro_sec if outro_sec else "Not Present",
            },
            "topics": topics,
            "overall_confidence": report.overall_confidence,
            "requires_manual_review": requires_review,
            "review_reasons": review_reasons,
            "validation": validation,
        }
        (settings.reports_dir / f"{video.video_uid}.json").write_text(
            json.dumps(local_report_payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        video.processing_status = "completed"
        video.requires_review = requires_review
        video.review_status = "requires_review" if requires_review else "not_reviewed"
        video.processed_at = datetime.now(timezone.utc)

        if job:
            job.status = "completed"
            job.current_stage = "completed"
            job.progress_percent = 100.0
            job.processing_time_seconds = elapsed
            job.completed_at = datetime.now(timezone.utc)

        _log(db, video.id, video.video_uid, job.id if job else None, "completed", f"Local pipeline completed in {elapsed}s ({llm_meta.get('analysis_mode')})")
        db.commit()
        db.refresh(report)
        return report

    except Exception as exc:
        db.rollback()
        err_msg = str(exc)
        video.processing_status = "failed"
        video.error_message = err_msg
        if job:
            job.status = "failed"
            job.error_message = err_msg
            job.completed_at = datetime.now(timezone.utc)
        _log(
            db,
            video.id,
            video.video_uid,
            job.id if job else None,
            job.current_stage if job else "pipeline",
            err_msg,
            level="ERROR",
            details={"is_configuration_error": isinstance(exc, ConfigurationRequirementError)},
        )
        db.commit()
        raise
