from typing import Any, Dict, List, Optional


def validate_timeline(
    duration_seconds: float,
    boundaries: Dict[str, Optional[Dict[str, float]]],
    topics: List[Dict[str, Any]],
    media_metadata: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Stage E: Validate every boundary and topic against actual video timeline evidence.
    Checks:
      1. start < end
      2. All timestamps within [0, actual_duration]
      3. No unintended overlaps between sections or topics
      4. No missing time intervals across [0, actual_duration]
      5. Audio/video stream duration & offset synchronization
    """
    errors: List[str] = []
    warnings: List[str] = []

    intro = boundaries.get("intro")
    main = boundaries.get("main_content")
    outro = boundaries.get("outro")

    sections: List[tuple[str, Dict[str, float]]] = []
    for name, sec in (("intro", intro), ("main_content", main), ("outro", outro)):
        if sec is not None:
            sections.append((name, sec))

    if not main:
        errors.append("Main educational content section is missing.")

    # 1 & 2. Bounds and ordering
    for name, sec in sections:
        s, e = float(sec["start_time"]), float(sec["end_time"])
        if s >= e:
            errors.append(f"Section '{name}' has invalid range: start ({s}) >= end ({e}).")
        if s < -0.01 or e > duration_seconds + 0.05:
            errors.append(
                f"Section '{name}' ({s}..{e}) exceeds measured video duration (0..{duration_seconds})."
            )

    # 3 & 4. Contiguity and overlap check across sections
    if sections:
        if abs(sections[0][1]["start_time"] - 0.0) > 0.05:
            errors.append(f"Timeline does not start at 0.0s (starts at {sections[0][1]['start_time']}s).")
        if abs(sections[-1][1]["end_time"] - duration_seconds) > 0.1:
            errors.append(
                f"Timeline does not reach video end {duration_seconds}s (ends at {sections[-1][1]['end_time']}s)."
            )
        for i in range(len(sections) - 1):
            cur_name, cur = sections[i]
            nxt_name, nxt = sections[i + 1]
            gap = nxt["start_time"] - cur["end_time"]
            if gap < -0.05:
                errors.append(f"Overlap detected between '{cur_name}' and '{nxt_name}' ({gap:.3f}s).")
            elif gap > 0.1:
                errors.append(f"Missing interval gap detected between '{cur_name}' and '{nxt_name}' ({gap:.3f}s).")

    # Topic validation within main_content
    if main and topics:
        m_start = float(main["start_time"])
        m_end = float(main["end_time"])
        for idx, topic in enumerate(topics):
            ts, te = float(topic["start_time"]), float(topic["end_time"])
            if ts >= te:
                errors.append(f"Topic #{topic.get('topic_number', idx + 1)} has start ({ts}) >= end ({te}).")
            if ts < m_start - 0.1 or te > m_end + 0.1:
                errors.append(
                    f"Topic #{topic.get('topic_number', idx + 1)} ({ts}..{te}) falls outside main content ({m_start}..{m_end})."
                )
            if idx > 0:
                prev_end = float(topics[idx - 1]["end_time"])
                if ts < prev_end - 0.05:
                    errors.append(f"Topics #{idx} and #{idx + 1} overlap.")
                elif ts - prev_end > 2.0:
                    warnings.append(f"Gap of {ts - prev_end:.2f}s between topics #{idx} and #{idx + 1}.")

    # 5. Audio/Video synchronization check
    has_audio = bool(media_metadata.get("has_audio", True))
    audio_dur = float(media_metadata.get("audio_duration_seconds") or duration_seconds)
    av_diff = abs(audio_dur - duration_seconds) if has_audio else 0.0
    av_start_offset = abs(
        float(media_metadata.get("audio_start_time") or 0.0)
        - float(media_metadata.get("video_start_time") or 0.0)
    )
    av_synchronized = True
    if has_audio and (av_diff > 1.5 or av_start_offset > 0.5):
        av_synchronized = False
        warnings.append(
            f"Audio/video timeline drift detected (duration diff={av_diff:.2f}s, start offset={av_start_offset:.2f}s)."
        )

    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "av_synchronized": av_synchronized,
        "audio_video_duration_diff_sec": round(av_diff, 3),
        "measured_duration_seconds": round(duration_seconds, 3),
    }
