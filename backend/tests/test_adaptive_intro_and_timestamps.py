from app.services.ai.llm_classifier import classify_transcript_segments
from app.services.pipeline.boundary_detector import detect_boundaries


def test_short_video_with_3s_inline_greeting_word_split():
    segs = [
        {
            "segment_index": 0,
            "start_time": 0.0,
            "end_time": 30.0,
            "text": "Hello students Photosynthesis is defined as plants making food using sunlight.",
            "words_json": [
                {"word": "Hello", "start": 0.0, "end": 1.1},
                {"word": "students", "start": 1.2, "end": 2.6},
                {"word": "Photosynthesis", "start": 3.0, "end": 4.2},
                {"word": "is", "start": 4.3, "end": 4.5},
                {"word": "defined", "start": 4.6, "end": 5.2},
                {"word": "as", "start": 5.3, "end": 5.5},
            ],
        }
    ]
    classified, _ = classify_transcript_segments(segs, {"duration_seconds": 30.0}, provider="rule_based")
    res = detect_boundaries(
        duration_seconds=30.0,
        classified_segments=classified,
        vad_result={"silence_intervals": []},
        scene_result={"scenes": []},
        classified_frames=[],
    )
    # Adaptive 3.0s split strictly from Whisper word-level timestamp — no fixed rule!
    assert res["intro"]["start_time"] == 0.0
    assert res["intro"]["end_time"] == 3.0
    assert res["main_content"]["start_time"] == 3.0
    assert res["outro"] is None
    assert res["section_details"]["intro"]["detection_status"] == "detected"
    assert res["section_details"]["outro"]["detection_status"] == "not_detected"
    assert any("Word-level" in e for e in res["section_details"]["intro"]["evidence"])


def test_medium_video_multi_section_intro_with_previous_recap_and_no_outro():
    segs = [
        {"segment_index": 0, "start_time": 0.0, "end_time": 8.0, "text": "Hello everyone, good morning."},
        {"segment_index": 1, "start_time": 8.0, "end_time": 22.0, "text": "Welcome to our Class 8 Science academy channel."},
        {"segment_index": 2, "start_time": 22.0, "end_time": 38.0, "text": "My name is Anita and I am your Science teacher."},
        {"segment_index": 3, "start_time": 38.0, "end_time": 55.0, "text": "In the last class we learned about plant cells."},
        {"segment_index": 4, "start_time": 55.0, "end_time": 68.4, "text": "Today we will learn the role of chlorophyll."},
        {
            "segment_index": 5,
            "start_time": 68.4,
            "end_time": 600.0,
            "text": "Chlorophyll is defined as the green pigment that absorbs sunlight.",
            "words_json": [
                {"word": "Chlorophyll", "start": 68.6, "end": 69.5},
                {"word": "is", "start": 69.6, "end": 69.8},
            ],
        },
    ]
    classified, _ = classify_transcript_segments(segs, {"duration_seconds": 600.0}, provider="rule_based")
    assert classified[3]["classification_label"] == "previous_recap"
    assert classified[5]["classification_label"] == "main_explanation"

    # Unrelated mid-video scene cuts must NOT invent boundaries
    res = detect_boundaries(
        duration_seconds=600.0,
        classified_segments=classified,
        vad_result={"silence_intervals": [[180.0, 182.0]]},
        scene_result={"scenes": [{"start_time": 120.0, "end_time": 300.0}]},
        classified_frames=[],
    )
    assert res["intro"]["start_time"] == 0.0
    assert res["intro"]["end_time"] == 68.6  # Anchored to Whisper word timestamp!
    assert res["main_content"]["start_time"] == 68.6
    assert res["main_content"]["end_time"] == 600.0
    assert res["outro"] is None
    assert res["section_details"]["outro"]["detection_status"] == "not_detected"
    assert res["section_details"]["intro"]["confidence"] > 0.7


def test_extended_intro_beyond_50_percent_flagged_uncertain():
    segs = [
        {"segment_index": 0, "start_time": 0.0, "end_time": 30.0, "text": "Hello everyone, welcome to this course."},
        {"segment_index": 1, "start_time": 30.0, "end_time": 65.0, "text": "In the previous lesson we reviewed basic terms and today we will learn objectives."},
        {"segment_index": 2, "start_time": 65.0, "end_time": 120.0, "text": "Force is defined as mass multiplied by acceleration."},
    ]
    classified, _ = classify_transcript_segments(segs, {"duration_seconds": 120.0}, provider="rule_based")
    res = detect_boundaries(
        duration_seconds=120.0,
        classified_segments=classified,
        vad_result={"silence_intervals": []},
        scene_result={"scenes": []},
        classified_frames=[],
    )
    assert res["intro"]["end_time"] == 65.0
    assert res["section_details"]["intro"]["uncertain"] is True
    assert res["requires_manual_review"] is True


def test_no_intro_direct_teaching_marks_not_detected():
    segs = [
        {"segment_index": 0, "start_time": 0.0, "end_time": 90.0, "text": "Newton's second law is defined as force equals mass times acceleration."},
    ]
    classified, _ = classify_transcript_segments(segs, {"duration_seconds": 90.0}, provider="rule_based")
    res = detect_boundaries(
        duration_seconds=90.0,
        classified_segments=classified,
        vad_result={"silence_intervals": []},
        scene_result={"scenes": []},
        classified_frames=[],
    )
    assert res["intro"] is None
    assert res["section_details"]["intro"]["detection_status"] == "not_detected"
    assert res["main_content"]["start_time"] == 0.0
    assert res["main_content"]["end_time"] == 90.0


def test_long_multi_hour_video_adaptive_boundaries():
    total = 7830.0  # 02:10:30
    segs = [
        {"segment_index": 0, "start_time": 0.0, "end_time": 14.0, "text": "Namaste students, welcome to today's complete lecture."},
        {"segment_index": 1, "start_time": 14.0, "end_time": 7800.0, "text": "Thermodynamics is defined as the branch of physics dealing with heat and work."},
        {"segment_index": 2, "start_time": 7800.0, "end_time": 7830.0, "text": "Thank you for watching, see you in the next lecture."},
    ]
    classified, _ = classify_transcript_segments(segs, {"duration_seconds": total}, provider="rule_based")
    res = detect_boundaries(
        duration_seconds=total,
        classified_segments=classified,
        vad_result={"silence_intervals": []},
        scene_result={"scenes": []},
        classified_frames=[],
    )
    assert res["intro"]["end_time"] == 14.0
    assert res["main_content"]["start_time"] == 14.0
    assert res["main_content"]["end_time"] == 7800.0
    assert res["outro"]["start_time"] == 7800.0
    assert res["outro"]["end_time"] == 7830.0
