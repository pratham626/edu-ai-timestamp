from typing import Any, Dict, List, Optional


INTRO_LABELS = {
    "greeting",
    "welcome_message",
    "teacher_introduction",
    "learning_objectives",
    "lesson_introduction",
}

TEACHING_LABELS = {
    "main_explanation",
    "examples",
    "questions",
    "revision",
}

OUTRO_LABELS = {
    "summary",
    "conclusion",
    "outro",
}

INTRO_VISUALS = {"company_logo", "opening_animation", "intro_slide", "chapter_title_card"}
TEACHING_VISUALS = {"teacher_presentation", "educational_diagram", "teaching_slide"}
OUTRO_VISUALS = {"ending_animation", "closing_screen"}


def _snap_to_nearest_scene_or_silence(
    target_time: float,
    scenes: List[Dict[str, Any]],
    silence_intervals: List[List[float]],
    max_snap_sec: float = 1.5,
) -> tuple[float, str]:
    best_time = target_time
    best_dist = max_snap_sec + 1.0
    source = "transcript_boundary"

    for sc in scenes:
        for edge in (sc["start_time"], sc["end_time"]):
            dist = abs(edge - target_time)
            if dist <= max_snap_sec and dist < best_dist:
                best_dist = dist
                best_time = float(edge)
                source = "scene_cut"

    for s_start, s_end in silence_intervals:
        mid = (s_start + s_end) / 2.0
        dist = abs(mid - target_time)
        if dist <= max_snap_sec and dist < best_dist:
            best_dist = dist
            best_time = round(mid, 3)
            source = "silence_midpoint"

    return round(best_time, 3), source


