import base64
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import httpx
from app.services.ai.provider_registry import check_ollama_status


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


def _classify_frames_opencv_local(
    frames: List[Dict[str, Any]],
    duration_seconds: float,
) -> List[Dict[str, Any]]:
    """
    Deterministic local OpenCV frame classification using brightness, contrast,
    edge/text density, inter-frame motion, and timeline position.
    """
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


def classify_keyframes_with_vision(
    frames: List[Dict[str, Any]],
    duration_seconds: float = 0.0,
    provider: str = "opencv_local",
    model_name: str = "llava",
    ollama_base_url: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Stage C (Part 2): 100% local keyframe classification via OpenCV metrics
    or optional local Ollama multimodal model (with automatic OpenCV fallback).
    """
    if not frames:
        return []

    if provider == "ollama":
        status = check_ollama_status(ollama_base_url, timeout_sec=0.8)
        vision_models = [m for m in status.get("models", []) if any(v in m.lower() for v in ("llava", "vision", "moondream", "bakllava"))]
        if status["available"] and vision_models:
            chosen = model_name if model_name in vision_models else vision_models[0]
            try:
                enriched: List[Dict[str, Any]] = []
                with httpx.Client(timeout=60.0) as client:
                    for f in frames[:10]:
                        b64 = base64.b64encode(Path(f["image_path"]).read_bytes()).decode("ascii")
                        prompt = (
                            f"Classify this educational video frame at {f['timestamp']}s into one label from "
                            f"{', '.join(VISUAL_CATEGORIES)}. Return JSON: "
                            "{\"visual_label\": str, \"is_teaching_visual\": bool, \"confidence\": float, \"summary\": str}."
                        )
                        r = client.post(
                            f"{status['url']}/api/chat",
                            json={
                                "model": chosen,
                                "stream": False,
                                "format": "json",
                                "messages": [{"role": "user", "content": prompt, "images": [b64]}],
                            },
                        )
                        r.raise_for_status()
                        parsed = json.loads(r.json().get("message", {}).get("content", "{}"))
                        lbl = str(parsed.get("visual_label", "teacher_presentation"))
                        if lbl not in VISUAL_CATEGORIES:
                            lbl = "teacher_presentation"
                        enriched.append({
                            **f,
                            "visual_label": lbl,
                            "is_teaching_visual": bool(parsed.get("is_teaching_visual", lbl in {"teacher_presentation", "educational_diagram", "teaching_slide"})),
                            "confidence": round(min(1.0, max(0.0, float(parsed.get("confidence", 0.75)))), 3),
                            "summary": str(parsed.get("summary", ""))[:300],
                            "visual_provider": f"ollama:{chosen}",
                        })
                if len(enriched) < len(frames):
                    remaining = _classify_frames_opencv_local(frames[len(enriched):], duration_seconds)
                    enriched.extend(remaining)
                return enriched
            except Exception:
                pass

    return _classify_frames_opencv_local(frames, duration_seconds)
