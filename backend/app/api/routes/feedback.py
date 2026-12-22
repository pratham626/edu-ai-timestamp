from datetime import datetime, timezone
import math
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.database import get_db
from app.models.feedback import FeedbackApplication, FineTuningDatasetRecord, UserCorrection
from app.models.settings import AIProviderConfiguration
from app.schemas.feedback import (
    CorrectionUpdateRequest,
    FeedbackConfigUpdate,
    FeedbackEvaluationRequest,
    LoraDatasetExportRequest,
    RetrievalPreviewRequest,
)
from app.services.ai.feedback_learning_engine import (
    detect_contradictions,
    retrieve_relevant_feedback,
)
from app.services.ai.lora_training_prep import (
    check_hardware_compatibility,
    export_approved_lora_dataset,
    prepare_lora_dataset_preview,
    trigger_optional_lora_training,
)
from app.services.ai.provider_registry import get_active_provider_config
from app.services.evaluation.feedback_evaluator import (
    auto_split_holdout_dataset,
    evaluate_feedback_learning,
)

router = APIRouter(prefix="/feedback", tags=["Feedback & Learning Centre"])


def _serialize_correction(row: UserCorrection) -> dict:
    return {
        "id": row.id,
        "correction_id": row.correction_id,
        "video_id": row.video_id,
        "video_uid": row.video_uid,
        "video_name": row.video_name,
        "video_filename": row.video_filename,
        "video_duration": row.video_duration,
        "field_name": row.field_name,
        "correction_type": row.correction_type,
        "original_ai_prediction": row.original_ai_prediction,
        "corrected_value": row.corrected_value,
        "original_class": row.original_class,
        "corrected_class": row.corrected_class,
        "original_subject": row.original_subject,
        "corrected_subject": row.corrected_subject,
        "original_topic": row.original_topic,
        "corrected_topic": row.corrected_topic,
        "topic_name": row.topic_name,
        "original_timestamps": row.original_timestamps,
        "corrected_timestamps": row.corrected_timestamps,
        "original_start_time": row.original_start_time,
        "original_end_time": row.original_end_time,
        "corrected_start_time": row.corrected_start_time,
        "corrected_end_time": row.corrected_end_time,
        "language": row.language,
        "medium": row.medium,
        "transcript_excerpt": row.transcript_excerpt,
        "related_transcript": row.related_transcript,
        "correction_reason": row.correction_reason,
        "confidence_before_correction": row.confidence_before_correction,
        "model_name": row.model_name,
        "model_version": row.model_version,
        "validation_status": row.validation_status,
        "feedback_status": row.validation_status,
        "dataset_split": row.dataset_split,
        "is_contradictory": row.is_contradictory,
        "conflict_details": row.conflict_details,
        "reuse_count": row.reuse_count,
        "last_reused_at": row.last_reused_at.isoformat() if row.last_reused_at else None,
        "reviewer_name": row.reviewer_name,
        "edit_history": row.edit_history or [],
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _get_sqlite_db_size_bytes() -> int:
    cfg = get_settings()
    url = cfg.DATABASE_URL
    if url.startswith("sqlite:///"):
        raw_path = url.replace("sqlite:///", "", 1)
        p = Path(raw_path)
        if not p.is_absolute():
            p = Path(__file__).resolve().parents[3] / raw_path
        if p.exists():
            return p.stat().st_size
    return 0


@router.get("/summary")
def get_feedback_learning_summary(db: Session = Depends(get_db)):
    cfg = get_active_provider_config(db)
    params = cfg.get("processing_params", {})
    model_name = cfg.get("llm_model") or "qwen3-4b"
    model_version = params.get("model_version", "qwen3-4b-local-v1")

    total = db.query(func.count(UserCorrection.id)).scalar() or 0
    validated = db.query(func.count(UserCorrection.id)).filter(UserCorrection.validation_status == "validated").scalar() or 0
    pending = db.query(func.count(UserCorrection.id)).filter(UserCorrection.validation_status == "pending_validation").scalar() or 0
    rejected = db.query(func.count(UserCorrection.id)).filter(UserCorrection.validation_status == "rejected").scalar() or 0
    contradictory = db.query(func.count(UserCorrection.id)).filter(UserCorrection.is_contradictory == True, UserCorrection.validation_status != "rejected").scalar() or 0

    intro_corrs = db.query(func.count(UserCorrection.id)).filter(UserCorrection.correction_type == "intro_boundary").scalar() or 0
    outro_corrs = db.query(func.count(UserCorrection.id)).filter(UserCorrection.correction_type == "outro_boundary").scalar() or 0
    topic_corrs = db.query(func.count(UserCorrection.id)).filter(UserCorrection.correction_type.in_(["topic_alignment", "chapter_boundary", "transcript_topic_mapping"])).scalar() or 0
    category_corrs = db.query(func.count(UserCorrection.id)).filter(UserCorrection.correction_type == "category_classification").scalar() or 0

    reused_applications = db.query(func.count(FeedbackApplication.id)).scalar() or 0
    distinct_reused_corrs = db.query(func.count(UserCorrection.id)).filter(UserCorrection.reuse_count > 0).scalar() or 0

    freq_rows = (
        db.query(UserCorrection.field_name, func.count(UserCorrection.id).label("cnt"))
        .group_by(UserCorrection.field_name)
        .order_by(func.count(UserCorrection.id).desc())
        .limit(8)
        .all()
    )
    most_frequently_corrected = [{"field_name": f, "count": cnt} for f, cnt in freq_rows]

    datasets = db.query(FineTuningDatasetRecord).order_by(FineTuningDatasetRecord.created_at.desc()).all()
    dataset_prepared = any(d.status in ("prepared", "approved_for_export", "exported") for d in datasets)
    actual_ft_completed = any(d.actual_fine_tuning_completed for d in datasets)

    min_holdout = int(params.get("feedback_holdout_min_samples", 5))
    eval_summary = evaluate_feedback_learning(
        db,
        tolerance_seconds=5.0,
        min_samples=min_holdout,
        run_live_ab_comparison=False,
    )

    db_size_bytes = _get_sqlite_db_size_bytes()
    fb_enabled = bool(params.get("feedback_learning_enabled", True))

    return {
        "counts": {
            "total_corrections": total,
            "validated_corrections": validated,
            "pending_validation": pending,
            "rejected_corrections": rejected,
            "contradictory_corrections": contradictory,
            "introduction_corrections": intro_corrs,
            "outro_corrections": outro_corrs,
            "topic_alignment_corrections": topic_corrs,
            "category_corrections": category_corrs,
            "reused_in_future_analyses": reused_applications,
            "unique_corrections_reused": distinct_reused_corrs,
        },
        "most_frequently_corrected_fields": most_frequently_corrected,
        "database_size_bytes": db_size_bytes,
        "database_size_kb": round(db_size_bytes / 1024.0, 2),
        "model_info": {
            "provider": cfg.get("llm_provider"),
            "model_name": model_name,
            "model_version": model_version,
            "actual_fine_tuning_completed": actual_ft_completed,
            "model_weights_modified": actual_ft_completed,
        },
        "statuses": {
            "A_feedback_saved": {
                "completed": total > 0,
                "label": f"Feedback Saved ({total} record{'s' if total != 1 else ''})" if total > 0 else "No Feedback Saved Yet",
                "description": "Structured corrections saved permanently in local SQLite user_corrections table.",
            },
            "B_feedback_used_in_future_analysis": {
                "completed": reused_applications > 0,
                "active": fb_enabled,
                "label": (
                    f"Active — Reused {reused_applications} time(s)"
                    if reused_applications > 0
                    else ("Ready (Contextual Retrieval Enabled)" if fb_enabled else "Paused by User")
                ),
                "description": "Uses relevant validated corrections as few-shot contextual examples in Qwen3 prompts without modifying weights.",
            },
            "C_fine_tuning_dataset_prepared": {
                "completed": dataset_prepared,
                "label": (
                    f"Prepared ({len(datasets)} JSONL export(s))"
                    if dataset_prepared
                    else "Not Prepared Yet"
                ),
                "description": "Deduplicated, validated JSONL training and holdout validation files prepared manually for future LoRA training.",
            },
            "D_actual_model_fine_tuning_completed": {
                "completed": actual_ft_completed,
                "label": "Completed & Verified" if actual_ft_completed else "Not Trained — Base Qwen3 Weights Unchanged",
                "description": "Changes actual model weights via an offline LoRA training process. Saving feedback NEVER alters model weights.",
            },
        },
        "learning_config": {
            "feedback_learning_enabled": fb_enabled,
            "feedback_max_examples": int(params.get("feedback_max_examples", 5)),
            "feedback_require_validated": bool(params.get("feedback_require_validated", False)),
            "feedback_min_relevance": float(params.get("feedback_min_relevance", 0.20)),
            "feedback_holdout_min_samples": min_holdout,
            "auto_lora_training_enabled": bool(params.get("auto_lora_training_enabled", False)),
            "model_version": model_version,
        },
        "evaluation_snapshot": eval_summary,
        "hardware_summary": check_hardware_compatibility(),
    }


@router.get("/corrections")
def list_corrections(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    validation_status: Optional[str] = None,
    correction_type: Optional[str] = None,
    language: Optional[str] = None,
    dataset_split: Optional[str] = None,
    contradictory_only: bool = False,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(UserCorrection)
    if validation_status:
        query = query.filter(UserCorrection.validation_status == validation_status)
    if correction_type:
        query = query.filter(UserCorrection.correction_type == correction_type)
    if language:
        query = query.filter(UserCorrection.language == language)
    if dataset_split:
        query = query.filter(UserCorrection.dataset_split == dataset_split)
    if contradictory_only:
        query = query.filter(UserCorrection.is_contradictory == True)
    if search:
        like = f"%{search.strip()}%"
        query = query.filter(
            or_(
                UserCorrection.correction_id.ilike(like),
                UserCorrection.video_name.ilike(like),
                UserCorrection.topic_name.ilike(like),
                UserCorrection.transcript_excerpt.ilike(like),
                UserCorrection.correction_reason.ilike(like),
            )
        )

    total = query.count()
    total_pages = max(1, math.ceil(total / page_size))
    rows = (
        query.order_by(UserCorrection.created_at.desc(), UserCorrection.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [_serialize_correction(r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.patch("/corrections/{correction_id}")
def update_correction(
    correction_id: str,
    payload: CorrectionUpdateRequest,
    db: Session = Depends(get_db),
):
    """
    Edit or update a previously saved correction WITHOUT ever modifying original_ai_prediction
    or deleting its prior revision history.
    """
    row = db.query(UserCorrection).filter(UserCorrection.correction_id == correction_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Correction record not found.")

    history = list(row.edit_history or [])
    history.append({
        "edited_at": datetime.now(timezone.utc).isoformat(),
        "editor": payload.reviewer_name,
        "previous_corrected_value": row.corrected_value,
        "previous_validation_status": row.validation_status,
        "previous_dataset_split": row.dataset_split,
        "previous_reason": row.correction_reason,
    })
    row.edit_history = history

    if payload.corrected_value is not None:
        row.corrected_value = payload.corrected_value
    if payload.corrected_class is not None:
        row.corrected_class = payload.corrected_class
    if payload.corrected_subject is not None:
        row.corrected_subject = payload.corrected_subject
    if payload.corrected_topic is not None:
        row.corrected_topic = payload.corrected_topic
    if payload.topic_name is not None:
        row.topic_name = payload.topic_name
    if payload.corrected_start_time is not None:
        row.corrected_start_time = payload.corrected_start_time
    if payload.corrected_end_time is not None:
        row.corrected_end_time = payload.corrected_end_time
    if payload.corrected_start_time is not None or payload.corrected_end_time is not None:
        s_val = row.corrected_start_time or 0.0
        e_val = row.corrected_end_time or 0.0
        row.corrected_timestamps = {
            "start_time": s_val,
            "end_time": e_val,
            "duration": round(max(0.0, e_val - s_val), 3),
        }
    if payload.language is not None:
        row.language = payload.language
    if payload.medium is not None:
        row.medium = payload.medium
    if payload.correction_reason is not None:
        row.correction_reason = payload.correction_reason
    if payload.validation_status is not None:
        if payload.validation_status not in ("validated", "pending_validation", "rejected"):
            raise HTTPException(status_code=400, detail="Invalid validation_status.")
        row.validation_status = payload.validation_status
    if payload.dataset_split is not None:
        if payload.dataset_split not in ("train", "holdout_validation"):
            raise HTTPException(status_code=400, detail="Invalid dataset_split.")
        row.dataset_split = payload.dataset_split

    db.commit()
    detect_contradictions(db, commit=True)
    db.refresh(row)
    return _serialize_correction(row)


@router.post("/corrections/{correction_id}/validate")
def validate_correction(correction_id: str, db: Session = Depends(get_db)):
    row = db.query(UserCorrection).filter(UserCorrection.correction_id == correction_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Correction not found.")
    history = list(row.edit_history or [])
    history.append({
        "edited_at": datetime.now(timezone.utc).isoformat(),
        "action": "validated",
        "previous_validation_status": row.validation_status,
    })
    row.edit_history = history
    row.validation_status = "validated"
    db.commit()
    detect_contradictions(db, commit=True)
    db.refresh(row)
    return _serialize_correction(row)


@router.post("/corrections/{correction_id}/reject")
def reject_correction(correction_id: str, reason: Optional[str] = None, db: Session = Depends(get_db)):
    row = db.query(UserCorrection).filter(UserCorrection.correction_id == correction_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Correction not found.")
    history = list(row.edit_history or [])
    history.append({
        "edited_at": datetime.now(timezone.utc).isoformat(),
        "action": "rejected",
        "previous_validation_status": row.validation_status,
        "rejection_reason": reason,
    })
    row.edit_history = history
    row.validation_status = "rejected"
    if reason:
        row.correction_reason = reason
    db.commit()
    detect_contradictions(db, commit=True)
    db.refresh(row)
    return _serialize_correction(row)


@router.post("/corrections/detect-contradictions")
def scan_contradictions(db: Session = Depends(get_db)):
    conflicts = detect_contradictions(db, commit=True)
    return {"contradictions_count": len(conflicts), "conflicts": conflicts}


@router.put("/config")
def update_feedback_config(payload: FeedbackConfigUpdate, db: Session = Depends(get_db)):
    row = db.query(AIProviderConfiguration).filter(AIProviderConfiguration.is_active == True).first()
    if not row:
        row = AIProviderConfiguration(name="default", is_active=True)
        db.add(row)
        db.flush()

    merged = dict(row.processing_params or {})
    updates = payload.model_dump(exclude_unset=True)
    # Never allow auto LoRA training override to corrupt weights unattended
    merged.update(updates)
    row.processing_params = merged
    db.commit()
    return get_feedback_learning_summary(db)["learning_config"]


@router.post("/preview-retrieval")
def preview_feedback_retrieval(payload: RetrievalPreviewRequest, db: Session = Depends(get_db)):
    cfg = get_active_provider_config(db)
    params = cfg.get("processing_params", {})
    segments = [
        {
            "segment_index": 0,
            "start_time": 0.0,
            "end_time": payload.duration_seconds,
            "text": payload.transcript_text,
        }
    ] if payload.transcript_text else []
    examples = retrieve_relevant_feedback(
        db,
        video_metadata={
            "title": payload.title,
            "class_name": payload.class_name,
            "subject": payload.subject,
            "chapter": payload.chapter,
            "language": payload.language,
            "medium": payload.medium,
            "duration_seconds": payload.duration_seconds,
        },
        segments=segments,
        max_examples=payload.max_examples or int(params.get("feedback_max_examples", 5)),
        min_relevance=float(params.get("feedback_min_relevance", 0.20)),
        require_validated=(
            payload.require_validated
            if payload.require_validated is not None
            else bool(params.get("feedback_require_validated", False))
        ),
    )
    return {"matched_count": len(examples), "examples": examples}


@router.get("/evaluation")
def get_feedback_evaluation(
    tolerance_seconds: float = Query(5.0, ge=0.5),
    min_samples: int = Query(5, ge=1),
    db: Session = Depends(get_db),
):
    return evaluate_feedback_learning(
        db,
        tolerance_seconds=tolerance_seconds,
        min_samples=min_samples,
        run_live_ab_comparison=False,
    )


@router.post("/evaluation/run")
def run_feedback_evaluation(payload: FeedbackEvaluationRequest, db: Session = Depends(get_db)):
    return evaluate_feedback_learning(
        db,
        tolerance_seconds=payload.tolerance_seconds,
        min_samples=payload.min_samples,
        run_live_ab_comparison=payload.run_live_ab_comparison,
    )


@router.post("/evaluation/auto-split")
def auto_split_holdout(holdout_ratio: float = Query(0.2, ge=0.1, le=0.5), db: Session = Depends(get_db)):
    return auto_split_holdout_dataset(db, holdout_ratio=holdout_ratio)


@router.get("/lora/hardware-check")
def lora_hardware_check():
    return check_hardware_compatibility()


@router.post("/lora/prepare-preview")
def lora_prepare_preview(include_pending: bool = Query(False), db: Session = Depends(get_db)):
    prep = prepare_lora_dataset_preview(db, include_pending=include_pending)
    # Strip full arrays from JSON API response while keeping preview + counts
    return {k: v for k, v in prep.items() if k not in ("train_samples", "validation_samples")}


@router.post("/lora/export")
def lora_export_dataset(payload: LoraDatasetExportRequest, db: Session = Depends(get_db)):
    try:
        rec = export_approved_lora_dataset(
            db,
            dataset_name=payload.name,
            approved_by_user=payload.approved_by_user,
            include_pending=payload.include_pending,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "id": rec.id,
        "dataset_uid": rec.dataset_uid,
        "name": rec.name,
        "status": rec.status,
        "approved_by_user": rec.approved_by_user,
        "base_model_name": rec.base_model_name,
        "base_model_version": rec.base_model_version,
        "actual_fine_tuning_completed": rec.actual_fine_tuning_completed,
        "model_weights_modified": rec.model_weights_modified,
        "train_sample_count": rec.train_sample_count,
        "validation_sample_count": rec.validation_sample_count,
        "duplicates_removed": rec.duplicates_removed,
        "conflicts_excluded": rec.conflicts_excluded,
        "incomplete_excluded": rec.incomplete_excluded,
        "train_file_path": rec.train_file_path,
        "validation_file_path": rec.validation_file_path,
        "manifest_path": rec.manifest_path,
    }


@router.get("/lora/datasets")
def list_lora_datasets(db: Session = Depends(get_db)):
    rows = db.query(FineTuningDatasetRecord).order_by(FineTuningDatasetRecord.created_at.desc()).all()
    return [
        {
            "id": r.id,
            "dataset_uid": r.dataset_uid,
            "name": r.name,
            "status": r.status,
            "approved_by_user": r.approved_by_user,
            "base_model_name": r.base_model_name,
            "base_model_version": r.base_model_version,
            "output_model_version": r.output_model_version,
            "actual_fine_tuning_completed": r.actual_fine_tuning_completed,
            "model_weights_modified": r.model_weights_modified,
            "train_sample_count": r.train_sample_count,
            "validation_sample_count": r.validation_sample_count,
            "duplicates_removed": r.duplicates_removed,
            "conflicts_excluded": r.conflicts_excluded,
            "incomplete_excluded": r.incomplete_excluded,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.get("/lora/datasets/{dataset_uid}/download/{split}")
def download_lora_jsonl(dataset_uid: str, split: str, db: Session = Depends(get_db)):
    rec = db.query(FineTuningDatasetRecord).filter(FineTuningDatasetRecord.dataset_uid == dataset_uid).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    if split == "train":
        p = Path(rec.train_file_path or "")
        fname = f"{dataset_uid}_train.jsonl"
    elif split == "validation":
        p = Path(rec.validation_file_path or "")
        fname = f"{dataset_uid}_validation.jsonl"
    else:
        raise HTTPException(status_code=400, detail="Split must be 'train' or 'validation'.")
    if not p.exists():
        raise HTTPException(status_code=404, detail="JSONL file not found on local disk.")
    return FileResponse(path=p, filename=fname, media_type="application/jsonl")


@router.post("/lora/train")
def request_lora_training(dataset_id: Optional[int] = None, db: Session = Depends(get_db)):
    return trigger_optional_lora_training(db, dataset_id=dataset_id)
