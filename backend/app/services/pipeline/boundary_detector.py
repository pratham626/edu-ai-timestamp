import re
from typing import Any, Dict, List, Optional, Tuple


INTRO_LABELS = {
    "greeting",
    "welcome_message",
    "teacher_introduction",
    "previous_recap",
    "learning_objectives",
    "topic_preview",
    "lesson_introduction",
}

TEACHING_LABELS = {
    "main_explanation",
    "diagram_explanation",
    "examples",
    "questions",
}

OUTRO_LABELS = {
    "summary",
    "homework",
    "revision",
    "conclusion",
    "outro",
}

INTRO_VISUALS = {"company_logo", "opening_animation", "intro_slide", "chapter_title_card"}
TEACHING_VISUALS = {"teacher_presentation", "educational_diagram", "teaching_slide"}
OUTRO_VISUALS = {"ending_animation", "closing_screen"}

GREETING_PREFIX_WORDS = {
    "hello", "hi", "hey", "everyone", "students", "friends", "namaste", "namaskar",
    "pranam", "welcome", "back", "to", "good", "morning", "afternoon", "evening",
    "namaskaram", "नमस्ते", "नमस्कार", "हेलो", "स्वागत", "है", "सभी", "बच्चों",
}


def _extract_inline_greeting_split_time(segment: Dict[str, Any]) -> Optional[float]:
    """
    If an opening teaching segment begins with a short greeting phrase immediately followed
    by actual teaching, use Faster-Whisper word-level timestamps to find the exact split point.
    Returns None if no clear split exists or if word timestamps are unavailable.
    """
    words = segment.get("words_json") or []
    if not isinstance(words, list) or len(words) < 5:
        return None

    greeting_end_idx = -1
    for i, w in enumerate(words[:6]):
        token = re.sub(r"[^\w\u0900-\u097F]", "", str(w.get("word") or "")).lower()
        if token in GREETING_PREFIX_WORDS:
            greeting_end_idx = i
        else:
            break

    if greeting_end_idx >= 0 and greeting_end_idx + 1 < len(words):
        split_t = float(words[greeting_end_idx + 1].get("start", 0.0))
        seg_start = float(segment.get("start_time", 0.0))
        # Only split when the greeting occupies a meaningful audible span (>= 1.0s)
        if split_t - seg_start >= 1.0:
            return round(split_t, 3)
    return None


def _get_word_anchor_start(segment: Dict[str, Any]) -> Tuple[float, str]:
    words = segment.get("words_json") or []
    if isinstance(words, list) and words and words[0].get("start") is not None:
        return round(float(words[0]["start"]), 3), "whisper_word_timestamp"
    return round(float(segment["start_time"]), 3), "whisper_segment_timestamp"


def _get_word_anchor_end(segment: Dict[str, Any]) -> Tuple[float, str]:
    seg_end = float(segment["end_time"])
    words = segment.get("words_json") or []
    if isinstance(words, list) and words and words[-1].get("end") is not None:
        w_end = float(words[-1]["end"])
        # Use word-level end only if it aligns reasonably with segment end (guards against partial word lists)
        if abs(seg_end - w_end) <= 2.0:
            return round(w_end, 3), "whisper_word_timestamp"
    return round(seg_end, 3), "whisper_segment_timestamp"


def _confirm_with_nearby_scene_or_silence(
    target_time: float,
    scenes: List[Dict[str, Any]],
    silence_intervals: List[List[float]],
    max_snap_sec: float = 0.8,
) -> Tuple[float, Optional[str]]:
    """
    Use PySceneDetect scene cuts and Silero VAD pauses strictly as supporting refinement
    around a transcript/word transition. Never invents boundaries from unrelated cuts/silences.
    """
    best_time = target_time
    best_dist = max_snap_sec + 1.0
    support_note: Optional[str] = None

    for s_start, s_end in silence_intervals:
        mid = (s_start + s_end) / 2.0
        dist = abs(mid - target_time)
        if dist <= max_snap_sec and dist < best_dist:
            best_dist = dist
            best_time = round(mid, 3)
            support_note = f"vad_pause_confirmed({s_start:.2f}-{s_end:.2f}s)"

    for sc in scenes:
        for edge in (sc["start_time"], sc["end_time"]):
            dist = abs(edge - target_time)
            if dist <= max_snap_sec and dist < best_dist:
                best_dist = dist
                best_time = round(float(edge), 3)
                support_note = f"scene_cut_confirmed({edge:.2f}s)"

    return best_time, support_note


