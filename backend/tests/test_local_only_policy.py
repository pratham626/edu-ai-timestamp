import pytest
from app.core.exceptions import LocalOnlyPolicyError
from app.services.ai import local_llm_manager
from app.services.ai.llm_classifier import classify_transcript_segments
from app.services.media.ffmpeg_service import extract_audio_wav
from app.services.media.vad_service import detect_silence_and_speech_activity


def test_cloud_providers_and_external_urls_strictly_blocked(client):
    for bad_provider in ("gemini", "groq", "openai", "anthropic", "ollama"):
        r = client.put("/api/v1/settings/providers", json={"llm_provider": bad_provider})
        assert r.status_code == 400

    for bad_url in ("https://api.openai.com", "https://generativelanguage.googleapis.com", "https://api.groq.com"):
        r_lm = client.put("/api/v1/settings/providers", json={"lm_studio_base_url": bad_url})
        assert r_lm.status_code == 400
        r_lc = client.put("/api/v1/settings/providers", json={"llama_cpp_base_url": bad_url})
        assert r_lc.status_code == 400

    with pytest.raises(LocalOnlyPolicyError):
        local_llm_manager.assert_local_only_url("https://api.groq.com/openai/v1")


def test_silero_vad_runs_locally_on_wav(sample_mp4, tmp_path):
    wav_path = tmp_path / "vad_check.wav"
    extract_audio_wav(sample_mp4, wav_path)
    vad = detect_silence_and_speech_activity(wav_path)
    assert vad["vad_engine"] == "silero_vad"
    assert vad["total_duration"] > 5.0
    # Synthetic sine wave correctly shows 0 human speech intervals and >=2 acoustic activity intervals
    assert len(vad["audio_activity_intervals"]) >= 2

    # Also test Silero VAD on real spoken audio if present in local storage
    from pathlib import Path
    real_wavs = list((Path(__file__).resolve().parents[1] / "storage" / "audio").glob("*.wav"))
    if real_wavs:
        real_vad = detect_silence_and_speech_activity(real_wavs[0])
        assert real_vad["vad_engine"] == "silero_vad"
        assert len(real_vad["speech_intervals"]) >= 1


def test_lm_studio_primary_with_qwen3_think_stripping(monkeypatch):
    def _mock_lm(model_name, system_prompt, user_prompt, base_url):
        assert base_url == "http://127.0.0.1:1234"
        return (
            {
                "classifications": [
                    {"segment_index": 0, "label": "greeting", "confidence": 0.92, "reason": "Opening greeting"},
                    {"segment_index": 1, "label": "main_explanation", "confidence": 0.96, "reason": "Concept definition"},
                ]
            },
            "qwen3-4b-instruct.gguf",
        )

    monkeypatch.setattr(local_llm_manager, "_invoke_lm_studio", _mock_lm)

    segs = [
        {"segment_index": 0, "start_time": 0.0, "end_time": 4.0, "text": "Namaste students."},
        {"segment_index": 1, "start_time": 4.0, "end_time": 25.0, "text": "Photosynthesis is plants making food."},
    ]
    classified, meta = classify_transcript_segments(
        segments=segs,
        video_metadata={"title": "Photosynthesis", "duration_seconds": 25.0},
        provider="lm_studio",
        model_name="qwen3-4b",
        priority_chain=["lm_studio", "llama_cpp", "rule_based"],
    )
    assert meta["provider_used"] == "lm_studio"
    assert meta["model_used"] == "qwen3-4b-instruct.gguf"
    assert meta["fallback_used"] is False
    assert classified[0]["classification_label"] == "greeting"
    assert classified[1]["classification_label"] == "main_explanation"


def test_lm_studio_down_switches_to_llama_cpp_secondary(monkeypatch):
    def _lm_down(*args, **kwargs):
        raise ConnectionError("LM Studio not running on 127.0.0.1:1234")

    def _mock_llama_cpp(model_name, system_prompt, user_prompt, base_url, model_path=""):
        assert base_url == "http://127.0.0.1:8080"
        return (
            {
                "classifications": [
                    {"segment_index": 0, "label": "main_explanation", "confidence": 0.91, "reason": "Direct teaching"},
                ]
            },
            "qwen3-4b-instruct-q4_k_m.gguf",
        )

    monkeypatch.setattr(local_llm_manager, "_invoke_lm_studio", _lm_down)
    monkeypatch.setattr(local_llm_manager, "_invoke_llama_cpp", _mock_llama_cpp)

    segs = [{"segment_index": 0, "start_time": 0.0, "end_time": 20.0, "text": "Force equals mass times acceleration."}]
    classified, meta = classify_transcript_segments(
        segments=segs,
        video_metadata={"title": "Physics", "duration_seconds": 20.0},
        provider="lm_studio",
        priority_chain=["lm_studio", "llama_cpp", "rule_based"],
    )
    assert meta["provider_used"] == "llama_cpp"
    assert meta["fallback_used"] is True
    assert classified[0]["classification_label"] == "main_explanation"


def test_qwen3_think_block_extraction():
    raw = '<think>Let me analyze the transcript carefully.</think>\n```json\n{"classifications": [{"segment_index": 0, "label": "main_explanation"}]}\n```'
    parsed = local_llm_manager._extract_json_block(raw)
    assert parsed["classifications"][0]["label"] == "main_explanation"
