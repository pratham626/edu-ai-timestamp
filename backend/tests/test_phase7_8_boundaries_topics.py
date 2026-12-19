from app.services.pipeline.boundary_detector import detect_boundaries
from app.services.pipeline.validator import validate_timeline


def test_direct_teaching_from_start_no_intro_no_outro():
    segs = [
        {"segment_index": 0, "start_time": 0.2, "end_time": 45.0, "text": "Photosynthesis is the process...", "classification_label": "main_explanation", "classification_confidence": 0.94},
        {"segment_index": 1, "start_time": 45.0, "end_time": 120.0, "text": "Let us see an example...", "classification_label": "examples", "classification_confidence": 0.91},
    ]
    res = detect_boundaries(
        duration_seconds=120.0,
        classified_segments=segs,
        vad_result={"silence_intervals": []},
        scene_result={"scenes": [{"start_time": 0.0, "end_time": 120.0}]},
        classified_frames=[],
    )
    assert res["intro"] is None
    assert res["outro"] is None
    assert res["main_content"]["start_time"] == 0.0
    assert res["main_content"]["end_time"] == 120.0

    val = validate_timeline(120.0, res, [], {"has_audio": True, "audio_duration_seconds": 120.0})
    assert val["is_valid"] is True


def test_music_only_intro_and_spoken_outro():
    # First 18 seconds are music/logo before first teaching speech
    segs = [
        {"segment_index": 0, "start_time": 18.0, "end_time": 260.0, "text": "Welcome to chapter 3, Newton's Laws...", "classification_label": "main_explanation", "classification_confidence": 0.92},
        {"segment_index": 1, "start_time": 260.0, "end_time": 295.0, "text": "To summarize today's class, thank you!", "classification_label": "summary", "classification_confidence": 0.90},
    ]
    frames = [
        {"timestamp": 2.0, "visual_label": "company_logo", "is_teaching_visual": False},
        {"timestamp": 10.0, "visual_label": "opening_animation", "is_teaching_visual": False},
        {"timestamp": 285.0, "visual_label": "closing_screen", "is_teaching_visual": False},
    ]
    res = detect_boundaries(
        duration_seconds=300.0,
        classified_segments=segs,
        vad_result={"silence_intervals": [[17.4, 18.0], [259.6, 260.4]]},
        scene_result={"scenes": [{"start_time": 0.0, "end_time": 18.0}, {"start_time": 18.0, "end_time": 260.0}, {"start_time": 260.0, "end_time": 300.0}]},
        classified_frames=frames,
    )
    assert res["intro"]["start_time"] == 0.0
    assert res["intro"]["end_time"] == 18.0
    assert res["main_content"]["start_time"] == 18.0
    assert res["main_content"]["end_time"] == 260.0
    assert res["outro"]["start_time"] == 260.0
    assert res["outro"]["end_time"] == 300.0

    val = validate_timeline(300.0, res, [], {"has_audio": True, "audio_duration_seconds": 300.0})
    assert val["is_valid"] is True
    assert val["av_synchronized"] is True


def test_validator_catches_overlap_and_exceeding_duration():
    bad_boundaries = {
        "intro": {"start_time": 0.0, "end_time": 30.0},
        "main_content": {"start_time": 25.0, "end_time": 150.0},
        "outro": None,
    }
    val = validate_timeline(120.0, bad_boundaries, [], {"has_audio": True, "audio_duration_seconds": 120.0})
    assert val["is_valid"] is False
    assert any("Overlap" in e for e in val["errors"])
    assert any("exceeds" in e for e in val["errors"])
