from io import BytesIO
from pathlib import Path
import pandas as pd


def test_dashboard_and_upload_and_pagination(client, sample_mp4):
    # Upload real MP4
    with open(sample_mp4, "rb") as f:
        resp = client.post(
            "/api/v1/imports/upload",
            files={"files": ("Class8_Photosynthesis.mp4", f, "video/mp4")},
            data={
                "class_name": "Class 8",
                "subject": "Science",
                "chapter": "Crop Production",
                "language": "en",
                "external_id": "EXT-001",
            },
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["uploaded_count"] == 1
    assert body["videos"][0]["video_uid"].startswith("VID-")

    # Reject unsupported file extension
    bad = client.post(
        "/api/v1/imports/upload",
        files={"files": ("malware.exe", BytesIO(b"MZ"), "application/octet-stream")},
    )
    assert bad.status_code == 400

    # Check paginated table & filters
    list_resp = client.get("/api/v1/videos?page=1&page_size=10&subject=Science")
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["total"] == 1
    assert list_data["items"][0]["external_id"] == "EXT-001"

    # Dashboard dynamic stats
    dash = client.get("/api/v1/dashboard/stats")
    assert dash.status_code == 200
    stats = dash.json()
    assert stats["total_videos"] == 1
    assert stats["pending_videos"] == 1


def test_csv_excel_and_folder_import(client, tmp_path, sample_mp4):
    # CSV import
    csv_path = tmp_path / "videos.csv"
    pd.DataFrame([
        {
            "Video ID": "CSV-101",
            "Video Filename": "lesson_1.mp4",
            "Class": "Class 9",
            "Subject": "Physics",
            "Chapter": "Motion",
            "Language": "hi",
            "Video Duration": "08:30",
        },
        {
            "Video ID": "CSV-102",
            "Video Filename": "bad_file.txt",
            "Class": "Class 9",
            "Subject": "Physics",
        },
    ]).to_csv(csv_path, index=False)

    with open(csv_path, "rb") as f:
        r_csv = client.post("/api/v1/imports/spreadsheet", files={"file": ("videos.csv", f, "text/csv")})
    assert r_csv.status_code == 200
    assert r_csv.json()["imported_count"] == 1
    assert r_csv.json()["skipped_count"] == 1

    # Excel import
    xlsx_path = tmp_path / "videos.xlsx"
    pd.DataFrame([
        {
            "Video ID": "XLS-201",
            "Video Filename": "lesson_2.mkv",
            "Class": "Class 10",
            "Subject": "Math",
            "Chapter": "Trigonometry",
            "Language": "hi-en",
            "Video Duration": 620,
        }
    ]).to_excel(xlsx_path, index=False)

    with open(xlsx_path, "rb") as f:
        r_xlsx = client.post("/api/v1/imports/spreadsheet", files={"file": ("videos.xlsx", f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert r_xlsx.status_code == 200
    assert r_xlsx.json()["imported_count"] == 1

    # Local folder import
    folder = tmp_path / "local_videos"
    folder.mkdir()
    (folder / "vid_a.mp4").write_bytes(sample_mp4.read_bytes())
    (folder / "vid_b.webm").write_bytes(b"dummy")
    (folder / "notes.pdf").write_bytes(b"ignore")

    r_folder = client.post(
        "/api/v1/imports/folder",
        json={"folder_path": str(folder), "default_class_name": "Class 7", "default_subject": "Biology"},
    )
    assert r_folder.status_code == 200
    assert r_folder.json()["discovered_files"] == 2
    assert r_folder.json()["imported_count"] == 2
