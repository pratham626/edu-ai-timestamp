from io import BytesIO
import json
import openpyxl
from app.models import AnalysisReport, Topic, Video


def _seed_completed_video(db, uid="VID-TEST01", name="Photosynthesis.mp4"):
    v = Video(
        video_uid=uid,
        external_id="EXT-100",
        filename=name,
        title="Class 8 Science - Photosynthesis",
        storage_path=f"/tmp/{name}",
        class_name="Class 8",
        subject="Science",
        chapter="Plant Nutrition",
        language="en",
        duration_seconds=600.0,
        processing_status="completed",
        review_status="requires_review",
        requires_review=True,
    )
    db.add(v)
    db.flush()
    rep = AnalysisReport(
        video_id=v.id,
        intro_start=0.0,
        intro_end=42.0,
        intro_duration=42.0,
        main_content_start=42.0,
        main_content_end=560.0,
        main_content_duration=518.0,
        outro_start=560.0,
        outro_end=600.0,
        outro_duration=40.0,
        effective_intro_start=0.0,
        effective_intro_end=42.0,
        effective_intro_duration=42.0,
        effective_main_start=42.0,
        effective_main_end=560.0,
        effective_main_duration=518.0,
        effective_outro_start=560.0,
        effective_outro_end=600.0,
        effective_outro_duration=40.0,
        overall_confidence=0.81,
        requires_manual_review=True,
    )
    db.add(rep)
    db.add(Topic(video_id=v.id, topic_number=1, title="Definition of Photosynthesis", start_time=42.0, end_time=135.0, duration=93.0, description="Meaning"))
    db.add(Topic(video_id=v.id, topic_number=2, title="Role of Chlorophyll", start_time=135.0, end_time=560.0, duration=425.0, description="Pigment"))
    db.commit()
    db.refresh(v)
    return v


def test_human_review_preserves_original_ai_baseline(client, test_db):
    v = _seed_completed_video(test_db)

    r = client.post(
        f"/api/v1/reviews/videos/{v.id}",
        json={
            "reviewer_name": "Dr. Sharma",
            "decision": "corrected",
            "notes": "Intro actually ended at 38s",
            "intro_start": 0.0,
            "intro_end": 38.0,
            "main_content_start": 38.0,
            "main_content_end": 560.0,
            "topics": [
                {"topic_number": 1, "title": "Photosynthesis Definition (Edited)", "start_time": 38.0, "end_time": 135.0, "description": "Updated"},
                {"topic_number": 2, "title": "Role of Chlorophyll", "start_time": 135.0, "end_time": 560.0, "description": "Pigment"},
            ],
        },
    )
    assert r.status_code == 200
    assert r.json()["review_status"] == "corrected"

    rep = client.get(f"/api/v1/videos/{v.id}/report").json()
    # Original AI boundaries must remain 0..42
    assert rep["ai_boundaries"]["intro"]["end_time"] == 42.0
    # Effective boundaries updated to 0..38
    assert rep["effective_boundaries"]["intro"]["end_time"] == 38.0
    assert rep["topics"][0]["title"] == "Photosynthesis Definition (Edited)"
    assert len(rep["revision_history"]) >= 1


def test_excel_3_sheets_csv_json_and_youtube_exports(client, test_db):
    v = _seed_completed_video(test_db)

    # 3-sheet Excel
    rx = client.get("/api/v1/exports/excel?mode=completed")
    assert rx.status_code == 200
    wb = openpyxl.load_workbook(BytesIO(rx.content))
    assert wb.sheetnames == ["Video Summary", "Topic Timestamps", "Processing Status"]
    ws1 = wb["Video Summary"]
    headers = [c.value for c in ws1[1]]
    for required_col in [
        "Video ID", "Video Name", "Detected Language", "Total Duration",
        "Intro Start", "Intro End", "Intro Duration",
        "Main Content Start", "Main Content End", "Main Content Duration",
        "Outro Start", "Outro End", "Outro Duration",
        "Processing Status", "Confidence Score", "Manual Review Required",
    ]:
        assert required_col in headers
    assert ws1.cell(row=2, column=1).value == "EXT-100"

    ws2 = wb["Topic Timestamps"]
    t_headers = [c.value for c in ws2[1]]
    assert t_headers == [
        "Video ID", "Video Name", "Topic Number", "Topic Title",
        "Start Time", "End Time", "Duration", "Description",
    ]

    # CSV, JSON, YouTube
    assert client.get("/api/v1/exports/csv?mode=completed").status_code == 200
    rj = client.get("/api/v1/exports/json?mode=completed")
    assert rj.status_code == 200
    assert len(json.loads(rj.content)) == 1

    ryt = client.get(f"/api/v1/exports/videos/{v.id}/youtube")
    assert ryt.status_code == 200
    assert "Introduction" in ryt.text
    assert "Definition of Photosynthesis" in ryt.text
