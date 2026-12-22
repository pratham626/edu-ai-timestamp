from typing import Any, Dict, List


VISUAL_CATEGORIES = [
    "company_logo",
    "opening_animation",
    "intro_slide",
    "chapter_title_card",
    "teacher_presentation",
    "educational_diagram",
    "teaching_slide",
    "ending_animation",
    "closing_screen",
]


def classify_keyframes_with_vision(
    frames: List[Dict[str, Any]],
    duration_seconds: float = 0.0,
    provider: str = "opencv_local",
) -> List[Dict[str, Any]]:
    """
    Stage C (Part 2): 100% local keyframe classification via PySceneDetect + OpenCV metrics.
    Zero cloud vision APIs or external endpoints are ever called.
    """
    if not frames:
        return []

    dur = max(duration_seconds, max((f["timestamp"] for f in frames), default=1.0), 1.0)
    enriched: List[Dict[str, Any]] = []

    for f in frames:
        ts = float(f["timestamp"])
        rel = ts / dur
        is_dark = bool(f.get("is_dark_frame"))
        edge_d = float(f.get("edge_density", 0.0))
        motion = float(f.get("motion_score", 0.0))
        contrast = float(f.get("contrast", 0.0))

        if rel <= 0.12:
            if is_dark or motion > 25.0:
                label = "opening_animation"
                is_teach = False
                summary = "Early dark/high-motion transition frame"
            elif edge_d >= 0.04 and contrast >= 35.0:
                label = "teaching_slide"
                is_teach = True
                summary = "High-detail educational slide/text detected near start"
            else:
                label = "intro_slide"
                is_teach = False
                summary = "Low-detail opening title/intro card"
        elif rel >= 0.88:
            if is_dark or edge_d < 0.025:
                label = "closing_screen"
                is_teach = False
                summary = "Low-detail or dark closing screen"
            elif motion > 25.0:
                label = "ending_animation"
                is_teach = False
                summary = "Trailing animation/transition frame"
            else:
                label = "teaching_slide"
                is_teach = True
                summary = "Instructional content continuing near end"
        else:
            if edge_d >= 0.06 and motion < 18.0:
                label = "educational_diagram"
                is_teach = True
                summary = "Dense static educational diagram/slide"
            elif edge_d >= 0.03:
                label = "teaching_slide"
                is_teach = True
                summary = "Slide or instructional board frame"
            else:
                label = "teacher_presentation"
                is_teach = True
                summary = "Instructor/presentation frame"

        enriched.append({
            **f,
            "visual_label": label,
            "is_teaching_visual": is_teach,
            "confidence": 0.72 if is_teach else 0.68,
            "summary": summary,
            "visual_provider": "opencv_local",
        })

    return enriched
