from pathlib import Path
import re
import subprocess
from typing import Any, Dict, List
import wave
import numpy as np
from app.services.media.ffmpeg_service import resolve_ffmpeg_binary


def detect_silence_and_speech_activity(
    wav_path: Path,
    noise_threshold_db: float = -35.0,
    min_silence_duration: float = 0.7,
) -> Dict[str, Any]:
    """
    Detect silence and speech activity intervals using both FFmpeg silencedetect
    and direct WAV RMS energy profiling.
    """
    ffmpeg_bin = resolve_ffmpeg_binary()
    cmd = [
        ffmpeg_bin,
        "-i",
        str(wav_path),
        "-af",
        f"silencedetect=noise={noise_threshold_db}dB:d={min_silence_duration}",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    stderr = proc.stderr or ""

    silence_starts = [float(x) for x in re.findall(r"silence_start:\s*([0-9.]+)", stderr)]
    silence_ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", stderr)]

    # Compute actual WAV duration and energy profile in 0.5s windows
    with wave.open(str(wav_path), "rb") as wf:
        sample_rate = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        total_duration = n_frames / float(sample_rate) if sample_rate > 0 else 0.0

    silence_intervals: List[List[float]] = []
    for idx, s_start in enumerate(silence_starts):
        s_end = silence_ends[idx] if idx < len(silence_ends) else total_duration
        if s_end > s_start:
            silence_intervals.append([round(s_start, 3), round(min(s_end, total_duration), 3)])

    # Derive speech activity intervals as complements of silence
    speech_intervals: List[List[float]] = []
    cursor = 0.0
    for s_start, s_end in silence_intervals:
        if s_start > cursor + 0.05:
            speech_intervals.append([round(cursor, 3), round(s_start, 3)])
        cursor = max(cursor, s_end)
    if total_duration > cursor + 0.05:
        speech_intervals.append([round(cursor, 3), round(total_duration, 3)])

    # Windowed RMS energy profile (0.5s hop) for detecting music/audio-only vs silence
    window_samples = max(1, int(sample_rate * 0.5))
    energy_profile: List[Dict[str, float]] = []
    for offset in range(0, len(samples), window_samples):
        chunk = samples[offset : offset + window_samples]
        if len(chunk) == 0:
            continue
        rms = float(np.sqrt(np.mean(chunk ** 2)))
        t = round(offset / float(sample_rate), 2)
        energy_profile.append({"time": t, "rms": round(rms, 5)})

    speech_ratio = (
        sum(e - s for s, e in speech_intervals) / total_duration
        if total_duration > 0
        else 0.0
    )

    return {
        "total_duration": round(total_duration, 3),
        "silence_intervals": silence_intervals,
        "speech_intervals": speech_intervals,
        "speech_ratio": round(speech_ratio, 3),
        "energy_summary": {
            "window_count": len(energy_profile),
            "mean_rms": round(float(np.mean([p["rms"] for p in energy_profile])) if energy_profile else 0.0, 5),
            "has_initial_audio_energy": bool(energy_profile and energy_profile[0]["rms"] > 0.005),
        },
    }