def detect_boundaries(
    duration_seconds: float,
    classified_segments: List[Dict[str, Any]],
    vad_result: Dict[str, Any],
    scene_result: Dict[str, Any],
    classified_frames: List[Dict[str, Any]],
    confidence_review_threshold: float = 0.72,
) -> Dict[str, Any]:
    """
    Stage D: Fuse audio (VAD/speech), transcript classifications (Stage B),
    and visual cues (Stage C) into exact intro, main_content, and outro boundaries.
    """
    scenes = scene_result.get("scenes", [])
    silence_intervals = vad_result.get("silence_intervals", [])
    review_reasons: List[str] = []

    if duration_seconds <= 0:
        raise ValueError("Video duration must be > 0 to detect boundaries.")

    # Handle silent / non-transcribed videos (e.g. visual-only / music-only)
    if not classified_segments:
        review_reasons.append("No speech transcription segments detected; boundaries rely solely on visual frames.")
        first_teach_frame = next((f for f in classified_frames if f.get("is_teaching_visual")), None)
        last_teach_frame = next((f for f in reversed(classified_frames) if f.get("is_teaching_visual")), None)

        if first_teach_frame and last_teach_frame:
            main_start = round(float(first_teach_frame["timestamp"]), 3) if first_teach_frame["timestamp"] > 1.5 else 0.0
            main_end = round(float(last_teach_frame["timestamp"]), 3)
            if duration_seconds - main_end <= 1.5:
                main_end = round(duration_seconds, 3)
        else:
            main_start = 0.0
            main_end = round(duration_seconds, 3)

        intro = {"start_time": 0.0, "end_time": main_start, "duration": round(main_start, 3)} if main_start > 0.0 else None
        outro = {"start_time": main_end, "end_time": round(duration_seconds, 3), "duration": round(duration_seconds - main_end, 3)} if main_end < duration_seconds else None
        main = {"start_time": main_start, "end_time": main_end, "duration": round(main_end - main_start, 3)}

        return {
            "intro": intro,
            "main_content": main,
            "outro": outro,
            "overall_confidence": 0.45,
            "requires_manual_review": True,
            "review_reasons": review_reasons,
            "evidence": {"mode": "visual_only_fallback", "frames_used": len(classified_frames)},
        }

    # 1. Identify contiguous leading intro segments before teaching begins
    first_teaching_idx: Optional[int] = None
    for i, seg in enumerate(classified_segments):
        if seg.get("classification_label") in TEACHING_LABELS:
            first_teaching_idx = i
            break

    # Edge case: if all segments are intro/outro with no explicit teaching label, treat middle as main
    if first_teaching_idx is None:
        review_reasons.append("No segments classified as main teaching; defaulting core span for review.")
        first_teaching_idx = 0

    first_speech_start = float(classified_segments[0]["start_time"])
    pre_speech_intro_frames = [
        f for f in classified_frames
        if f["timestamp"] < max(first_speech_start, 0.5) and f.get("visual_label") in INTRO_VISUALS
    ]

    # Determine raw main_start
    if first_teaching_idx == 0:
        # Teaching starts at the first spoken segment
        # Check if there is a music-only / animated intro gap before first speech
        if first_speech_start >= 1.5 or (first_speech_start >= 0.8 and pre_speech_intro_frames):
            raw_main_start = first_speech_start
            intro_mode = "non_spoken_or_animated_intro"
        else:
            raw_main_start = 0.0
            intro_mode = "direct_teaching_from_start"
    else:
        raw_main_start = float(classified_segments[first_teaching_idx]["start_time"])
        intro_mode = "spoken_intro"

    if raw_main_start > 0.0:
        main_start, start_snap_src = _snap_to_nearest_scene_or_silence(
            raw_main_start, scenes, silence_intervals, max_snap_sec=1.2
        )
        main_start = max(0.0, min(main_start, duration_seconds))
    else:
        main_start, start_snap_src = 0.0, "video_start"

    # 2. Identify trailing outro segments after the last teaching segment
    last_teaching_idx = first_teaching_idx
    for i in range(len(classified_segments) - 1, -1, -1):
        if classified_segments[i].get("classification_label") in TEACHING_LABELS:
            last_teaching_idx = i
            break

    last_speech_end = float(classified_segments[-1]["end_time"])
    post_speech_outro_frames = [
        f for f in classified_frames
        if f["timestamp"] > last_speech_end and f.get("visual_label") in OUTRO_VISUALS
    ]

    if last_teaching_idx < len(classified_segments) - 1:
        trailing = classified_segments[last_teaching_idx + 1 :]
        if all(s.get("classification_label") in OUTRO_LABELS for s in trailing):
            raw_main_end = float(classified_segments[last_teaching_idx]["end_time"])
            outro_mode = "spoken_outro"
        else:
            raw_main_end = last_speech_end
            outro_mode = "mixed_trailing_speech"
    else:
        # No spoken outro; check if there is a silent closing screen / ending animation
        if duration_seconds - last_speech_end >= 1.5 and (
            post_speech_outro_frames or duration_seconds - last_speech_end >= 2.5
        ):
            raw_main_end = last_speech_end
            outro_mode = "visual_only_closing"
        else:
            raw_main_end = duration_seconds
            outro_mode = "no_outro"

    if raw_main_end < duration_seconds:
        main_end, end_snap_src = _snap_to_nearest_scene_or_silence(
            raw_main_end, scenes, silence_intervals, max_snap_sec=1.2
        )
        main_end = max(main_start + 0.1, min(main_end, duration_seconds))
        if duration_seconds - main_end < 0.5:
            main_end = round(duration_seconds, 3)
            outro_mode = "no_outro"
    else:
        main_end, end_snap_src = round(duration_seconds, 3), "video_end"

    intro_section = (
        {"start_time": 0.0, "end_time": round(main_start, 3), "duration": round(main_start, 3)}
        if main_start > 0.0
        else None
    )
    main_section = {
        "start_time": round(main_start, 3),
        "end_time": round(main_end, 3),
        "duration": round(max(0.0, main_end - main_start), 3),
    }
    outro_section = (
        {
            "start_time": round(main_end, 3),
            "end_time": round(duration_seconds, 3),
            "duration": round(max(0.0, duration_seconds - main_end), 3),
        }
        if main_end < duration_seconds
        else None
    )

    # 3. Calculate multi-signal confidence & manual review flags
    seg_confs = [float(s.get("classification_confidence") or 0.7) for s in classified_segments]
    avg_seg_conf = sum(seg_confs) / len(seg_confs) if seg_confs else 0.5

    visual_agreement_bonus = 0.0
    if pre_speech_intro_frames and intro_section:
        visual_agreement_bonus += 0.05
    if post_speech_outro_frames and outro_section:
        visual_agreement_bonus += 0.05

    # Check boundary uncertainty: low classification confidence right near transitions
    boundary_segs = []
    if first_teaching_idx > 0:
        boundary_segs.extend(classified_segments[max(0, first_teaching_idx - 1) : first_teaching_idx + 1])
    if last_teaching_idx < len(classified_segments) - 1:
        boundary_segs.extend(classified_segments[last_teaching_idx : min(len(classified_segments), last_teaching_idx + 2)])
    if boundary_segs:
        min_boundary_conf = min(float(s.get("classification_confidence") or 0.7) for s in boundary_segs)
    else:
        min_boundary_conf = avg_seg_conf

    if min_boundary_conf < confidence_review_threshold:
        review_reasons.append(
            f"Low boundary transition confidence ({min_boundary_conf:.2f} < {confidence_review_threshold:.2f})."
        )

    # Detect audio-visual disagreement near opening
    if intro_mode == "direct_teaching_from_start" and pre_speech_intro_frames:
        review_reasons.append("Opening frames resemble intro graphics despite immediate speech.")

    overall_confidence = round(min(0.99, max(0.1, (avg_seg_conf * 0.6 + min_boundary_conf * 0.4) + visual_agreement_bonus)), 3)
    requires_manual_review = bool(review_reasons) or overall_confidence < confidence_review_threshold

    return {
        "intro": intro_section,
        "main_content": main_section,
        "outro": outro_section,
        "overall_confidence": overall_confidence,
        "requires_manual_review": requires_manual_review,
        "review_reasons": review_reasons,
        "evidence": {
            "intro_mode": intro_mode,
            "outro_mode": outro_mode,
            "start_snap_source": start_snap_src,
            "end_snap_source": end_snap_src,
            "first_teaching_segment_index": classified_segments[first_teaching_idx]["segment_index"],
            "last_teaching_segment_index": classified_segments[last_teaching_idx]["segment_index"],
            "pre_speech_intro_frames": [f["timestamp"] for f in pre_speech_intro_frames],
            "post_speech_outro_frames": [f["timestamp"] for f in post_speech_outro_frames],
        },
    }