def detect_boundaries(
    duration_seconds: float,
    classified_segments: List[Dict[str, Any]],
    vad_result: Dict[str, Any],
    scene_result: Dict[str, Any],
    classified_frames: List[Dict[str, Any]],
    confidence_review_threshold: float = 0.72,
) -> Dict[str, Any]:
    """
    Stage D: Adaptive boundary detection supporting videos from seconds to multi-hour lectures.
    Primary evidence: Faster-Whisper word/segment timestamps + Qwen3 semantic classifications.
    Supporting evidence only: Silero VAD pauses & PySceneDetect/OpenCV keyframes.
    Never uses fixed introduction durations and never invents absent intro/outro boundaries.
    """
    scenes = scene_result.get("scenes", [])
    silence_intervals = vad_result.get("silence_intervals", [])
    review_reasons: List[str] = []

    if duration_seconds <= 0:
        raise ValueError("Video duration must be > 0 to detect boundaries.")

    # Handle silent / non-transcribed videos (never invent spoken boundaries without evidence)
    if not classified_segments:
        review_reasons.append("No speech transcription segments detected; cannot confirm spoken boundaries.")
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

        section_details = {
            "intro": {
                "detection_status": "detected" if intro else "not_detected",
                "confidence": 0.40 if intro else 0.50,
                "uncertain": True,
                "evidence": ["visual_frames_only"] if intro else ["No speech or intro visual evidence detected."],
            },
            "main_content": {
                "detection_status": "detected",
                "confidence": 0.45,
                "uncertain": True,
                "evidence": ["visual_only_fallback"],
            },
            "outro": {
                "detection_status": "detected" if outro else "not_detected",
                "confidence": 0.40 if outro else 0.50,
                "uncertain": True,
                "evidence": ["visual_frames_only"] if outro else ["No closing speech or outro screen evidence detected."],
            },
        }

        return {
            "intro": intro,
            "main_content": main,
            "outro": outro,
            "overall_confidence": 0.45,
            "requires_manual_review": True,
            "review_reasons": review_reasons,
            "section_details": section_details,
            "evidence": {"mode": "visual_only_fallback", "frames_used": len(classified_frames)},
        }

    # 1. Locate first actual teaching segment (supports multi-segment & extended intros adaptively)
    first_teaching_idx: Optional[int] = None
    for i, seg in enumerate(classified_segments):
        if seg.get("classification_label") in TEACHING_LABELS:
            first_teaching_idx = i
            break

    if first_teaching_idx is None:
        review_reasons.append("No segments classified as main teaching; defaulting core span for review.")
        first_teaching_idx = 0

    first_speech_start, first_speech_src = _get_word_anchor_start(classified_segments[0])
    pre_speech_intro_frames = [
        f for f in classified_frames
        if f["timestamp"] < max(first_speech_start, 0.5) and f.get("visual_label") in INTRO_VISUALS
    ]

    intro_evidence: List[str] = []
    main_start_evidence: List[str] = []

    # Determine adaptive main_start anchored to Whisper word timestamps first
    if first_teaching_idx == 0:
        inline_split = _extract_inline_greeting_split_time(classified_segments[0])
        if first_speech_start >= 1.5 or (first_speech_start >= 0.8 and pre_speech_intro_frames):
            raw_main_start = first_speech_start
            intro_mode = "non_spoken_or_animated_intro"
            intro_evidence.append(f"Pre-speech opening span before first word ({first_speech_start:.2f}s, {first_speech_src})")
            if pre_speech_intro_frames:
                intro_evidence.append(f"Intro visual frame(s) detected ({len(pre_speech_intro_frames)})")
        elif inline_split is not None:
            raw_main_start = inline_split
            intro_mode = "inline_brief_greeting"
            intro_evidence.append(f"Word-level split after brief opening greeting at {inline_split:.2f}s")
        else:
            raw_main_start = 0.0
            intro_mode = "direct_teaching_from_start"
            intro_evidence.append("No introductory material detected; teaching begins directly at video start.")
    else:
        raw_main_start, anchor_src = _get_word_anchor_start(classified_segments[first_teaching_idx])
        intro_labels_seen = sorted({
            str(s.get("classification_label"))
            for s in classified_segments[:first_teaching_idx]
            if s.get("classification_label")
        })
        intro_mode = "multi_section_intro" if first_teaching_idx > 1 else "spoken_intro"
        intro_evidence.append(f"Primary anchor: {anchor_src} at {raw_main_start:.2f}s")
        intro_evidence.append(f"Semantic intro cues: {', '.join(intro_labels_seen)}")
        if pre_speech_intro_frames:
            intro_evidence.append(f"Opening visual frames support intro ({len(pre_speech_intro_frames)})")

    if raw_main_start > 0.0:
        main_start, support_note = _confirm_with_nearby_scene_or_silence(
            raw_main_start, scenes, silence_intervals, max_snap_sec=0.8
        )
        main_start = round(max(0.0, min(main_start, duration_seconds)), 3)
        start_snap_src = support_note or "whisper_primary_boundary"
        main_start_evidence.append(start_snap_src)
        if support_note:
            intro_evidence.append(support_note)
    else:
        main_start, start_snap_src = 0.0, "video_start"
        main_start_evidence.append("video_start (direct teaching)")

    # 2. Locate trailing outro segments strictly after last teaching segment
    last_teaching_idx = first_teaching_idx
    for i in range(len(classified_segments) - 1, -1, -1):
        if classified_segments[i].get("classification_label") in TEACHING_LABELS:
            last_teaching_idx = i
            break

    last_speech_end, last_speech_src = _get_word_anchor_end(classified_segments[-1])
    post_speech_outro_frames = [
        f for f in classified_frames
        if f["timestamp"] > last_speech_end and f.get("visual_label") in OUTRO_VISUALS
    ]

    outro_evidence: List[str] = []
    if last_teaching_idx < len(classified_segments) - 1:
        trailing = classified_segments[last_teaching_idx + 1 :]
        if all(s.get("classification_label") in OUTRO_LABELS for s in trailing):
            raw_main_end, end_anchor_src = _get_word_anchor_end(classified_segments[last_teaching_idx])
            outro_mode = "spoken_outro"
            outro_labels_seen = sorted({str(s.get("classification_label")) for s in trailing})
            outro_evidence.append(f"Primary anchor: {end_anchor_src} at {raw_main_end:.2f}s")
            outro_evidence.append(f"Semantic outro cues: {', '.join(outro_labels_seen)}")
            if post_speech_outro_frames:
                outro_evidence.append(f"Closing visual frames support outro ({len(post_speech_outro_frames)})")
        else:
            raw_main_end = last_speech_end
            outro_mode = "mixed_trailing_speech"
            outro_evidence.append("Mixed trailing speech after last teaching segment; marked uncertain.")
    else:
        if duration_seconds - last_speech_end >= 1.5 and (
            post_speech_outro_frames or duration_seconds - last_speech_end >= 2.5
        ):
            raw_main_end = last_speech_end
            outro_mode = "visual_only_closing"
            outro_evidence.append(f"Silent closing span after last word ({last_speech_end:.2f}s, {last_speech_src})")
            if post_speech_outro_frames:
                outro_evidence.append(f"Closing visual frame(s) detected ({len(post_speech_outro_frames)})")
        else:
            raw_main_end = duration_seconds
            outro_mode = "no_outro"
            outro_evidence.append("No identifiable outro detected.")

    if raw_main_end < duration_seconds:
        main_end, end_support = _confirm_with_nearby_scene_or_silence(
            raw_main_end, scenes, silence_intervals, max_snap_sec=0.8
        )
        main_end = round(max(main_start + 0.1, min(main_end, duration_seconds)), 3)
        end_snap_src = end_support or "whisper_primary_boundary"
        if end_support:
            outro_evidence.append(end_support)
        if duration_seconds - main_end < 0.5:
            main_end = round(duration_seconds, 3)
            outro_mode = "no_outro"
            outro_evidence = ["No identifiable outro detected."]
    else:
        main_end, end_snap_src = round(duration_seconds, 3), "video_end"

    intro_section = (
        {"start_time": 0.0, "end_time": main_start, "duration": round(main_start, 3)}
        if main_start > 0.0
        else None
    )
    main_section = {
        "start_time": main_start,
        "end_time": main_end,
        "duration": round(max(0.0, main_end - main_start), 3),
    }
    outro_section = (
        {
            "start_time": main_end,
            "end_time": round(duration_seconds, 3),
            "duration": round(max(0.0, duration_seconds - main_end), 3),
        }
        if main_end < duration_seconds
        else None
    )

    # 3. Compute per-boundary confidence & uncertainty flags
    seg_confs = [float(s.get("classification_confidence") or 0.7) for s in classified_segments]
    avg_seg_conf = sum(seg_confs) / len(seg_confs) if seg_confs else 0.5

    if first_teaching_idx > 0:
        intro_segs = classified_segments[:first_teaching_idx]
        intro_conf = round(min(0.99, (sum(float(s.get("classification_confidence") or 0.7) for s in intro_segs) / len(intro_segs)) + (0.04 if pre_speech_intro_frames else 0.0)), 3)
    elif intro_mode == "direct_teaching_from_start":
        intro_conf = round(min(0.99, float(classified_segments[0].get("classification_confidence") or 0.75)), 3)
    elif intro_mode == "inline_brief_greeting":
        intro_conf = 0.76
    else:
        intro_conf = 0.68 if pre_speech_intro_frames else 0.58

    intro_uncertain = intro_conf < confidence_review_threshold
    if intro_section and intro_section["duration"] > duration_seconds * 0.5:
        intro_uncertain = True
        review_reasons.append(f"Extended introduction ({intro_section['duration']:.1f}s > 50% of video) — please verify manually.")
    if intro_mode == "direct_teaching_from_start" and pre_speech_intro_frames:
        intro_uncertain = True
        review_reasons.append("Opening frames resemble intro graphics despite immediate teaching speech.")

    main_conf = round(min(0.99, avg_seg_conf), 3)
    main_uncertain = main_conf < confidence_review_threshold

    if last_teaching_idx < len(classified_segments) - 1 and outro_mode == "spoken_outro":
        outro_segs = classified_segments[last_teaching_idx + 1 :]
        outro_conf = round(min(0.99, (sum(float(s.get("classification_confidence") or 0.7) for s in outro_segs) / len(outro_segs)) + (0.04 if post_speech_outro_frames else 0.0)), 3)
    elif outro_mode == "no_outro":
        outro_conf = 0.78
    elif outro_mode == "visual_only_closing":
        outro_conf = 0.68 if post_speech_outro_frames else 0.58
    else:
        outro_conf = 0.55

    outro_uncertain = outro_conf < confidence_review_threshold

    # Overall transition confidence
    boundary_segs = []
    if first_teaching_idx > 0:
        boundary_segs.extend(classified_segments[max(0, first_teaching_idx - 1) : first_teaching_idx + 1])
    if last_teaching_idx < len(classified_segments) - 1:
        boundary_segs.extend(classified_segments[last_teaching_idx : min(len(classified_segments), last_teaching_idx + 2)])
    min_boundary_conf = (
        min(float(s.get("classification_confidence") or 0.7) for s in boundary_segs)
        if boundary_segs
        else avg_seg_conf
    )

    if min_boundary_conf < confidence_review_threshold:
        review_reasons.append(
            f"Low boundary transition confidence ({min_boundary_conf:.2f} < {confidence_review_threshold:.2f})."
        )

    visual_bonus = (0.04 if pre_speech_intro_frames and intro_section else 0.0) + (0.04 if post_speech_outro_frames and outro_section else 0.0)
    overall_confidence = round(min(0.99, max(0.1, (avg_seg_conf * 0.6 + min_boundary_conf * 0.4) + visual_bonus)), 3)
    requires_manual_review = bool(review_reasons) or intro_uncertain or main_uncertain or outro_uncertain or overall_confidence < confidence_review_threshold

    section_details = {
        "intro": {
            "detection_status": "detected" if intro_section else "not_detected",
            "confidence": intro_conf,
            "uncertain": intro_uncertain,
            "evidence": intro_evidence,
        },
        "main_content": {
            "detection_status": "detected",
            "confidence": main_conf,
            "uncertain": main_uncertain,
            "evidence": main_start_evidence + [f"Core teaching spans segments {first_teaching_idx}–{last_teaching_idx}"],
        },
        "outro": {
            "detection_status": "detected" if outro_section else "not_detected",
            "confidence": outro_conf,
            "uncertain": outro_uncertain,
            "evidence": outro_evidence,
        },
    }

    return {
        "intro": intro_section,
        "main_content": main_section,
        "outro": outro_section,
        "overall_confidence": overall_confidence,
        "requires_manual_review": requires_manual_review,
        "review_reasons": review_reasons,
        "section_details": section_details,
        "evidence": {
            "intro_mode": intro_mode,
            "outro_mode": outro_mode,
            "start_snap_source": start_snap_src,
            "end_snap_source": end_snap_src,
            "first_teaching_segment_index": classified_segments[first_teaching_idx]["segment_index"],
            "last_teaching_segment_index": classified_segments[last_teaching_idx]["segment_index"],
            "pre_speech_intro_frames": [f["timestamp"] for f in pre_speech_intro_frames],
            "post_speech_outro_frames": [f["timestamp"] for f in post_speech_outro_frames],
            "section_details": section_details,
        },
    }
