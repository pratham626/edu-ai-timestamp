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

    # Excel workbook with Video Summary, Section Breakdown (INTRO/MAIN CONTENT/OUTRO), Topic Timestamps, Processing Status
    rx = client.get("/api/v1/exports/excel?mode=completed")
    assert rx.status_code == 200
    wb = openpyxl.load_workbook(BytesIO(rx.content))
    assert wb.sheetnames == ["Video Summary", "Section Breakdown", "Topic Timestamps", "Processing Status"]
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

    ws_sec = wb["Section Breakdown"]
    sec_headers = [c.value for c in ws_sec[1]]
    assert sec_headers == [
        "Video Name", "Video ID", "Section Type", "Topic Title",
        "Start Time", "End Time", "Duration", "AI Confidence",
    ]
    sec_types = [ws_sec.cell(row=r, column=3).value for r in range(2, ws_sec.max_row + 1)]
    assert sec_types == ["INTRO", "MAIN CONTENT", "MAIN CONTENT", "OUTRO"]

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


def test_delete_video_preserves_source_file_by_default(client, test_db, tmp_path):
    media_file = tmp_path / "keep_me.mp4"
    media_file.write_bytes(b"fake-video-content")
    v = _seed_completed_video(test_db, uid="VID-DEL-01", name="keep_me.mp4")
    v.storage_path = str(media_file)
    test_db.commit()

    rd = client.delete(f"/api/v1/videos/{v.id}")
    assert rd.status_code == 200
    body = rd.json()
    assert body["deleted"] is True
    assert body["source_file_deleted"] is False
    assert body["source_file_preserved"] is True
    assert media_file.exists()


def test_bulk_delete_videos_preserves_source_files_by_default(client, test_db, tmp_path):
    f1 = tmp_path / "bulk1.mp4"
    f2 = tmp_path / "bulk2.mp4"
    f1.write_bytes(b"v1")
    f2.write_bytes(b"v2")
    v1 = _seed_completed_video(test_db, uid="VID-BD-01", name="bulk1.mp4")
    v2 = _seed_completed_video(test_db, uid="VID-BD-02", name="bulk2.mp4")
    v1.storage_path = str(f1)
    v2.storage_path = str(f2)
    test_db.commit()

    res = client.post(
        "/api/v1/videos/delete-bulk",
        json={"video_ids": [v1.id, v2.id], "delete_source_files": False},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["deleted_count"] == 2
    assert body["source_files_deleted"] == 0
    assert body["source_files_preserved"] == 2
    assert f1.exists() and f2.exists()
