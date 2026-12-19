import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Dict, Optional
import cv2
from app.core.config import get_settings
from app.core.exceptions import ConfigurationRequirementError, MediaProcessingError


def resolve_ffmpeg_binary() -> str:
    settings = get_settings()
    if settings.FFMPEG_PATH and Path(settings.FFMPEG_PATH).exists():
        return settings.FFMPEG_PATH
    which_ffmpeg = shutil.which("ffmpeg")
    if which_ffmpeg:
        return which_ffmpeg
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except ImportError:
        pass
    raise ConfigurationRequirementError(
        provider="ffmpeg",
        requirement="Install FFmpeg on PATH, set FFMPEG_PATH, or install imageio-ffmpeg",
        stage="Stage A (Audio Extraction)",
    )


def resolve_ffprobe_binary() -> Optional[str]:
    settings = get_settings()
    if settings.FFPROBE_PATH and Path(settings.FFPROBE_PATH).exists():
        return settings.FFPROBE_PATH
    return shutil.which("ffprobe")


def probe_media_metadata(video_path: Path) -> Dict[str, Any]:
    """Probe actual duration, FPS, resolution, and audio presence using ffprobe or OpenCV+FFmpeg."""
    if not video_path.exists():
        raise MediaProcessingError(f"Video file not found at {video_path}")

    ffprobe_bin = resolve_ffprobe_binary()
    if ffprobe_bin:
        cmd = [
            ffprobe_bin,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(video_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            fmt = data.get("format", {})
            streams = data.get("streams", [])
            v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
            a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

            duration = float(fmt.get("duration") or 0.0)
            fps = None
            resolution = None
            if v_stream:
                w = v_stream.get("width")
                h = v_stream.get("height")
                if w and h:
                    resolution = f"{w}x{h}"
                rate = v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate")
                if rate and "/" in str(rate):
                    num, den = str(rate).split("/", 1)
                    if float(den) > 0:
                        fps = round(float(num) / float(den), 3)
            audio_duration = float(a_stream.get("duration") or duration) if a_stream else 0.0
            return {
                "duration_seconds": round(duration, 3),
                "fps": fps,
                "resolution": resolution,
                "has_audio": a_stream is not None,
                "audio_duration_seconds": round(audio_duration, 3),
                "video_start_time": float(v_stream.get("start_time") or 0.0) if v_stream else 0.0,
                "audio_start_time": float(a_stream.get("start_time") or 0.0) if a_stream else 0.0,
            }

    # Fallback using OpenCV + ffmpeg -i stderr inspection (when ffprobe isn't bundled)
    ffmpeg_bin = resolve_ffmpeg_binary()
    probe_proc = subprocess.run(
        [ffmpeg_bin, "-i", str(video_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    stderr = probe_proc.stderr or ""
    has_audio = "Audio:" in stderr
    duration_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    ffmpeg_duration = 0.0
    if duration_match:
        h, m, s = duration_match.groups()
        ffmpeg_duration = int(h) * 3600 + int(m) * 60 + float(s)

    cap = cv2.VideoCapture(str(video_path))
    fps = None
    resolution = None
    cv_duration = 0.0
    if cap.isOpened():
        fps_val = cap.get(cv2.CAP_PROP_FPS) or 0.0
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if fps_val > 0:
            fps = round(fps_val, 3)
            cv_duration = frame_count / fps_val
        if w > 0 and h > 0:
            resolution = f"{w}x{h}"
        cap.release()

    duration = ffmpeg_duration if ffmpeg_duration > 0 else cv_duration
    if duration <= 0:
        raise MediaProcessingError(f"Could not determine duration for media file: {video_path}")

    return {
        "duration_seconds": round(duration, 3),
        "fps": fps,
        "resolution": resolution,
        "has_audio": has_audio,
        "audio_duration_seconds": round(duration if has_audio else 0.0, 3),
        "video_start_time": 0.0,
        "audio_start_time": 0.0,
    }


def extract_audio_wav(video_path: Path, output_wav_path: Path, timeout_seconds: int = 300) -> Dict[str, Any]:
    """Extract 16kHz mono PCM WAV audio using FFmpeg."""
    ffmpeg_bin = resolve_ffmpeg_binary()
    output_wav_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(output_wav_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_seconds)
    if proc.returncode != 0 or not output_wav_path.exists():
        raise MediaProcessingError(f"FFmpeg audio extraction failed: {proc.stderr[-500:]}")

    import wave
    with wave.open(str(output_wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        wav_duration = frames / float(rate) if rate > 0 else 0.0

    return {
        "audio_path": str(output_wav_path),
        "sample_rate": 16000,
        "channels": 1,
        "wav_duration_seconds": round(wav_duration, 3),
    }
