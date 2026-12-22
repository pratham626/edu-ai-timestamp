from app.services.media.ffmpeg_service import extract_audio_wav, probe_media_metadata
from app.services.media.scene_service import analyze_video_scenes_and_frames
from app.services.media.vad_service import detect_silence_and_speech_activity


def test_ffmpeg_probe_extract_vad_and_scenedetect(sample_mp4, tmp_path):
    meta = probe_media_metadata(sample_mp4)
    assert 5.5 <= meta["duration_seconds"] <= 6.5
    assert meta["has_audio"] is True
    assert meta["resolution"] == "320x240"

    wav_out = tmp_path / "extracted.wav"
    audio_info = extract_audio_wav(sample_mp4, wav_out)
    assert wav_out.exists()
    assert 5.5 <= audio_info["wav_duration_seconds"] <= 6.5

    vad = detect_silence_and_speech_activity(wav_out, noise_threshold_db=-35.0, min_silence_duration=0.7)
    assert vad["vad_engine"] == "silero_vad"
    assert len(vad["silence_intervals"]) >= 1
    assert len(vad["audio_activity_intervals"]) >= 1

    frames_dir = tmp_path / "frames"
    scene_res = analyze_video_scenes_and_frames(sample_mp4, frames_dir, scene_threshold=27.0, max_frames=8)
    assert scene_res["scene_count"] >= 1
    assert len(scene_res["frames"]) >= 1
