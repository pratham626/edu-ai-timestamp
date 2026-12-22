from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from app.core.database import Base, get_db
from app.main import app
from app.models import (
    AnalysisReport,
    FeedbackApplication,
    Topic,
    Transcript,
    TranscriptSegment,
    UserCorrection,
    Video,
)
from app.services.ai import local_llm_manager
from app.services.ai.feedback_learning_engine import (
    detect_contradictions,
    retrieve_relevant_feedback,
)
from app.services.ai.lora_training_prep import check_hardware_compatibility
from app.services.evaluation.feedback_evaluator import evaluate_feedback_learning


def _seed_analyzed_video(
    db,
    *,
    uid: str,
    title: str,
    class_name: str,
    subject: str,
    language: str,
    medium: str,
    segments_data: list[dict],
    intro_end: float = 10.0,
    outro_start: float = 110.0,
    duration: float = 120.0,
):
    v = Video(
        video_uid=uid,
        filename=f"{uid}.mp4",
        title=title,
        storage_path=f"/tmp/{uid}.mp4",
        class_name=class_name,
        subject=subject,
        chapter=title,
        language=language,
        medium=medium,
        duration_seconds=duration,
        processing_status="completed",
        review_status="requires_review",
        requires_review=True,
    )
    db.add(v)
    db.flush()

    tx = Transcript(
        video_id=v.id,
        provider="faster-whisper",
        model_name="base",
        detected_language=language,
        full_text=" ".join(s["text"] for s in segments_data),
        word_count=sum(len(s["text"].split()) for s in segments_data),
        vad_silence_intervals=[],
        audio_duration_seconds=duration,
    )
    db.add(tx)
    db.flush()

    for idx, seg in enumerate(segments_data):
        db.add(
            TranscriptSegment(
                transcript_id=tx.id,
                segment_index=idx,
                start_time=seg["start_time"],
                end_time=seg["end_time"],
                text=seg["text"],
                classification_label=seg.get("label", "main_explanation"),
                classification_confidence=seg.get("conf", 0.72),
                classification_reason="Initial AI output",
            )
        )

    rep = AnalysisReport(
        video_id=v.id,
        intro_start=0.0 if intro_end > 0 else None,
        intro_end=intro_end if intro_end > 0 else None,
        intro_duration=intro_end,
        main_content_start=intro_end,
        main_content_end=outro_start,
        main_content_duration=outro_start - intro_end,
        outro_start=outro_start if outro_start < duration else None,
        outro_end=duration if outro_start < duration else None,
        outro_duration=(duration - outro_start) if outro_start < duration else 0.0,
        effective_intro_start=0.0 if intro_end > 0 else None,
        effective_intro_end=intro_end if intro_end > 0 else None,
        effective_intro_duration=intro_end,
        effective_main_start=intro_end,
        effective_main_end=outro_start,
        effective_main_duration=outro_start - intro_end,
        effective_outro_start=outro_start if outro_start < duration else None,
        effective_outro_end=duration if outro_start < duration else None,
        effective_outro_duration=(duration - outro_start) if outro_start < duration else 0.0,
        overall_confidence=0.72,
        requires_manual_review=True,
        pipeline_metadata={"llm_provider": "lm_studio_local", "model_used": "qwen3-4b", "model_weights_modified": False},
        ai_evidence={"feedback_examples_used": 0, "model_weights_modified": False},
    )
    db.add(rep)
    db.add(
        Topic(
            video_id=v.id,
            topic_number=1,
            title=f"{title} Overview",
            start_time=intro_end,
            end_time=outro_start,
            duration=outro_start - intro_end,
            source="ai",
            is_active=True,
        )
    )
    db.commit()
    db.refresh(v)
    return v


