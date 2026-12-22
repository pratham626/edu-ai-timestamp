from app.services.ai.llm_classifier import classify_transcript_segments, generate_topics_from_segments
from app.services.ai.transcription import transcribe_audio
from app.services.ai.vision_analyzer import classify_keyframes_with_vision


def test_local_llm_unavailable_falls_back_gracefully_to_rule_based_engine():
    # Closed local ports simulate neither LM Studio nor llama.cpp running
    segs = [
        {"segment_index": 0, "start_time": 0.0, "end_time": 8.0, "text": "Hello everyone, welcome to our Science class."},
        {"segment_index": 1, "start_time": 8.0, "end_time": 50.0, "text": "Photosynthesis is defined as the process by which plants make food."},
        {"segment_index": 2, "start_time": 50.0, "end_time": 90.0, "text": "For example, green leaves contain chlorophyll."},
        {"segment_index": 3, "start_time": 90.0, "end_time": 110.0, "text": "Thank you for watching, please subscribe."},
    ]
    classified, meta = classify_transcript_segments(
        segments=segs,
        video_metadata={"title": "Photosynthesis", "duration_seconds": 110.0},
        provider="lm_studio",
        model_name="qwen3-4b",
        lm_studio_base_url="http://127.0.0.1:59991",
        llama_cpp_base_url="http://127.0.0.1:59992",
    )
    assert meta["fallback_used"] is True
    assert meta["provider_used"] == "rule_based"
    assert classified[0]["classification_label"] in ("greeting", "welcome_message")
    assert classified[1]["classification_label"] == "main_explanation"
    assert classified[2]["classification_label"] == "examples"
    assert classified[3]["classification_label"] == "outro"


def test_direct_teaching_opening_not_classified_as_intro():
    segs = [
        {"segment_index": 0, "start_time": 0.0, "end_time": 30.0, "text": "Photosynthesis is defined as the process by which green plants convert sunlight into glucose."},
        {"segment_index": 1, "start_time": 30.0, "end_time": 60.0, "text": "Chlorophyll absorbs light energy in the leaves."},
    ]
    classified, _ = classify_transcript_segments(
        segments=segs,
        video_metadata={"title": "Direct Start", "duration_seconds": 60.0},
        provider="rule_based",
    )
    assert classified[0]["classification_label"] == "main_explanation"


def test_local_topic_anchoring_and_opencv_vision(tmp_path):
    segs = [
        {"segment_index": 0, "start_time": 10.0, "end_time": 35.0, "text": "Photosynthesis is defined as light food conversion.", "classification_label": "main_explanation"},
        {"segment_index": 1, "start_time": 36.5, "end_time": 75.0, "text": "Now let us examine the role of chlorophyll in leaves.", "classification_label": "main_explanation"},
    ]
    topics = generate_topics_from_segments(
        segs,
        main_start=10.0,
        main_end=75.0,
        video_metadata={"title": "Photosynthesis"},
        provider="rule_based",
        scenes=[{"start_time": 0.0, "end_time": 35.5}, {"start_time": 35.5, "end_time": 75.0}],
        silence_intervals=[[35.0, 36.5]],
    )
    assert len(topics) >= 1
    assert topics[0]["start_time"] == 10.0
    assert topics[-1]["end_time"] == 75.0

    dummy_img = tmp_path / "f.jpg"
    dummy_img.write_bytes(b"fake")
    frames = classify_keyframes_with_vision(
        frames=[
            {"frame_index": 1, "timestamp": 1.0, "image_path": str(dummy_img), "brightness": 10.0, "contrast": 5.0, "edge_density": 0.01, "motion_score": 2.0, "is_dark_frame": True},
            {"frame_index": 2, "timestamp": 40.0, "image_path": str(dummy_img), "brightness": 210.0, "contrast": 60.0, "edge_density": 0.08, "motion_score": 3.0, "is_dark_frame": False},
        ],
        duration_seconds=80.0,
        provider="opencv_local",
    )
    assert frames[0]["visual_label"] == "opening_animation"
    assert frames[1]["visual_label"] == "educational_diagram"
    assert frames[1]["is_teaching_visual"] is True


def test_faster_whisper_transcribes_wav_via_numpy_without_pyav_metadata_errors(sample_mp4, tmp_path):
    from app.services.media.ffmpeg_service import extract_audio_wav
    wav_path = tmp_path / "fw_test.wav"
    extract_audio_wav(sample_mp4, wav_path)
    res = transcribe_audio(wav_path=wav_path, provider="faster-whisper", model_name="base", language="en")
    assert "faster-whisper" in res["provider"]
    assert isinstance(res["segments"], list)
