import json
from pathlib import Path
from app.models import Video


def test_batch_lifecycle_start_pause_resume_retry_cancel(client, test_db):
    # Seed 5 pending videos
    ids = []
    for i in range(5):
        v = Video(
            video_uid=f"VID-BATCH-{i}",
            filename=f"v_{i}.mp4",
            storage_path=f"/tmp/v_{i}.mp4",
            processing_status="pending",
        )
        test_db.add(v)
        test_db.flush()
        ids.append(v.id)
    test_db.commit()

    # Create batch with batch_size=2 (ensuring not all videos queue at once)
    rb = client.post(
        "/api/v1/batches",
        json={"name": "Scale Test Batch", "video_ids": ids, "batch_size": 2, "worker_concurrency": 2},
    )
    assert rb.status_code == 200
    batch_id = rb.json()["id"]

    # Mock Celery .delay + broker check so no Redis server is required for unit test
    from app.workers import tasks
    original_delay = tasks.process_single_video_task.delay
    original_probe = tasks.is_redis_broker_reachable
    tasks.is_redis_broker_reachable = lambda: True
    tasks.process_single_video_task.delay = lambda job_id: type("Res", (), {"id": f"celery-{job_id}"})()
    try:
        rs = client.post(f"/api/v1/batches/{batch_id}/start")
        assert rs.status_code == 200
        assert rs.json()["queued_jobs"] == 2

        rp = client.post(f"/api/v1/batches/{batch_id}/pause")
        assert rp.status_code == 200
        assert rp.json()["status"] == "paused"

        rres = client.post(f"/api/v1/batches/{batch_id}/resume")
        assert rres.status_code == 200
        assert rres.json()["resumed_jobs"] == 2

        rc = client.post(f"/api/v1/batches/{batch_id}/cancel-pending")
        assert rc.status_code == 200
        assert rc.json()["cancelled_jobs"] >= 2
    finally:
        tasks.process_single_video_task.delay = original_delay
        tasks.is_redis_broker_reachable = original_probe


def test_bulk_process_endpoint_queues_pending_and_failed(client, test_db):
    for i in range(3):
        test_db.add(Video(
            video_uid=f"VID-BULK-{i}",
            filename=f"bulk_{i}.mp4",
            storage_path=f"/tmp/bulk_{i}.mp4",
            processing_status="failed" if i == 2 else "pending",
        ))
    test_db.commit()

    from app.workers import tasks
    original_delay = tasks.process_single_video_task.delay
    original_probe = tasks.is_redis_broker_reachable
    tasks.is_redis_broker_reachable = lambda: True
    tasks.process_single_video_task.delay = lambda job_id: type("Res", (), {"id": f"celery-{job_id}"})()
    try:
        r = client.post("/api/v1/videos/process-bulk", json={"include_pending": True, "include_failed": True, "batch_size": 10})
        assert r.status_code == 200
        data = r.json()
        assert data["total_targeted"] == 3
        assert data["queued_jobs"] == 3
    finally:
        tasks.process_single_video_task.delay = original_delay
        tasks.is_redis_broker_reachable = original_probe


def test_50_video_accuracy_evaluation_endpoint(client):
    # Construct 50 diverse ground-truth videos & matching predictions to verify evaluation metrics
    gt = []
    preds = []
    scenarios = ["no_intro", "long_intro", "animated_intro", "direct_teaching", "no_spoken_outro"]
    languages = ["en", "hi", "hi-en"]
    subjects = ["Science", "Mathematics", "History", "Physics", "Biology"]

    for i in range(50):
        scen = scenarios[i % len(scenarios)]
        dur = 300.0 + (i % 5) * 120.0
        intro_s, intro_e = (None, None) if scen in ("no_intro", "direct_teaching") else (0.0, 45.0 if scen == "long_intro" else 18.0)
        m_s = intro_e or 0.0
        outro_s, outro_e = (None, None) if scen == "no_spoken_outro" else (dur - 25.0, dur)
        m_e = outro_s or dur

        gt.append({
            "external_id": f"GT-{i:03d}",
            "filename": f"eval_{i:03d}.mp4",
            "language": languages[i % len(languages)],
            "subject": subjects[i % len(subjects)],
            "duration_seconds": dur,
            "scenario": scen,
            "intro_start": intro_s,
            "intro_end": intro_e,
            "main_content_start": m_s,
            "main_content_end": m_e,
            "outro_start": outro_s,
            "outro_end": outro_e,
            "topics": [
                {"title": "Topic A", "start_time": m_s, "end_time": (m_s + m_e) / 2},
                {"title": "Topic B", "start_time": (m_s + m_e) / 2, "end_time": m_e},
            ],
        })
        preds.append({
            "external_id": f"GT-{i:03d}",
            "intro_start": intro_s,
            "intro_end": (intro_e + 1.5) if intro_e is not None else None,
            "main_content_start": m_s + (1.5 if intro_e is not None else 0.0),
            "main_content_end": m_e,
            "outro_start": outro_s,
            "outro_end": outro_e,
            "requires_manual_review": (i % 10 == 0),
            "topics": [
                {"title": "Topic A", "start_time": m_s, "end_time": (m_s + m_e) / 2},
                {"title": "Topic B", "start_time": (m_s + m_e) / 2, "end_time": m_e},
            ],
        })

    resp = client.post(
        "/api/v1/evaluation/run",
        json={"ground_truth": gt, "predictions": preds, "use_database_predictions": False, "tolerance_seconds": 5.0},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["evaluated_videos"] == 50
    assert data["minimum_50_videos_met"] is True
    assert data["metrics"]["topic_boundary_accuracy_percent"] == 100.0
    assert data["metrics"]["manual_review_percent"] == 10.0
    assert "guarantees of accuracy" in data["disclaimer"].lower()
