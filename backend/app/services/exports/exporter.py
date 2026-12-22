from io import BytesIO
import json
from typing import Any, Dict, List, Optional
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session, joinedload
from app.models import AnalysisReport, ProcessingJob, Topic, Transcript, Video
from app.services.ai.language_utils import get_localized_section_labels


def format_hhmmss(seconds: Optional[float]) -> str:
    if seconds is None:
        return ""
    total = max(0, int(round(seconds)))
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _resolve_detected_language(v: Video) -> str:
    lang = (v.transcript.detected_language if v.transcript else None) or v.language or "English"
    low = lang.strip().lower()
    if low in ("hi", "hindi", "ur", "urdu"):
        return "Hindi"
    if low in ("hi-en", "hinglish"):
        return "Hinglish"
    if low in ("en", "english"):
        return "English"
    return lang


def _fetch_videos_for_export(
    db: Session,
    mode: str = "completed",
    video_ids: Optional[List[int]] = None,
) -> List[Video]:
    query = db.query(Video).options(
        joinedload(Video.analysis_report),
        joinedload(Video.topics),
        joinedload(Video.jobs),
        joinedload(Video.transcript),
    )
    if mode == "selected" and video_ids:
        query = query.filter(Video.id.in_(video_ids))
    elif mode == "completed":
        query = query.filter(Video.processing_status == "completed")
    elif mode == "failed":
        query = query.filter(Video.processing_status == "failed")
    return query.order_by(Video.id.asc()).all()


