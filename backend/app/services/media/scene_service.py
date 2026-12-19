from pathlib import Path
from typing import Any, Dict, List
import cv2
import numpy as np
from scenedetect import ContentDetector, open_video, SceneManager


def analyze_video_scenes_and_frames(
    video_path: Path,
    frames_output_dir: Path,
    scene_threshold: float = 27.0,
    max_frames: int = 18,
) -> Dict[str, Any]:
    """
    Stage C (Part 1): Run PySceneDetect + OpenCV to find actual scene boundaries,
    extract representative keyframes, and measure objective visual metrics
    (black frames, edge/text density, inter-frame motion variance).
    """
    frames_output_dir.mkdir(parents=True, exist_ok=True)

    video = open_video(str(video_path))
    scene_manager = SceneManager()
    scene_manager.add_detector(ContentDetector(threshold=scene_threshold))
    scene_manager.detect_scenes(video)
    scene_list = scene_manager.get_scene_list()

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV could not open video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = total_frames / fps if fps > 0 else 0.0

    scenes: List[Dict[str, Any]] = []
    if scene_list:
        for idx, (start_tc, end_tc) in enumerate(scene_list, start=1):
            s_sec = round(start_tc.get_seconds(), 3)
            e_sec = round(end_tc.get_seconds(), 3)
            scenes.append({
                "scene_index": idx,
                "start_time": s_sec,
                "end_time": e_sec,
                "midpoint_time": round((s_sec + e_sec) / 2.0, 3),
                "duration": round(max(0.0, e_sec - s_sec), 3),
            })
    else:
        scenes.append({
            "scene_index": 1,
            "start_time": 0.0,
            "end_time": round(duration, 3),
            "midpoint_time": round(duration / 2.0, 3),
            "duration": round(duration, 3),
        })

    # Choose representative timestamps: always cover opening, scene midpoints, and closing
    candidate_times: List[float] = []
    if duration > 0:
        candidate_times.append(min(1.0, duration * 0.05))
        for sc in scenes:
            candidate_times.append(sc["midpoint_time"])
        candidate_times.append(max(0.0, duration - min(2.0, duration * 0.05)))

    # Deduplicate and cap to max_frames while preserving early & late coverage
    unique_times = sorted(set(round(min(max(0.0, t), max(0.0, duration - 0.1)), 2) for t in candidate_times))
    if len(unique_times) > max_frames:
        indices = np.linspace(0, len(unique_times) - 1, max_frames, dtype=int)
        unique_times = [unique_times[i] for i in indices]

    extracted_frames: List[Dict[str, Any]] = []
    prev_gray = None
    for idx, ts in enumerate(unique_times, start=1):
        frame_no = min(max(0, int(ts * fps)), max(0, total_frames - 1))
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_no)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        brightness = float(np.mean(gray))
        contrast = float(np.std(gray))
        edges = cv2.Canny(gray, 80, 180)
        edge_density = float(np.mean(edges > 0))

        # High edge density + low motion often correlates with slides/title cards
        motion_score = 0.0
        if prev_gray is not None and prev_gray.shape == gray.shape:
            motion_score = float(np.mean(cv2.absdiff(prev_gray, gray)))
        prev_gray = gray

        is_dark_frame = brightness < 18.0 and contrast < 15.0

        frame_file = frames_output_dir / f"frame_{idx:03d}_{ts:.2f}s.jpg"
        # Downscale large frames for efficient vision API payload
        h, w = frame.shape[:2]
        if w > 960:
            scale = 960.0 / w
            resized = cv2.resize(frame, (960, int(h * scale)))
        else:
            resized = frame
        cv2.imwrite(str(frame_file), resized, [int(cv2.IMWRITE_JPEG_QUALITY), 85])

        extracted_frames.append({
            "frame_index": idx,
            "timestamp": ts,
            "image_path": str(frame_file),
            "brightness": round(brightness, 2),
            "contrast": round(contrast, 2),
            "edge_density": round(edge_density, 4),
            "motion_score": round(motion_score, 2),
            "is_dark_frame": is_dark_frame,
        })

    cap.release()
    return {
        "duration_seconds": round(duration, 3),
        "scene_count": len(scenes),
        "scenes": scenes,
        "frames": extracted_frames,
    }
