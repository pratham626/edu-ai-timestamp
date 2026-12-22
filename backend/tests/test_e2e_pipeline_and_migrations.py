from pathlib import Path
from alembic import command
from alembic.config import Config


def test_alembic_upgrade_head_on_fresh_sqlite(tmp_path, monkeypatch):
    db_file = tmp_path / "alembic_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(alembic_cfg, "head")
    assert db_file.exists()


def test_local_settings_and_runtime_status(client):
    r = client.get("/api/v1/settings/providers")
    assert r.status_code == 200
    body = r.json()
    assert body["local_runtime"]["mode"] == "100% Local-Only AI (Zero Cloud Providers)"
    assert body["local_runtime"]["ffmpeg_available"] is True
    assert body["local_runtime"]["faster_whisper_available"] is True
    assert body["local_runtime"]["silero_vad_available"] is True
    assert body["local_provider_priority"] == ["lm_studio", "llama_cpp", "rule_based"]
    assert "videos" in body["local_runtime"]["storage_paths"]
    assert "reports" in body["local_runtime"]["storage_paths"]

    upd = client.put(
        "/api/v1/settings/providers",
        json={"llm_provider": "rule_based", "processing_params": {"batch_size": 40}},
    )
    assert upd.status_code == 200
    assert upd.json()["llm_provider"] == "rule_based"
    assert upd.json()["processing_params"]["batch_size"] == 40


def test_end_to_end_local_pipeline_with_real_media_and_local_artifacts(client, sample_mp4, monkeypatch):
    monkeypatch.setenv("LOCAL_AI_PRIORITY", "rule_based")
    from app.core.config import get_settings
    get_settings.cache_clear()

    with open(sample_mp4, "rb") as f:
        up = client.post(
            "/api/v1/imports/upload",
            files={"files": ("Class8_Photosynthesis.mp4", f, "video/mp4")},
            data={"class_name": "Class 8", "subject": "Science", "language": "en"},
        )
    assert up.status_code == 200
    video_info = up.json()["videos"][0]
    video_id = video_info["id"]
    video_uid = video_info["video_uid"]
    assert 5.5 <= video_info["duration_seconds"] <= 6.5

    # Run full real local pipeline (FFmpeg + Silero VAD + faster-whisper + OpenCV + PySceneDetect + Rule-based fallback)
    proc_resp = client.post(f"/api/v1/videos/{video_id}/process?sync=true")
    assert proc_resp.status_code == 200
    assert proc_resp.json()["status"] == "completed"

    rep = client.get(f"/api/v1/videos/{video_id}/report").json()
    assert rep["video"]["processing_status"] == "completed"
    assert rep["effective_boundaries"]["main_content"]["duration"] > 0
    assert rep["validation_report"]["is_valid"] is True
    assert len(rep["revision_history"]) == 1

    # Verify local artifacts exist on disk (audio, transcript cache, report JSON, log file)
    cfg = get_settings()
    assert (cfg.audio_dir / f"{video_uid}.wav").exists()
    assert (cfg.transcripts_dir / f"{video_uid}.json").exists()
    assert (cfg.reports_dir / f"{video_uid}.json").exists()
    assert (cfg.logs_dir / f"{video_uid}.log").exists()

    # Reprocess without force_retranscribe must reuse cached transcript
    reproc = client.post(f"/api/v1/videos/{video_id}/process?sync=true")
    assert reproc.status_code == 200
    logs = client.get(f"/api/v1/batches/logs?video_id={video_id}").json()
    assert any("Reusing existing persisted transcript" in l["message"] for l in logs)

    # Check Dashboard reports processing speed & ETA
    dash = client.get("/api/v1/dashboard/stats").json()
    assert dash["completed_videos"] == 1
    assert dash["avg_processing_time_seconds"] > 0
    assert dash["processing_speed_videos_per_hour"] > 0
    assert dash["estimated_remaining_seconds"] == 0.0
    get_settings.cache_clear()