def _build_summary_rows(videos: List[Video]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for v in videos:
        rep: Optional[AnalysisReport] = v.analysis_report
        has_intro = bool(rep and rep.effective_intro_duration and rep.effective_intro_duration > 0)
        has_outro = bool(rep and rep.effective_outro_duration and rep.effective_outro_duration > 0)
        has_main = bool(rep and rep.effective_main_duration and rep.effective_main_duration > 0)
        detected_lang = _resolve_detected_language(v)

        rows.append({
            "Video ID": v.external_id or v.video_uid,
            "Video Name": v.title or v.filename,
            "Detected Language": detected_lang,
            "Total Duration": format_hhmmss(v.duration_seconds) if v.duration_seconds is not None else "",
            "Intro Start": format_hhmmss(rep.effective_intro_start) if has_intro else "Not Present",
            "Intro End": format_hhmmss(rep.effective_intro_end) if has_intro else "Not Present",
            "Intro Duration": round(rep.effective_intro_duration, 2) if has_intro else "Not Present",
            "Main Content Start": format_hhmmss(rep.effective_main_start) if has_main else "Not Present",
            "Main Content End": format_hhmmss(rep.effective_main_end) if has_main else "Not Present",
            "Main Content Duration": round(rep.effective_main_duration, 2) if has_main else 0.0,
            "Outro Start": format_hhmmss(rep.effective_outro_start) if has_outro else "Not Present",
            "Outro End": format_hhmmss(rep.effective_outro_end) if has_outro else "Not Present",
            "Outro Duration": round(rep.effective_outro_duration, 2) if has_outro else "Not Present",
            "Processing Status": v.processing_status,
            "Confidence Score": round(rep.overall_confidence, 3) if rep else 0.0,
            "Manual Review Required": "Yes" if v.requires_review else "No",
            "Class": v.class_name or "",
            "Subject": v.subject or "",
            "Chapter": v.chapter or "",
            "Review Status": v.review_status,
        })
    return rows


def _dedup_active_topics(topics: List[Topic]) -> List[Topic]:
    """Return active topics sorted chronologically without duplicate identical spans."""
    active = sorted([t for t in topics if t.is_active], key=lambda x: (x.topic_number, x.start_time, x.id or 0))
    seen = set()
    out: List[Topic] = []
    for t in active:
        key = (t.topic_number, round(float(t.start_time), 2), round(float(t.end_time), 2))
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out


def _build_topic_rows(videos: List[Video]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for v in videos:
        for t in _dedup_active_topics(v.topics):
            rows.append({
                "Video ID": v.external_id or v.video_uid,
                "Video Name": v.title or v.filename,
                "Topic Number": t.topic_number,
                "Topic Title": t.title,
                "Start Time": format_hhmmss(t.start_time),
                "End Time": format_hhmmss(t.end_time),
                "Duration": round(t.duration, 2),
                "Description": t.description or "",
            })
    return rows


def _build_section_breakdown_rows(videos: List[Video]) -> List[Dict[str, Any]]:
    """
    Build unified section rows (INTRO, MAIN CONTENT subdivisions, OUTRO) using the latest
    effective (human-corrected if edited) timestamps and titles.
    """
    rows: List[Dict[str, Any]] = []
    for v in videos:
        rep: Optional[AnalysisReport] = v.analysis_report
        if not rep:
            continue
        vid_id = v.external_id or v.video_uid
        vid_name = v.title or v.filename
        sec_details = (rep.ai_evidence or {}).get("section_details") or {}

        if rep.effective_intro_duration and rep.effective_intro_duration > 0:
            rows.append({
                "Video Name": vid_name,
                "Video ID": vid_id,
                "Section Type": "INTRO",
                "Topic Title": "Introduction",
                "Start Time": format_hhmmss(rep.effective_intro_start or 0.0),
                "End Time": format_hhmmss(rep.effective_intro_end),
                "Duration": format_hhmmss(rep.effective_intro_duration),
                "AI Confidence": round(float((sec_details.get("intro") or {}).get("confidence", rep.overall_confidence)), 3),
            })

        active_topics = _dedup_active_topics(v.topics)
        if active_topics:
            for t in active_topics:
                rows.append({
                    "Video Name": vid_name,
                    "Video ID": vid_id,
                    "Section Type": "MAIN CONTENT",
                    "Topic Title": t.title,
                    "Start Time": format_hhmmss(t.start_time),
                    "End Time": format_hhmmss(t.end_time),
                    "Duration": format_hhmmss(t.duration),
                    "AI Confidence": round(float(t.confidence), 3) if t.confidence is not None else None,
                })
        elif rep.effective_main_duration and rep.effective_main_duration > 0:
            rows.append({
                "Video Name": vid_name,
                "Video ID": vid_id,
                "Section Type": "MAIN CONTENT",
                "Topic Title": "Main Educational Content",
                "Start Time": format_hhmmss(rep.effective_main_start or 0.0),
                "End Time": format_hhmmss(rep.effective_main_end),
                "Duration": format_hhmmss(rep.effective_main_duration),
                "AI Confidence": round(float((sec_details.get("main_content") or {}).get("confidence", rep.overall_confidence)), 3),
            })

        if rep.effective_outro_duration and rep.effective_outro_duration > 0:
            rows.append({
                "Video Name": vid_name,
                "Video ID": vid_id,
                "Section Type": "OUTRO",
                "Topic Title": "Outro / Conclusion",
                "Start Time": format_hhmmss(rep.effective_outro_start),
                "End Time": format_hhmmss(rep.effective_outro_end),
                "Duration": format_hhmmss(rep.effective_outro_duration),
                "AI Confidence": round(float((sec_details.get("outro") or {}).get("confidence", rep.overall_confidence)), 3),
            })
    return rows


def _build_status_rows(videos: List[Video]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for v in videos:
        latest_job: Optional[ProcessingJob] = sorted(v.jobs, key=lambda j: j.id, reverse=True)[0] if v.jobs else None
        rows.append({
            "Video ID": v.external_id or v.video_uid,
            "Video Name": v.title or v.filename,
            "Processing Status": v.processing_status,
            "Processing Date": v.processed_at.strftime("%Y-%m-%d %H:%M:%S") if v.processed_at else "",
            "Processing Time": round(latest_job.processing_time_seconds, 2) if latest_job and latest_job.processing_time_seconds else "",
            "Error Message": v.error_message or "",
            "Review Required": "Yes" if v.requires_review else "No",
        })
    return rows


def _style_worksheet(ws) -> None:
    header_fill = PatternFill(start_color="0F2942", end_color="0F2942", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.freeze_panes = "A2"
    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max_len + 4, 48)


def export_excel_workbook(
    db: Session,
    mode: str = "completed",
    video_ids: Optional[List[int]] = None,
    topics_only: bool = False,
) -> BytesIO:
    videos = _fetch_videos_for_export(db, mode=mode, video_ids=video_ids)
    buffer = BytesIO()

    summary_cols = [
        "Video ID", "Video Name", "Detected Language", "Total Duration",
        "Intro Start", "Intro End", "Intro Duration",
        "Main Content Start", "Main Content End", "Main Content Duration",
        "Outro Start", "Outro End", "Outro Duration",
        "Processing Status", "Confidence Score", "Manual Review Required",
        "Class", "Subject", "Chapter", "Review Status",
    ]
    topic_cols = [
        "Video ID", "Video Name", "Topic Number", "Topic Title",
        "Start Time", "End Time", "Duration", "Description",
    ]
    section_cols = [
        "Video Name", "Video ID", "Section Type", "Topic Title",
        "Start Time", "End Time", "Duration", "AI Confidence",
    ]
    status_cols = [
        "Video ID", "Video Name", "Processing Status", "Processing Date",
        "Processing Time", "Error Message", "Review Required",
    ]

    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        if topics_only:
            df_topics = pd.DataFrame(_build_topic_rows(videos), columns=topic_cols)
            df_topics.to_excel(writer, sheet_name="Topic Timestamps", index=False)
            _style_worksheet(writer.sheets["Topic Timestamps"])
        else:
            df_summary = pd.DataFrame(_build_summary_rows(videos), columns=summary_cols)
            df_sections = pd.DataFrame(_build_section_breakdown_rows(videos), columns=section_cols)
            df_topics = pd.DataFrame(_build_topic_rows(videos), columns=topic_cols)
            df_status = pd.DataFrame(_build_status_rows(videos), columns=status_cols)

            df_summary.to_excel(writer, sheet_name="Video Summary", index=False)
            df_sections.to_excel(writer, sheet_name="Section Breakdown", index=False)
            df_topics.to_excel(writer, sheet_name="Topic Timestamps", index=False)
            df_status.to_excel(writer, sheet_name="Processing Status", index=False)

            _style_worksheet(writer.sheets["Video Summary"])
            _style_worksheet(writer.sheets["Section Breakdown"])
            _style_worksheet(writer.sheets["Topic Timestamps"])
            _style_worksheet(writer.sheets["Processing Status"])

    buffer.seek(0)
    return buffer


def export_csv_bytes(
    db: Session,
    mode: str = "completed",
    video_ids: Optional[List[int]] = None,
) -> bytes:
    videos = _fetch_videos_for_export(db, mode=mode, video_ids=video_ids)
    df = pd.DataFrame(_build_summary_rows(videos))
    return df.to_csv(index=False).encode("utf-8-sig")


def export_json_bytes(
    db: Session,
    mode: str = "completed",
    video_ids: Optional[List[int]] = None,
) -> bytes:
    videos = _fetch_videos_for_export(db, mode=mode, video_ids=video_ids)
    payload = []
    for v in videos:
        rep = v.analysis_report
        detected_lang = _resolve_detected_language(v)
        labels = get_localized_section_labels(detected_lang)
        active_topics = sorted([t for t in v.topics if t.is_active], key=lambda x: x.topic_number)
        has_intro = bool(rep and rep.effective_intro_duration and rep.effective_intro_duration > 0)
        has_outro = bool(rep and rep.effective_outro_duration and rep.effective_outro_duration > 0)
        payload.append({
            "video_uid": v.video_uid,
            "external_id": v.external_id,
            "filename": v.filename,
            "title": v.title,
            "detected_language": detected_lang,
            "class_name": v.class_name,
            "subject": v.subject,
            "chapter": v.chapter,
            "duration_seconds": v.duration_seconds,
            "processing_status": v.processing_status,
            "review_status": v.review_status,
            "section_labels": labels,
            "boundaries": {
                "intro": {"start": rep.effective_intro_start, "end": rep.effective_intro_end, "duration": rep.effective_intro_duration} if has_intro else "Not Present",
                "main_content": {"start": rep.effective_main_start, "end": rep.effective_main_end, "duration": rep.effective_main_duration} if rep else None,
                "outro": {"start": rep.effective_outro_start, "end": rep.effective_outro_end, "duration": rep.effective_outro_duration} if has_outro else "Not Present",
            },
            "topics": [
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
        })
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")


def export_youtube_timestamps(db: Session, video: Video) -> str:
    rep = video.analysis_report
    detected_lang = _resolve_detected_language(video)
    labels = get_localized_section_labels(detected_lang)

    lines: List[str] = [f"Video: {video.title or video.filename} ({detected_lang})", ""]
    if rep and rep.effective_intro_duration and rep.effective_intro_duration > 0:
        lines.append(f"{format_hhmmss(rep.effective_intro_start or 0.0)} – {format_hhmmss(rep.effective_intro_end)} | {labels['intro']}")

    active_topics = sorted([t for t in video.topics if t.is_active], key=lambda x: x.topic_number)
    if active_topics:
        for t in active_topics:
            lines.append(f"{format_hhmmss(t.start_time)} – {format_hhmmss(t.end_time)} | {t.title}")
    elif rep and rep.effective_main_start is not None:
        lines.append(f"{format_hhmmss(rep.effective_main_start)} – {format_hhmmss(rep.effective_main_end)} | {labels['main_content']}")

    if rep and rep.effective_outro_duration and rep.effective_outro_duration > 0:
        lines.append(f"{format_hhmmss(rep.effective_outro_start)} – {format_hhmmss(rep.effective_outro_end)} | {labels['outro']}")

    return "\n".join(lines)
