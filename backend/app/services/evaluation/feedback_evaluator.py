from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session, joinedload
from app.models import (
    AnalysisReport,
    FeedbackApplication,
    TimestampRevisionHistory,
    Topic,
    TranscriptSegment,
    UserCorrection,
    Video,
)
from app.services.ai.feedback_learning_engine import (
    normalize_class_name,
    normalize_language,
    normalize_text,
    retrieve_relevant_feedback,
)
from app.services.ai.llm_classifier import classify_transcript_segments, generate_topics_from_segments
from app.services.ai.provider_registry import get_active_provider_config
from app.services.pipeline.boundary_detector import detect_boundaries


def _safe_pct(hits: int, total: int) -> Optional[float]:
    if total <= 0:
        return None
    return round((hits / total) * 100.0, 2)


def _prf1(tp: int, fp: int, fn: int) -> Dict[str, Optional[float]]:
    if tp + fp + fn == 0:
        return {"precision": None, "recall": None, "f1": None}
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    return {
        "precision": round(prec * 100.0, 2),
        "recall": round(rec * 100.0, 2),
        "f1": round(f1 * 100.0, 2),
    }


def _boundary_abs_error(
    pred_s: Optional[float],
    pred_e: Optional[float],
    gt_s: Optional[float],
    gt_e: Optional[float],
) -> Optional[float]:
    if gt_s is None and pred_s is None:
        return 0.0
    if gt_s is None and pred_s is not None:
        return abs(float(pred_e or 0.0) - float(pred_s))
    if gt_s is not None and pred_s is None:
        return abs(float(gt_e or 0.0) - float(gt_s))
    return (abs(float(pred_s) - float(gt_s)) + abs(float(pred_e or 0.0) - float(gt_e or 0.0))) / 2.0


def _topic_match_ratio(pred_topics: List[Dict[str, Any]], gt_topics: List[Dict[str, Any]], tolerance: float) -> Tuple[int, int]:
    if not gt_topics:
        return 0, 0
    hits = 0
    for gt in gt_topics:
        gt_s = float(gt["start_time"])
        gt_e = float(gt["end_time"])
        gt_title = normalize_text(gt.get("title"))
        for pt in pred_topics:
            pt_s = float(pt["start_time"])
            pt_e = float(pt["end_time"])
            inter = max(0.0, min(pt_e, gt_e) - max(pt_s, gt_s))
            union = max(pt_e, gt_e) - min(pt_s, gt_s)
            iou = inter / union if union > 0 else 0.0
            within_tol = abs(pt_s - gt_s) <= tolerance and abs(pt_e - gt_e) <= tolerance
            title_sim = gt_title and normalize_text(pt.get("title")) and (gt_title in normalize_text(pt.get("title")) or normalize_text(pt.get("title")) in gt_title)
            if iou >= 0.65 or within_tol or (iou >= 0.45 and title_sim):
                hits += 1
                break
    return hits, len(gt_topics)


