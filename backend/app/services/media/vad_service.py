from pathlib import Path
import re
import subprocess
from typing import Any, Dict, List
import wave
import numpy as np
from app.services.media.ffmpeg_service import resolve_ffmpeg_binary


def _run_silero_vad(samples_16k: np.ndarray, sample_rate: int, min_silence_duration: float) -> List[List[float]]:
    """Run local Silero VAD (via faster-whisper's bundled ONNX SileroVADModel) on 16kHz audio."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    if len(samples_16k) == 0:
        return []

    opts = VadOptions(
        threshold=0.45,
        min_speech_duration_ms=250,
        min_silence_duration_ms=max(200, int(min_silence_duration * 1000)),
    )
    chunks = get_speech_timestamps(samples_16k, vad_options=opts, sampling_rate=sample_rate)
    return [
        [round(c["start"] / float(sample_rate), 3), round(c["end"] / float(sample_rate), 3)]
        for c in chunks
        if c["end"] > c["start"]
    ]


def detect_silence_and_speech_activity(
    wav_path: Path,
    noise_threshold_db: float = -35.0,
    min_silence_duration: float = 0.7,
) -> Dict[str, Any]:
    """
    Detect speech and silence intervals locally using Silero VAD (primary)
    supplemented by FFmpeg silencedetect & WAV RMS energy profiling.
    """
    with wave.open(str(wav_path), "rb") as wf:
        sample_rate = wf.getframerate()
        channels = wf.getnchannels()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1 and len(samples) > 0:
        samples = samples.reshape(-1, channels).mean(axis=1)
    total_duration = n_frames / float(sample_rate) if sample_rate > 0 else 0.0

    # 1. Silero VAD neural speech detection
    vad_engine = "silero_vad"
    speech_intervals: List[List[float]] = []
    silence_intervals: List[List[float]] = []
    try:
        samples_16k = samples
        sr_vad = sample_rate
        if sample_rate != 16000 and len(samples) > 0:
            target_len = max(1, int(round(len(samples) * 16000.0 / sample_rate)))
            samples_16k = np.interp(
                np.linspace(0, len(samples) - 1, num=target_len),
                np.linspace(0, len(samples) - 1, num=len(samples)),
                samples,
            ).astype(np.float32)
            sr_vad = 16000

        speech_intervals = _run_silero_vad(samples_16k, sr_vad, min_silence_duration)
        if speech_intervals:
            cursor = 0.0
            for sp_start, sp_end in speech_intervals:
                if sp_start > cursor + 0.05:
                    silence_intervals.append([round(cursor, 3), round(sp_start, 3)])
                cursor = max(cursor, sp_end)
            if total_duration > cursor + 0.05:
                silence_intervals.append([round(cursor, 3), round(total_duration, 3)])
    except Exception:
        vad_engine = "ffmpeg_silencedetect"

    # 2. FFmpeg acoustic silencedetect for non-speech / music-only / fallback coverage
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

    ff_silences: List[List[float]] = []
    for idx, s_start in enumerate(silence_starts):
        s_end = silence_ends[idx] if idx < len(silence_ends) else total_duration
        if s_end > s_start:
            ff_silences.append([round(s_start, 3), round(min(s_end, total_duration), 3)])

    audio_activity_intervals: List[List[float]] = []
    cursor = 0.0
    for s_start, s_end in ff_silences:
        if s_start > cursor + 0.05:
            audio_activity_intervals.append([round(cursor, 3), round(s_start, 3)])
        cursor = max(cursor, s_end)
    if total_duration > cursor + 0.05:
        audio_activity_intervals.append([round(cursor, 3), round(total_duration, 3)])

    if not silence_intervals:
        silence_intervals = ff_silences

    # Windowed RMS energy profile (0.5s hop)
    window_samples = max(1, int(sample_rate * 0.5))
    energy_profile: List[Dict[str, float]] = []
    for offset in range(0, len(samples), window_samples):
        chunk = samples[offset : offset + window_samples]
        if len(chunk) == 0:
            continue
        rms = float(np.sqrt(np.mean(chunk ** 2)))
        t = round(offset / float(sample_rate), 2)
        energy_profile.append({"time": t, "rms": round(rms, 5)})

    active_for_ratio = speech_intervals if speech_intervals else audio_activity_intervals
    speech_ratio = (
        sum(e - s for s, e in active_for_ratio) / total_duration
        if total_duration > 0
        else 0.0
    )

    return {
        "vad_engine": vad_engine,
        "total_duration": round(total_duration, 3),
        "silence_intervals": silence_intervals,
        "speech_intervals": speech_intervals,
        "audio_activity_intervals": audio_activity_intervals,
        "speech_ratio": round(speech_ratio, 3),
        "energy_summary": {
            "window_count": len(energy_profile),
            "mean_rms": round(float(np.mean([p["rms"] for p in energy_profile])) if energy_profile else 0.0, 5),
            "has_initial_audio_energy": bool(energy_profile and energy_profile[0]["rms"] > 0.005),
        },
    }
