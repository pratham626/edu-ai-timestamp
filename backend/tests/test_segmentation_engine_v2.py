from app.services.ai import local_llm_manager
from app.services.ai.llm_classifier import classify_transcript_segments, generate_topics_from_segments
from app.services.pipeline.boundary_detector import detect_boundaries
from app.services.pipeline.validator import validate_timeline


def test_priority1_intro_with_topic_preview_and_recap():
    segs = [
        {"segment_index": 0, "start_time": 0.0, "end_time": 4.0, "text": "Hello everyone."},
        {"segment_index": 1, "start_time": 4.0, "end_time": 12.0, "text": "My name is Rahul and I am your Physics teacher."},
        {"segment_index": 2, "start_time": 12.0, "end_time": 24.0, "text": "In the last class we learned about velocity and displacement."},
        {"segment_index": 3, "start_time": 24.0, "end_time": 38.0, "text": "In this video we will cover Newton's laws, derivation, and numerical problems."},
        {"segment_index": 4, "start_time": 38.0, "end_time": 180.0, "text": "Acceleration is defined as the rate of change of velocity."},
    ]
    classified, _ = classify_transcript_segments(segs, {"duration_seconds": 180.0}, provider="rule_based")
    assert classified[0]["classification_label"] == "greeting"
    assert classified[1]["classification_label"] == "teacher_introduction"
    assert classified[2]["classification_label"] == "previous_recap"
    assert classified[3]["classification_label"] == "topic_preview"
    assert classified[4]["classification_label"] == "main_explanation"

    res = detect_boundaries(
        duration_seconds=180.0,
        classified_segments=classified,
        vad_result={"silence_intervals": []},
        scene_result={"scenes": []},
        classified_frames=[],
    )
    assert res["intro"]["start_time"] == 0.0
    assert res["intro"]["end_time"] == 38.0
    assert res["main_content"]["start_time"] == 38.0
    assert res["outro"] is None


def test_priority2_contiguous_semantic_subdivisions_and_no_scene_only_splits():
    segs = [
        {"segment_index": 0, "start_time": 10.0, "end_time": 55.0, "text": "Momentum is defined as the product of mass and velocity."},
        {"segment_index": 1, "start_time": 56.5, "end_time": 110.0, "text": "The formula for force is F equals mass times acceleration."},
        {"segment_index": 2, "start_time": 112.0, "end_time": 165.0, "text": "Let us take an example of a moving cricket ball."},
        {"segment_index": 3, "start_time": 167.0, "end_time": 230.0, "text": "Numerical problem 1: calculate the force if mass is 5 kg and acceleration is 4."},
        {"segment_index": 4, "start_time": 232.0, "end_time": 290.0, "text": "Practice exercise: solve these questions in your workbook."},
    ]
    # Include a random scene cut at 30s that must NOT trigger an arbitrary split
    topics = generate_topics_from_segments(
        main_segments=segs,
        main_start=10.0,
        main_end=290.0,
        video_metadata={"title": "Laws of Motion", "language": "English"},
        provider="rule_based",
        scenes=[{"start_time": 10.0, "end_time": 30.0}, {"start_time": 30.0, "end_time": 290.0}],
        silence_intervals=[],
    )
    assert len(topics) >= 4
    # Titles should describe educational content type cleanly
    titles_joined = " | ".join(t["title"] for t in topics)
    assert "Definition" in titles_joined
    assert "Formula" in titles_joined
    assert "Numerical Problem" in titles_joined
    assert "Exercise" in titles_joined

    # Strictly contiguous: ZERO gaps and ZERO overlaps!
    assert topics[0]["start_time"] == 10.0
    assert topics[-1]["end_time"] == 290.0
    for i in range(len(topics) - 1):
        assert topics[i]["end_time"] == topics[i + 1]["start_time"]

    val = validate_timeline(
        duration_seconds=300.0,
        boundaries={
            "intro": {"start_time": 0.0, "end_time": 10.0},
            "main_content": {"start_time": 10.0, "end_time": 290.0},
            "outro": {"start_time": 290.0, "end_time": 300.0},
        },
        topics=topics,
        media_metadata={"has_audio": True, "audio_duration_seconds": 300.0},
    )
    assert val["is_valid"] is True


def test_priority3_final_numerical_not_outro_and_homework_is_outro():
    segs = [
        {"segment_index": 0, "start_time": 0.0, "end_time": 120.0, "text": "Work is defined as force times displacement."},
        {"segment_index": 1, "start_time": 120.0, "end_time": 210.0, "text": "Therefore substitute the values in the formula and calculate the answer is 50 Joules."},
        {"segment_index": 2, "start_time": 210.0, "end_time": 235.0, "text": "Today we covered work and energy. Please complete these homework assignment questions at home."},
        {"segment_index": 3, "start_time": 235.0, "end_time": 250.0, "text": "Thank you for watching, see you in the next lecture."},
    ]
    classified, _ = classify_transcript_segments(segs, {"duration_seconds": 250.0}, provider="rule_based")
    # Final numerical solution MUST stay in main_content!
    assert classified[1]["classification_label"] == "main_explanation"
    # Homework & goodbye belong to outro
    assert classified[2]["classification_label"] in ("homework", "summary")
    assert classified[3]["classification_label"] == "outro"

    res = detect_boundaries(
        duration_seconds=250.0,
        classified_segments=classified,
        vad_result={"silence_intervals": []},
        scene_result={"scenes": []},
        classified_frames=[],
    )
    assert res["intro"] is None
    assert res["main_content"]["end_time"] == 210.0
    assert res["outro"]["start_time"] == 210.0
    assert res["outro"]["end_time"] == 250.0


def test_qwen3_topic_chunking_and_contiguity_stitching(monkeypatch):
    def _mock_lm(model_name, system_prompt, user_prompt, base_url):
        assert "derivations" in system_prompt.lower()
        assert "numerical" in system_prompt.lower()
        return (
            {
                "topics": [
                    {"start_segment_index": 0, "end_segment_index": 0, "title": "Definition of Inertia", "description": "Meaning", "confidence": 0.9},
                    {"start_segment_index": 1, "end_segment_index": 2, "title": "Newton's Second Law & Formula", "description": "F=ma", "confidence": 0.92},
                ]
            },
            "qwen3-4b",
        )

    monkeypatch.setattr(local_llm_manager, "_invoke_lm_studio", _mock_lm)
    segs = [
        {"segment_index": 0, "start_time": 5.0, "end_time": 40.0, "text": "Inertia is resistance to change."},
        {"segment_index": 1, "start_time": 42.0, "end_time": 90.0, "text": "F equals m times a."},
        {"segment_index": 2, "start_time": 92.0, "end_time": 150.0, "text": "Derivation steps for F=ma."},
    ]
    topics = generate_topics_from_segments(
        main_segments=segs,
        main_start=5.0,
        main_end=150.0,
        video_metadata={"title": "Force", "language": "English"},
        provider="lm_studio",
        priority_chain=["lm_studio", "rule_based"],
    )
    assert len(topics) == 2
    assert topics[0]["start_time"] == 5.0
    assert topics[0]["end_time"] == 42.0
    assert topics[1]["start_time"] == 42.0  # Gap-free stitch!
    assert topics[1]["end_time"] == 150.0