def auto_split_holdout_dataset(db: Session, holdout_ratio: float = 0.2) -> Dict[str, int]:
    """
    Deterministically partition distinct corrected videos into 'train' and 'holdout_validation'
    without any overlap so holdout accuracy tests remain free of training data leakage.
    """
    rows = (
        db.query(UserCorrection)
        .filter(UserCorrection.validation_status == "validated")
        .order_by(UserCorrection.video_id.asc(), UserCorrection.id.asc())
        .all()
    )
    video_ids = sorted({r.video_id for r in rows})
    if len(video_ids) < 2:
        return {"train_videos": len(video_ids), "holdout_videos": 0, "updated_rows": 0}

    holdout_count = max(1, int(round(len(video_ids) * holdout_ratio)))
    # Deterministically take evenly spaced videos for holdout
    step = max(1, len(video_ids) // holdout_count)
    holdout_vids = set(video_ids[step - 1 :: step][:holdout_count])

    updated = 0
    for r in rows:
        target_split = "holdout_validation" if r.video_id in holdout_vids else "train"
        if r.dataset_split != target_split:
            r.dataset_split = target_split
            updated += 1
    db.commit()
    return {
        "train_videos": len(video_ids) - len(holdout_vids),
        "holdout_videos": len(holdout_vids),
        "updated_rows": updated,
    }


def _evaluate_prediction_set(
    records: List[Dict[str, Any]],
    pred_key: str,
    tolerance_seconds: float,
) -> Dict[str, Any]:
    intro_errs: List[float] = []
    outro_errs: List[float] = []
    boundary_hits = 0
    boundary_total = 0

    class_hits = 0
    class_total = 0
    subject_hits = 0
    subject_total = 0
    lang_hits = 0
    lang_total = 0
    medium_hits = 0
    medium_total = 0
    topic_hits = 0
    topic_total = 0

    # Category & section presence precision/recall/F1
    tp = fp = fn = 0
    intro_det_hits = 0
    outro_det_hits = 0
    sec_det_total = 0

    for item in records:
        gt = item["ground_truth"]
        pred = item.get(pred_key)
        if not pred:
            continue

        # Intro & outro detection + error
        sec_det_total += 1
        gt_has_intro = gt.get("intro_end") is not None and (gt.get("intro_end", 0) > gt.get("intro_start", 0))
        pred_has_intro = pred.get("intro_end") is not None and ((pred.get("intro_end") or 0) > (pred.get("intro_start") or 0))
        if gt_has_intro == pred_has_intro:
            intro_det_hits += 1
        if pred_has_intro and gt_has_intro:
            tp += 1
        elif pred_has_intro and not gt_has_intro:
            fp += 1
        elif not pred_has_intro and gt_has_intro:
            fn += 1

        gt_has_outro = gt.get("outro_end") is not None and ((gt.get("outro_end") or 0) > (gt.get("outro_start") or 0))
        pred_has_outro = pred.get("outro_end") is not None and ((pred.get("outro_end") or 0) > (pred.get("outro_start") or 0))
        if gt_has_outro == pred_has_outro:
            outro_det_hits += 1
        if pred_has_outro and gt_has_outro:
            tp += 1
        elif pred_has_outro and not gt_has_outro:
            fp += 1
        elif not pred_has_outro and gt_has_outro:
            fn += 1

        i_err = _boundary_abs_error(pred.get("intro_start"), pred.get("intro_end"), gt.get("intro_start"), gt.get("intro_end"))
        o_err = _boundary_abs_error(pred.get("outro_start"), pred.get("outro_end"), gt.get("outro_start"), gt.get("outro_end"))
        if i_err is not None:
            intro_errs.append(i_err)
            boundary_total += 1
            if i_err <= tolerance_seconds:
                boundary_hits += 1
        if o_err is not None:
            outro_errs.append(o_err)
            boundary_total += 1
            if o_err <= tolerance_seconds:
                boundary_hits += 1

        # Category segment classification P/R/F1 if available
        for gt_cat_idx, gt_lbl in gt.get("segment_labels", {}).items():
            pred_lbl = pred.get("segment_labels", {}).get(gt_cat_idx)
            if pred_lbl == gt_lbl:
                tp += 1
            else:
                fp += 1
                fn += 1

        if gt.get("class_name"):
            class_total += 1
            if normalize_class_name(pred.get("class_name")) == normalize_class_name(gt.get("class_name")):
                class_hits += 1

        if gt.get("subject"):
            subject_total += 1
            if normalize_text(pred.get("subject")) == normalize_text(gt.get("subject")):
                subject_hits += 1

        if gt.get("language"):
            lang_total += 1
            if normalize_language(pred.get("language")) == normalize_language(gt.get("language")):
                lang_hits += 1

        if gt.get("medium"):
            medium_total += 1
            if normalize_text(pred.get("medium")) == normalize_text(gt.get("medium")):
                medium_hits += 1

        t_hits, t_tot = _topic_match_ratio(pred.get("topics", []), gt.get("topics", []), tolerance_seconds)
        topic_hits += t_hits
        topic_total += t_tot

    prf = _prf1(tp, fp, fn)
    return {
        "class_classification_accuracy": _safe_pct(class_hits, class_total),
        "subject_classification_accuracy": _safe_pct(subject_hits, subject_total),
        "topic_classification_accuracy": _safe_pct(topic_hits, topic_total),
        "language_accuracy": _safe_pct(lang_hits, lang_total),
        "medium_accuracy": _safe_pct(medium_hits, medium_total),
        "timestamp_boundary_accuracy": _safe_pct(boundary_hits, boundary_total),
        "intro_detection_accuracy": _safe_pct(intro_det_hits, sec_det_total),
        "outro_detection_accuracy": _safe_pct(outro_det_hits, sec_det_total),
        "mean_intro_boundary_error_sec": round(sum(intro_errs) / len(intro_errs), 3) if intro_errs else None,
        "mean_outro_boundary_error_sec": round(sum(outro_errs) / len(outro_errs), 3) if outro_errs else None,
        "precision": prf["precision"],
        "recall": prf["recall"],
        "f1_score": prf["f1"],
        "samples_counted": len(records),
    }


def evaluate_feedback_learning(
    db: Session,
    *,
    tolerance_seconds: float = 5.0,
    min_samples: int = 5,
    run_live_ab_comparison: bool = False,
) -> Dict[str, Any]:
    """
    Compare Original AI predictions vs Manually Corrected Ground Truth vs Predictions With Feedback.
    Strictly evaluates ONLY on 'holdout_validation' records, verifying that zero evaluated videos
    leaked their own correction into prompt retrieval.
    Returns 'Not enough data' display status whenever holdout sample size < min_samples.
    """
    holdout_corrections = (
        db.query(UserCorrection)
        .filter(
            UserCorrection.dataset_split == "holdout_validation",
            UserCorrection.validation_status != "rejected",
        )
        .all()
    )
    train_count = (
        db.query(UserCorrection)
        .filter(UserCorrection.dataset_split == "train", UserCorrection.validation_status != "rejected")
        .count()
    )

    holdout_vids = sorted({c.video_id for c in holdout_corrections})
    if not holdout_vids:
        return {
            "status": "Not enough data",
            "sufficient_data": False,
            "min_samples_required": min_samples,
            "holdout_sample_count": 0,
            "train_feedback_count": train_count,
            "leakage_free": True,
            "leakage_warnings": [],
            "original_ai_metrics": None,
            "after_feedback_metrics": None,
            "improvement_delta": {},
            "display_message": f"Not enough data: 0 holdout validation examples (need at least {min_samples}).",
        }

    videos = (
        db.query(Video)
        .options(
            joinedload(Video.analysis_report),
            joinedload(Video.topics),
            joinedload(Video.transcript),
        )
        .filter(Video.id.in_(holdout_vids))
        .all()
    )
    corr_by_video: Dict[int, List[UserCorrection]] = {}
    for c in holdout_corrections:
        corr_by_video.setdefault(c.video_id, []).append(c)

    cfg = get_active_provider_config(db)
    leakage_warnings: List[str] = []
    comparison_records: List[Dict[str, Any]] = []

    for v in videos:
        rep = v.analysis_report
        v_corrs = corr_by_video.get(v.id, [])
        if not rep:
            continue

        # Check leakage: ensure no holdout correction or same-video correction was used to produce this video's prediction
        apps = db.query(FeedbackApplication).filter(FeedbackApplication.video_id == v.id).all()
        app_corr_ids = {a.correction_id for a in apps}
        own_corr_ids = {c.correction_id for c in v_corrs}
        if app_corr_ids & own_corr_ids:
            leakage_warnings.append(
                f"Video {v.video_uid} prediction used its own correction {sorted(app_corr_ids & own_corr_ids)} — excluded from holdout accuracy."
            )
            continue

        # Build Ground Truth from validated holdout corrections + active video effective baseline
        gt = {
            "intro_start": rep.effective_intro_start,
            "intro_end": rep.effective_intro_end,
            "outro_start": rep.effective_outro_start,
            "outro_end": rep.effective_outro_end,
            "class_name": v.class_name,
            "subject": v.subject,
            "language": v.language,
            "medium": v.medium,
            "topics": [
                {"title": t.title, "start_time": t.start_time, "end_time": t.end_time}
                for t in sorted([x for x in v.topics if x.is_active], key=lambda k: k.topic_number)
            ],
            "segment_labels": {},
        }
        # Override GT and Original with explicit holdout correction snapshots if recorded
        orig_class = v.class_name
        orig_subject = v.subject
        orig_language = v.language
        orig_medium = v.medium
        orig_seg_labels: Dict[int, str] = {}
        gt_seg_labels: Dict[int, str] = {}

        for c in v_corrs:
            if c.field_name == "intro_timestamps" and c.corrected_timestamps:
                gt["intro_start"] = c.corrected_timestamps.get("start_time")
                gt["intro_end"] = c.corrected_timestamps.get("end_time")
            elif c.field_name == "outro_timestamps" and c.corrected_timestamps:
                gt["outro_start"] = c.corrected_timestamps.get("start_time")
                gt["outro_end"] = c.corrected_timestamps.get("end_time")
            elif c.field_name == "class_name":
                orig_class = c.original_ai_prediction if isinstance(c.original_ai_prediction, str) else c.original_class
                gt["class_name"] = c.corrected_value if isinstance(c.corrected_value, str) else c.corrected_class
            elif c.field_name == "subject":
                orig_subject = c.original_ai_prediction if isinstance(c.original_ai_prediction, str) else c.original_subject
                gt["subject"] = c.corrected_value if isinstance(c.corrected_value, str) else c.corrected_subject
            elif c.field_name == "language":
                orig_language = c.original_ai_prediction if isinstance(c.original_ai_prediction, str) else orig_language
                gt["language"] = c.corrected_value if isinstance(c.corrected_value, str) else gt["language"]
            elif c.field_name == "medium":
                orig_medium = c.original_ai_prediction if isinstance(c.original_ai_prediction, str) else orig_medium
                gt["medium"] = c.corrected_value if isinstance(c.corrected_value, str) else gt["medium"]
            elif c.field_name == "category_classification" and isinstance(c.original_ai_prediction, dict):
                s_idx = int(c.original_ai_prediction.get("segment_index", 0))
                orig_seg_labels[s_idx] = str(c.original_ai_prediction.get("label", ""))
                if isinstance(c.corrected_value, dict):
                    gt_seg_labels[s_idx] = str(c.corrected_value.get("label", ""))

        gt["segment_labels"] = gt_seg_labels

        # Baseline v1 (before feedback) from TimestampRevisionHistory or AnalysisReport baseline
        first_ai_rev = (
            db.query(TimestampRevisionHistory)
            .filter(TimestampRevisionHistory.video_id == v.id, TimestampRevisionHistory.actor_type == "ai_pipeline")
            .order_by(TimestampRevisionHistory.version_number.asc())
            .first()
        )
        b_snap = first_ai_rev.boundaries_snapshot if first_ai_rev else {}
        t_snap = first_ai_rev.topics_snapshot if first_ai_rev else []
        ai_intro = b_snap.get("intro") or {}
        ai_outro = b_snap.get("outro") or {}
        ai_topics_rows = sorted([x for x in v.topics if x.source == "ai"], key=lambda k: k.topic_number)

        original_pred = {
            "intro_start": ai_intro.get("start_time", rep.intro_start),
            "intro_end": ai_intro.get("end_time", rep.intro_end),
            "outro_start": ai_outro.get("start_time", rep.outro_start),
            "outro_end": ai_outro.get("end_time", rep.outro_end),
            "class_name": orig_class,
            "subject": orig_subject,
            "language": orig_language,
            "medium": orig_medium,
            "topics": t_snap or [{"title": t.title, "start_time": t.start_time, "end_time": t.end_time} for t in ai_topics_rows],
            "segment_labels": orig_seg_labels,
        }

        # Prediction after feedback learning
        after_pred: Optional[Dict[str, Any]] = None
        fb_used_count = int((rep.ai_evidence or {}).get("feedback_examples_used", 0))
        if fb_used_count > 0:
            after_pred = {
                "intro_start": rep.intro_start,
                "intro_end": rep.intro_end,
                "outro_start": rep.outro_start,
                "outro_end": rep.outro_end,
                "class_name": orig_class,
                "subject": orig_subject,
                "language": v.language,
                "medium": v.medium,
                "topics": [{"title": t.title, "start_time": t.start_time, "end_time": t.end_time} for t in ai_topics_rows],
                "segment_labels": {
                    s.segment_index: s.classification_label
                    for s in (v.transcript.segments if v.transcript else [])
                },
            }
        elif run_live_ab_comparison and v.transcript and v.transcript.segments:
            segs = [
                {
                    "segment_index": s.segment_index,
                    "start_time": s.start_time,
                    "end_time": s.end_time,
                    "text": s.text,
                }
                for s in v.transcript.segments
            ]
            vmeta = {
                "title": v.title,
                "class_name": orig_class,
                "subject": orig_subject,
                "chapter": v.chapter,
                "language": v.language,
                "medium": v.medium,
                "detected_language": v.transcript.detected_language or v.language,
                "duration_seconds": v.duration_seconds or 60.0,
            }
            train_fb = retrieve_relevant_feedback(
                db,
                video_metadata=vmeta,
                segments=segs,
                exclude_video_id=v.id,
                max_examples=int(cfg.get("processing_params", {}).get("feedback_max_examples", 5)),
                allowed_splits=("train",),
            )
            cls_segs, _ = classify_transcript_segments(
                segments=segs,
                video_metadata=vmeta,
                provider=cfg["llm_provider"],
                model_name=cfg["llm_model"],
                priority_chain=cfg["local_provider_priority"],
                lm_studio_base_url=cfg["lm_studio_base_url"],
                llama_cpp_model=cfg["llama_cpp_model"],
                llama_cpp_base_url=cfg["llama_cpp_base_url"],
                llama_cpp_model_path=cfg["llama_cpp_model_path"],
                feedback_examples=train_fb,
            )
            b_res = detect_boundaries(
                duration_seconds=float(v.duration_seconds or (segs[-1]["end_time"] if segs else 10.0)),
                classified_segments=cls_segs,
                vad_result={"silence_intervals": v.transcript.vad_silence_intervals or []},
                scene_result={"scenes": (rep.visual_analysis or {}).get("scenes", [])},
                classified_frames=(rep.visual_analysis or {}).get("frames", []),
            )
            m_sec = b_res["main_content"]
            main_segs = [s for s in cls_segs if s["end_time"] > m_sec["start_time"] and s["start_time"] < m_sec["end_time"]]
            gen_topics = generate_topics_from_segments(
                main_segments=main_segs,
                main_start=m_sec["start_time"],
                main_end=m_sec["end_time"],
                video_metadata=vmeta,
                provider=cfg["llm_provider"],
                model_name=cfg["llm_model"],
                priority_chain=cfg["local_provider_priority"],
                lm_studio_base_url=cfg["lm_studio_base_url"],
                llama_cpp_model=cfg["llama_cpp_model"],
                llama_cpp_base_url=cfg["llama_cpp_base_url"],
                llama_cpp_model_path=cfg["llama_cpp_model_path"],
                feedback_examples=train_fb,
            )
            after_pred = {
                "intro_start": b_res["intro"]["start_time"] if b_res["intro"] else None,
                "intro_end": b_res["intro"]["end_time"] if b_res["intro"] else None,
                "outro_start": b_res["outro"]["start_time"] if b_res["outro"] else None,
                "outro_end": b_res["outro"]["end_time"] if b_res["outro"] else None,
                "class_name": orig_class,
                "subject": orig_subject,
                "language": v.language,
                "medium": v.medium,
                "topics": gen_topics,
                "segment_labels": {s["segment_index"]: s.get("classification_label") for s in cls_segs},
            }

        comparison_records.append({
            "video_id": v.id,
            "video_uid": v.video_uid,
            "ground_truth": gt,
            "original_ai": original_pred,
            "after_feedback": after_pred,
        })

    holdout_n = len(comparison_records)
    sufficient = holdout_n >= min_samples

    orig_metrics = _evaluate_prediction_set(comparison_records, "original_ai", tolerance_seconds) if comparison_records else None
    with_fb_records = [r for r in comparison_records if r.get("after_feedback") is not None]
    after_metrics = _evaluate_prediction_set(with_fb_records, "after_feedback", tolerance_seconds) if with_fb_records else None

    delta: Dict[str, Optional[float]] = {}
    if orig_metrics and after_metrics:
        for k in (
            "timestamp_boundary_accuracy",
            "topic_classification_accuracy",
            "intro_detection_accuracy",
            "outro_detection_accuracy",
            "f1_score",
        ):
            v1 = orig_metrics.get(k)
            v2 = after_metrics.get(k)
            if v1 is not None and v2 is not None:
                delta[k] = round(v2 - v1, 2)
        for err_k in ("mean_intro_boundary_error_sec", "mean_outro_boundary_error_sec"):
            v1 = orig_metrics.get(err_k)
            v2 = after_metrics.get(err_k)
            if v1 is not None and v2 is not None:
                delta[f"{err_k}_reduction"] = round(v1 - v2, 3)

    status_str = "Evaluated" if sufficient else "Not enough data"
    msg = (
        f"Evaluated on {holdout_n} isolated holdout video(s) against {train_count} training feedback record(s)."
        if sufficient
        else f"Not enough data: {holdout_n} holdout video(s) available (minimum {min_samples} required for reliable accuracy metrics)."
    )

    return {
        "status": status_str,
        "sufficient_data": sufficient,
        "min_samples_required": min_samples,
        "holdout_sample_count": holdout_n,
        "post_feedback_sample_count": len(with_fb_records),
        "train_feedback_count": train_count,
        "leakage_free": len(leakage_warnings) == 0,
        "leakage_warnings": leakage_warnings,
        "original_ai_metrics": orig_metrics,
        "after_feedback_metrics": after_metrics,
        "improvement_delta": delta,
        "display_message": msg,
    }