def test_correction_capture_and_persistence_across_restart(tmp_path):
    """Verify manual corrections save permanently in SQLite without overwriting AI baseline and survive restart."""
    db_file = tmp_path / "persistent_feedback.db"
    db_url = f"sqlite:///{db_file}"

    # Boot 1: analyze video and submit manual dashboard corrections
    eng1 = create_engine(db_url, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng1)
    Session1 = sessionmaker(autocommit=False, autoflush=False, bind=eng1)
    db1 = Session1()

    v1 = _seed_analyzed_video(
        db1,
        uid="VID-PLANT-01",
        title="Parts of a Plant",
        class_name="Class 5",
        subject="Science",
        language="English",
        medium="English",
        segments_data=[
            {"start_time": 0.0, "end_time": 12.0, "text": "The root absorbs water and minerals from the soil as shown in this labeled plant diagram.", "label": "lesson_introduction"},
            {"start_time": 12.0, "end_time": 100.0, "text": "The stem carries water upward to the leaves for photosynthesis.", "label": "main_explanation"},
            {"start_time": 100.0, "end_time": 120.0, "text": "Thank you students for watching today's Science lesson.", "label": "outro"},
        ],
        intro_end=12.0,
        outro_start=100.0,
        duration=120.0,
    )

    def _override1():
        try:
            yield db1
        finally:
            pass

    app.dependency_overrides[get_db] = _override1
    with TestClient(app) as tc1:
        res = tc1.post(
            f"/api/v1/reviews/videos/{v1.id}",
            json={
                "reviewer_name": "Prof. Mehta",
                "decision": "corrected",
                "correction_reason": "Teacher begins directly explaining plant diagram; no spoken intro.",
                "validation_status": "validated",
                "intro_start": 0.0,
                "intro_end": 0.0,
                "main_content_start": 0.0,
                "main_content_end": 100.0,
                "topics": [
                    {"topic_number": 1, "title": "Root Structure & Water Absorption", "start_time": 0.0, "end_time": 100.0, "description": "Diagram + root function"},
                ],
                "segment_corrections": [
                    {
                        "segment_index": 0,
                        "classification_label": "diagram_explanation",
                        "assigned_topic_number": 1,
                        "topic_name": "Root Structure & Water Absorption",
                    }
                ],
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["feedback_saved"] is True
        assert body["corrections_saved"] >= 3
        assert body["model_weights_modified"] is False

    app.dependency_overrides.clear()
    db1.close()
    eng1.dispose()

    # Boot 2: fresh engine & session (simulating app restart)
    eng2 = create_engine(db_url, connect_args={"check_same_thread": False})
    insp = inspect(eng2)
    assert "user_corrections" in insp.get_table_names()

    Session2 = sessionmaker(autocommit=False, autoflush=False, bind=eng2)
    db2 = Session2()

    def _override2():
        try:
            yield db2
        finally:
            pass

    app.dependency_overrides[get_db] = _override2
    with TestClient(app) as tc2:
        corrs_res = tc2.get("/api/v1/feedback/corrections").json()
        assert corrs_res["total"] >= 3
        fields = {c["field_name"] for c in corrs_res["items"]}
        assert "intro_timestamps" in fields
        assert "topic_alignment" in fields
        assert "category_classification" in fields

        # Verify original AI baseline is NEVER overwritten
        rep = tc2.get(f"/api/v1/videos/{v1.id}/report").json()
        assert rep["ai_boundaries"]["intro"]["end_time"] == 12.0
        assert rep["effective_boundaries"]["intro"]["duration"] == 0.0
        assert rep["transcript"]["segments"][0]["classification_label"] == "lesson_introduction"
        assert rep["transcript"]["segments"][0]["human_corrected_label"] == "diagram_explanation"

        # Status D must clearly distinguish feedback learning from actual fine-tuning
        summary = tc2.get("/api/v1/feedback/summary").json()
        assert summary["statuses"]["A_feedback_saved"]["completed"] is True
        assert summary["statuses"]["D_actual_model_fine_tuning_completed"]["completed"] is False
        assert "Weights Unchanged" in summary["statuses"]["D_actual_model_fine_tuning_completed"]["label"]
        assert summary["model_info"]["actual_fine_tuning_completed"] is False

    app.dependency_overrides.clear()
    db2.close()
    eng2.dispose()


def test_relevant_feedback_retrieval_exclusion_and_contradiction_detection(test_db):
    v_sci = _seed_analyzed_video(
        test_db,
        uid="VID-SCI-5",
        title="Plant Nutrition",
        class_name="Class 5",
        subject="Science",
        language="English",
        medium="English",
        segments_data=[{"start_time": 0.0, "end_time": 30.0, "text": "The root absorbs water and minerals from the soil.", "label": "lesson_introduction"}],
    )
    v_math = _seed_analyzed_video(
        test_db,
        uid="VID-MATH-10",
        title="Quadratic Equations",
        class_name="Class 10",
        subject="Mathematics",
        language="Hindi",
        medium="Hindi",
        segments_data=[{"start_time": 0.0, "end_time": 30.0, "text": "द्विघात समीकरण के मूल और विविक्तकर ज्ञात करना सीखें।", "label": "main_explanation"}],
    )

    c_valid = UserCorrection(
        video_id=v_sci.id,
        video_uid=v_sci.video_uid,
        video_name=v_sci.title,
        video_filename=v_sci.filename,
        video_duration=120.0,
        field_name="category_classification",
        correction_type="category_classification",
        original_ai_prediction={"label": "lesson_introduction"},
        corrected_value={"label": "diagram_explanation"},
        original_class="Class 5",
        corrected_class="Class 5",
        original_subject="Science",
        corrected_subject="Science",
        topic_name="Parts of a Plant",
        language="English",
        medium="English",
        transcript_excerpt="The root absorbs water from the soil and transports nutrients.",
        related_transcript="The root absorbs water from the soil and transports nutrients.",
        validation_status="validated",
        dataset_split="train",
    )
    c_pending = UserCorrection(
        video_id=v_sci.id,
        video_uid=v_sci.video_uid,
        video_name=v_sci.title,
        video_filename=v_sci.filename,
        video_duration=120.0,
        field_name="category_classification",
        correction_type="category_classification",
        original_ai_prediction={"label": "lesson_introduction"},
        corrected_value={"label": "examples"},
        original_class="Class 5",
        corrected_class="Class 5",
        original_subject="Science",
        corrected_subject="Science",
        topic_name="Leaves",
        language="English",
        medium="English",
        transcript_excerpt="Root hairs absorb water from moist soil.",
        related_transcript="Root hairs absorb water from moist soil.",
        validation_status="pending_validation",
        dataset_split="train",
    )
    c_unrelated = UserCorrection(
        video_id=v_math.id,
        video_uid=v_math.video_uid,
        video_name=v_math.title,
        video_filename=v_math.filename,
        video_duration=120.0,
        field_name="category_classification",
        correction_type="category_classification",
        original_ai_prediction={"label": "greeting"},
        corrected_value={"label": "main_explanation"},
        original_class="Class 10",
        corrected_class="Class 10",
        original_subject="Mathematics",
        corrected_subject="Mathematics",
        topic_name="Quadratic Equations",
        language="Hindi",
        medium="Hindi",
        transcript_excerpt="द्विघात समीकरण और बीजगणित के सूत्र।",
        related_transcript="द्विघात समीकरण और बीजगणित के सूत्र।",
        validation_status="validated",
        dataset_split="train",
    )
    test_db.add_all([c_valid, c_pending, c_unrelated])
    test_db.commit()

    matches = retrieve_relevant_feedback(
        test_db,
        video_metadata={"class_name": "Class 5", "subject": "Science", "language": "English", "medium": "English", "duration_seconds": 120.0},
        segments=[{"segment_index": 0, "start_time": 0.0, "end_time": 25.0, "text": "The root absorbs water from the soil very efficiently."}],
        max_examples=5,
        require_validated=False,
    )
    matched_ids = [m["correction_id"] for m in matches]
    assert c_valid.correction_id in matched_ids
    assert c_unrelated.correction_id not in matched_ids
    # Validated correction MUST outrank pending_validation
    assert matched_ids[0] == c_valid.correction_id

    # Strict validated-only excludes pending_validation
    strict_matches = retrieve_relevant_feedback(
        test_db,
        video_metadata={"class_name": "Class 5", "subject": "Science", "language": "English", "duration_seconds": 120.0},
        segments=[{"segment_index": 0, "start_time": 0.0, "end_time": 25.0, "text": "The root absorbs water from the soil."}],
        require_validated=True,
    )
    assert all(m["validation_status"] == "validated" for m in strict_matches)

    # Contradiction detection between two cross-video conflicting labels on equivalent text
    c_conflict = UserCorrection(
        video_id=v_math.id,
        video_uid="VID-SCI-5B",
        video_name="Plant Root",
        video_filename="root.mp4",
        video_duration=120.0,
        field_name="category_classification",
        correction_type="category_classification",
        original_ai_prediction={"label": "lesson_introduction"},
        corrected_value={"label": "greeting"},
        original_class="Class 5",
        corrected_class="Class 5",
        original_subject="Science",
        corrected_subject="Science",
        language="English",
        transcript_excerpt="The root absorbs water from the soil and transports nutrients.",
        related_transcript="The root absorbs water from the soil and transports nutrients.",
        validation_status="validated",
        dataset_split="train",
    )
    test_db.add(c_conflict)
    test_db.commit()

    conflicts = detect_contradictions(test_db, commit=True)
    assert len(conflicts) >= 2
    test_db.refresh(c_valid)
    test_db.refresh(c_conflict)
    assert c_valid.is_contradictory is True
    assert c_conflict.is_contradictory is True

    # Contradictory records are excluded by default from retrieval
    clean_matches = retrieve_relevant_feedback(
        test_db,
        video_metadata={"class_name": "Class 5", "subject": "Science", "language": "English", "duration_seconds": 120.0},
        segments=[{"segment_index": 0, "start_time": 0.0, "end_time": 25.0, "text": "The root absorbs water from the soil."}],
    )
    clean_ids = {m["correction_id"] for m in clean_matches}
    assert c_valid.correction_id not in clean_ids
    assert c_conflict.correction_id not in clean_ids


def test_qwen3_pipeline_receives_feedback_and_disabled_mode_works(client, test_db, sample_mp4, monkeypatch):
    """
    Verify full flow: Video 1 corrected -> Video 2 analyzed with local Qwen3 receives curated feedback context
    with current-evidence priority guardrails, AND feedback-disabled mode sends zero feedback.
    """
    v1 = _seed_analyzed_video(
        test_db,
        uid="VID-PLANT-SRC",
        title="Photosynthesis Roots",
        class_name="Class 5",
        subject="Science",
        language="English",
        medium="English",
        segments_data=[{"start_time": 0.0, "end_time": 20.0, "text": "Root hairs absorb soil water for plant nutrition.", "label": "lesson_introduction"}],
    )
    corr = UserCorrection(
        video_id=v1.id,
        video_uid=v1.video_uid,
        video_name=v1.title,
        video_filename=v1.filename,
        video_duration=120.0,
        field_name="intro_timestamps",
        correction_type="intro_boundary",
        original_ai_prediction={"start_time": 0.0, "end_time": 10.0},
        corrected_value={"start_time": 0.0, "end_time": 0.0},
        corrected_class="Class 5",
        corrected_subject="Science",
        topic_name="Plant Nutrition",
        language="English",
        medium="English",
        transcript_excerpt="Root hairs absorb soil water and explain photosynthesis diagram directly.",
        related_transcript="Root hairs absorb soil water and explain photosynthesis diagram directly.",
        correction_reason="Direct teaching from start; do not classify diagram speech as introduction.",
        validation_status="validated",
        dataset_split="train",
    )
    test_db.add(corr)
    test_db.commit()

    # Upload Video 2 via API and seed cached transcript so Whisper doesn't discard spoken root words
    with open(sample_mp4, "rb") as f:
        up = client.post(
            "/api/v1/imports/upload",
            files={"files": ("Class5_Science_PlantNutrition.mp4", f, "video/mp4")},
            data={"class_name": "Class 5", "subject": "Science", "chapter": "Plant Nutrition", "language": "English"},
        )
    assert up.status_code == 200
    v2_id = up.json()["videos"][0]["id"]
    v2_row = test_db.query(Video).filter(Video.id == v2_id).first()
    v2_row.medium = "English"
    tx2 = Transcript(
        video_id=v2_row.id,
        provider="faster-whisper",
        model_name="base",
        detected_language="English",
        full_text="Root hairs absorb water from soil and feed leaves.",
        word_count=9,
    )
    test_db.add(tx2)
    test_db.flush()
    test_db.add(
        TranscriptSegment(
            transcript_id=tx2.id,
            segment_index=0,
            start_time=0.0,
            end_time=6.0,
            text="Root hairs absorb water from soil and feed leaves.",
        )
    )
    test_db.commit()

    captured_prompts: list[str] = []

    def _mock_lm(model_name, system_prompt, user_prompt, base_url):
        captured_prompts.append(system_prompt)
        if "classifications" in system_prompt:
            return (
                {"classifications": [{"segment_index": 0, "label": "diagram_explanation", "confidence": 0.91, "reason": "Direct diagram explanation"}]},
                "qwen3-4b-instruct.gguf",
            )
        return (
            {"topics": [{"start_segment_index": 0, "end_segment_index": 0, "title": "Root Absorption", "description": "Soil water uptake", "confidence": 0.9}]},
            "qwen3-4b-instruct.gguf",
        )

    monkeypatch.setattr(local_llm_manager, "_invoke_lm_studio", _mock_lm)
    client.put("/api/v1/settings/providers", json={"llm_provider": "lm_studio", "llm_model": "qwen3-4b"})

    # 1. Analyze WITH feedback enabled
    p_on = client.post(f"/api/v1/videos/{v2_id}/process?sync=true&use_feedback=true")
    assert p_on.status_code == 200
    assert any(corr.correction_id in prompt for prompt in captured_prompts)
    assert any("NEVER copy timestamps" in prompt for prompt in captured_prompts)

    rep_on = client.get(f"/api/v1/videos/{v2_id}/report").json()
    assert rep_on["ai_evidence"]["feedback_examples_used"] >= 1
    assert rep_on["ai_evidence"]["model_weights_modified"] is False
    # Current Whisper segment timestamps stay grounded in current 6s video duration!
    assert rep_on["effective_boundaries"]["main_content"]["end_time"] <= 6.5

    test_db.refresh(corr)
    assert corr.reuse_count >= 1
    assert test_db.query(FeedbackApplication).filter(FeedbackApplication.video_id == v2_id).count() >= 1

    # 2. Analyze WITH feedback DISABLED -> works normally & injects zero feedback examples
    captured_prompts.clear()
    p_off = client.post(f"/api/v1/videos/{v2_id}/process?sync=true&use_feedback=false")
    assert p_off.status_code == 200
    assert all(corr.correction_id not in prompt for prompt in captured_prompts)
    rep_off = client.get(f"/api/v1/videos/{v2_id}/report").json()
    assert rep_off["ai_evidence"]["feedback_examples_used"] == 0


def test_holdout_evaluation_and_lora_dataset_prep_safety(client, test_db):
    # Train correction on Video A
    va = _seed_analyzed_video(
        test_db,
        uid="VID-TRAIN-A",
        title="Plant Stems",
        class_name="Class 5",
        subject="Science",
        language="English",
        medium="English",
        segments_data=[{"start_time": 0.0, "end_time": 25.0, "text": "The stem carries water from roots.", "label": "lesson_introduction"}],
        intro_end=8.0,
        duration=120.0,
    )
    # Holdout Video B (strictly isolated in holdout_validation split!)
    vb = _seed_analyzed_video(
        test_db,
        uid="VID-HOLD-B",
        title="Plant Leaves",
        class_name="Class 5",
        subject="Science",
        language="English",
        medium="English",
        segments_data=[{"start_time": 0.0, "end_time": 25.0, "text": "The root absorbs water from soil before reaching leaves.", "label": "lesson_introduction"}],
        intro_end=15.0,
        duration=120.0,
    )

    test_db.add_all([
        UserCorrection(
            video_id=va.id,
            video_uid=va.video_uid,
            video_name=va.title,
            video_filename=va.filename,
            video_duration=120.0,
            field_name="intro_timestamps",
            correction_type="intro_boundary",
            original_ai_prediction={"start_time": 0.0, "end_time": 8.0},
            corrected_value={"start_time": 0.0, "end_time": 0.0},
            corrected_class="Class 5",
            corrected_subject="Science",
            language="English",
            medium="English",
            transcript_excerpt="The root absorbs water from soil directly.",
            related_transcript="The root absorbs water from soil directly.",
            validation_status="validated",
            dataset_split="train",
        ),
        # Exact duplicate of above to test LoRA deduplication
        UserCorrection(
            video_id=va.id,
            video_uid=va.video_uid,
            video_name=va.title,
            video_filename=va.filename,
            video_duration=120.0,
            field_name="intro_timestamps",
            correction_type="intro_boundary",
            original_ai_prediction={"start_time": 0.0, "end_time": 8.0},
            corrected_value={"start_time": 0.0, "end_time": 0.0},
            corrected_class="Class 5",
            corrected_subject="Science",
            language="English",
            medium="English",
            transcript_excerpt="The root absorbs water from soil directly.",
            related_transcript="The root absorbs water from soil directly.",
            validation_status="validated",
            dataset_split="train",
        ),
        # Incomplete record (empty transcript excerpt) -> must be excluded from LoRA JSONL
        UserCorrection(
            video_id=va.id,
            video_uid=va.video_uid,
            video_name=va.title,
            video_filename=va.filename,
            video_duration=120.0,
            field_name="subject",
            correction_type="category_classification",
            original_ai_prediction="General",
            corrected_value="Science",
            transcript_excerpt="",
            validation_status="validated",
            dataset_split="train",
        ),
        UserCorrection(
            video_id=vb.id,
            video_uid=vb.video_uid,
            video_name=vb.title,
            video_filename=vb.filename,
            video_duration=120.0,
            field_name="category_classification",
            correction_type="category_classification",
            original_ai_prediction={"segment_index": 0, "label": "lesson_introduction"},
            corrected_value={"segment_index": 0, "label": "main_explanation"},
            corrected_class="Class 5",
            corrected_subject="Science",
            language="English",
            medium="English",
            transcript_excerpt="The root absorbs water from soil before reaching leaves.",
            validation_status="validated",
            dataset_split="holdout_validation",
        ),
    ])
    vb.analysis_report.effective_intro_start = None
    vb.analysis_report.effective_intro_end = None
    vb.analysis_report.effective_intro_duration = 0.0
    test_db.commit()

    # With min_samples=5, holdout_count=1 must honestly report "Not enough data"
    insufficient = evaluate_feedback_learning(test_db, min_samples=5, run_live_ab_comparison=False)
    assert insufficient["sufficient_data"] is False
    assert insufficient["status"] == "Not enough data"

    # With min_samples=1, full metrics + leakage isolation check work
    ev = client.post("/api/v1/feedback/evaluation/run", json={"tolerance_seconds": 5.0, "min_samples": 1, "run_live_ab_comparison": True}).json()
    assert ev["sufficient_data"] is True
    assert ev["leakage_free"] is True
    assert ev["holdout_sample_count"] == 1
    assert ev["original_ai_metrics"]["class_classification_accuracy"] == 100.0
    assert ev["after_feedback_metrics"] is not None

    # Edit & Reject correction preserves original prediction and history
    first_c = test_db.query(UserCorrection).first()
    p_edit = client.patch(
        f"/api/v1/feedback/corrections/{first_c.correction_id}",
        json={"correction_reason": "Edited reason", "validation_status": "validated"},
    )
    assert p_edit.status_code == 200
    assert p_edit.json()["original_ai_prediction"] == {"start_time": 0.0, "end_time": 8.0}
    assert len(p_edit.json()["edit_history"]) == 1

    # Hardware check + LoRA dataset preview + manual approval gating + export
    hw = check_hardware_compatibility()
    assert "total_ram_gb" in hw and "cuda_available" in hw

    prep = client.post("/api/v1/feedback/lora/prepare-preview").json()
    assert prep["train_sample_count"] >= 1
    assert prep["validation_sample_count"] == 1
    assert prep["duplicates_removed"] >= 1
    assert prep["incomplete_excluded"] >= 1

    bad_exp = client.post("/api/v1/feedback/lora/export", json={"name": "Unapproved", "approved_by_user": False})
    assert bad_exp.status_code == 400

    good_exp = client.post("/api/v1/feedback/lora/export", json={"name": "Approved Test DS", "approved_by_user": True})
    assert good_exp.status_code == 200
    ds_body = good_exp.json()
    assert ds_body["model_weights_modified"] is False
    assert ds_body["actual_fine_tuning_completed"] is False
    assert Path(ds_body["train_file_path"]).exists()
    assert Path(ds_body["validation_file_path"]).exists()

    # Optional LoRA trigger respects hardware safety and leaves Qwen3 weights unmodified
    train_res = client.post("/api/v1/feedback/lora/train").json()
    if not hw["can_train_locally"]:
        assert train_res["started"] is False
    assert train_res["actual_fine_tuning_completed"] is False
    assert train_res["model_weights_modified"] is False
