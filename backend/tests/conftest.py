import os
from pathlib import Path
import subprocess
import sys
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app.core.database import Base, get_db
from app.main import app
from app.services.media.ffmpeg_service import resolve_ffmpeg_binary


@pytest.fixture()
def test_db(tmp_path):
    db_path = tmp_path / "test_edustamp.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.fixture()
def client(test_db, tmp_path, monkeypatch):
    storage_dir = tmp_path / "storage"
    monkeypatch.setenv("LOCAL_STORAGE_PATH", str(storage_dir))
    for sub in ("VIDEOS_DIR", "AUDIO_DIR", "TRANSCRIPTS_DIR", "REPORTS_DIR", "LOGS_DIR", "FRAMES_DIR", "EXPORTS_DIR"):
        monkeypatch.setenv(sub, str(storage_dir / sub.replace("_DIR", "").lower()))
    from app.core.config import get_settings
    get_settings.cache_clear()

    def override_get_db():
        try:
            yield test_db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()
    get_settings.cache_clear()


@pytest.fixture()
def sample_mp4(tmp_path) -> Path:
    """Create a real 6-second MP4 video with an audio track (tone + silence) using FFmpeg."""
    ffmpeg_bin = resolve_ffmpeg_binary()
    out_mp4 = tmp_path / "sample_lesson.mp4"
    # 2s tone + 2s silence + 2s tone on top of changing color bars so PySceneDetect + VAD see real media events
    cmd = [
        ffmpeg_bin,
        "-y",
        "-f", "lavfi", "-i", "testsrc=duration=6:size=320x240:rate=15",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
        "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono:d=2",
        "-f", "lavfi", "-i", "sine=frequency=660:duration=2",
        "-filter_complex", "[1:a][2:a][3:a]concat=n=3:v=0:a=1[aout]",
        "-map", "0:v",
        "-map", "[aout]",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-shortest",
        str(out_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, f"Failed to synthesize test video: {proc.stderr}"
    return out_mp4
