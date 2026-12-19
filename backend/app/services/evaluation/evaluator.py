from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session, joinedload
from app.models import Video
from app.schemas.evaluation import GroundTruthVideoItem


def _interval_iou(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    inter = max(0.0, min(a_end, b_end) - max(a_start, b_start))
    union = max(a_end, b_end) - min(a_start, b_start)
    return inter / union if union > 0 else 0.0


def _boundary_error(pred_start: Optional[float], pred_end: Optional[float], gt_start: Optional[float], gt_end: Optional[float]) -> Optional[float]:
    if gt_start is None and pred_start is None:
        return 0.0
    if gt_start is None and pred_start is not None:
        return abs((pred_end or 0.0) - pred_start)
    if gt_start is not None and pred_start is None:
        return abs((gt_end or 0.0) - gt_start)
    return (abs(pred_start - gt_start) + abs((pred_end or 0.0) - (gt_end or 0.0))) / 2.0


def evaluate_predictions(
    db: Session,
    ground_truth: List[GroundTruthVideoItem],
    tolerance_seconds: float = 5.0,
    use_database_predictions: bool = True,
    predictions: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Phase 12: Evaluate AI-generated boundaries and topic timestamps against
    manually verified ground truth across diverse durations, subjects, and languages.
    """
    pred_map: Dict[str, Dict[str, Any]] = {}
    if predictions:
        for p in predictions:
            key = p.get("video_uid") or p.get("external_id") or p.get("filename")
            if key:
                pred_map[key] = p
    elif use_database_predictions:
        videos = db.query(Video).options(joinedload(Video.analysis_report), joinedload(Video.topics)).all()
        for v in videos:
            if not v.analysis_report:
                continue
            rep = v.analysis_report
            entry = {
                "intro_start": rep.intro_start,
                "intro_end": rep.intro_end,
                "main_content_start": rep.main_content_start,
                "main_content_end": rep.main_content_end,
                "outro_start": rep.outro_start,
                "outro_end": rep.outro_end,
                "requires_manual_review": rep.requires_manual_review,
                "topics": [
                    {"title": t.title, "start_time": t.start_time, "end_time": t.end_time}
                    for t in sorted([x for x in v.topics if x.is_active], key=lambda k: k.topic_number)
                ],
            }
            for k in (v.video_uid, v.external_id, v.filename):
                if k:
                    pred_map[k] = entry

    intro_errors: List[float] = []
    main_errors: List[float] = []
    outro_errors: List[float] = []
    topic_matches = 0
    topic_total = 0
    manual_review_count = 0
    evaluated_count = 0
    unmatched: List[str] = []
    per_video: List[Dict[str, Any]] = []

    for gt in ground_truth:
        key = gt.video_uid or gt.external_id or gt.filename
        pred = pred_map.get(key) or pred_map.get(gt.filename)
        if not pred:
            unmatched.append(key)
            continue

        evaluated_count += 1
        i_err = _boundary_error(pred.get("intro_start"), pred.get("intro_end"), gt.intro_start, gt.intro_end)
        m_err = _boundary_error(pred.get("main_content_start"), pred.get("main_content_end"), gt.main_content_start, gt.main_content_end)
        o_err = _boundary_error(pred.get("outro_start"), pred.get("outro_end"), gt.outro_start, gt.outro_end)

        if i_err is not None:
            intro_errors.append(i_err)
        if m_err is not None:
            main_errors.append(m_err)
        if o_err is not None:
            outro_errors.append(o_err)

        if pred.get("requires_manual_review"):
            manual_review_count += 1

        pred_topics = pred.get("topics", [])
        v_topic_hits = 0
        for gt_t in gt.topics:
            topic_total += 1
            hit = any(
                abs(float(pt["start_time"]) - gt_t.start_time) <= tolerance_seconds
                and abs(float(pt["end_time"]) - gt_t.end_time) <= tolerance_seconds
                or _interval_iou(float(pt["start_time"]), float(pt["end_time"]), gt_t.start_time, gt_t.end_time) >= 0.75
                for pt in pred_topics
            )
            if hit:
                topic_matches += 1
                v_topic_hits += 1

        per_video.append({
            "identifier": key,
            "language": gt.language,
            "subject": gt.subject,
            "scenario": gt.scenario,
            "intro_error_sec": round(i_err, 3) if i_err is not None else None,
            "main_error_sec": round(m_err, 3) if m_err is not None else None,
            "outro_error_sec": round(o_err, 3) if o_err is not None else None,
            "topic_accuracy": round(v_topic_hits / len(gt.topics), 3) if gt.topics else 1.0,
            "requires_manual_review": bool(pred.get("requires_manual_review")),
        })

    return {
        "total_ground_truth_videos": len(ground_truth),
        "evaluated_videos": evaluated_count,
        "unmatched_videos": unmatched,
        "minimum_50_videos_met": evaluated_count >= 50,
        "tolerance_seconds": tolerance_seconds,
        "metrics": {
            "mean_intro_boundary_error_sec": round(sum(intro_errors) / len(intro_errors), 3) if intro_errors else None,
            "mean_main_content_boundary_error_sec": round(sum(main_errors) / len(main_errors), 3) if main_errors else None,
            "mean_outro_boundary_error_sec": round(sum(outro_errors) / len(outro_errors), 3) if outro_errors else None,
            "topic_boundary_accuracy_percent": round((topic_matches / topic_total) * 100.0, 2) if topic_total > 0 else 0.0,
            "manual_review_percent": round((manual_review_count / evaluated_count) * 100.0, 2) if evaluated_count > 0 else 0.0,
        },
        "disclaimer": "Confidence scores are diagnostic indicators only and are never guarantees of accuracy.",
        "per_video_results": per_video,
    }
