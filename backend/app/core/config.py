from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings strictly enforcing 100% local-only AI execution."""

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "EduStamp AI (Local-Only Edition)"
    APP_ENV: str = "local"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"
    SECRET_KEY: str = "local-edustamp-key"

    # Local-only AI inference priority: LM Studio -> llama.cpp -> Rule-Based Engine
    LOCAL_AI_PRIORITY: str = "lm_studio,llama_cpp,rule_based"
    LM_STUDIO_BASE_URL: str = "http://127.0.0.1:1234"
    LM_STUDIO_MODEL: str = "qwen3-4b"
    LLAMA_CPP_BASE_URL: str = "http://127.0.0.1:8080"
    LLAMA_CPP_MODEL: str = "qwen3-4b-instruct-q4_k_m.gguf"
    LLAMA_CPP_MODEL_PATH: str = ""

    # SQLite default; PostgreSQL optional local upgrade via DATABASE_URL
    DATABASE_URL: str = "sqlite:///./edustamp_dev.db"

    # Optional local Celery/Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    # Local Storage Folders (all videos, audio, transcripts, reports, logs stay on disk)
    STORAGE_BACKEND: str = "local"
    LOCAL_STORAGE_PATH: str = "./storage"
    VIDEOS_DIR: str = ""
    AUDIO_DIR: str = ""
    TRANSCRIPTS_DIR: str = ""
    REPORTS_DIR: str = ""
    LOGS_DIR: str = ""
    FRAMES_DIR: str = ""
    EXPORTS_DIR: str = ""
    TRAINING_DATASETS_DIR: str = ""
    MAX_UPLOAD_SIZE_MB: int = 4096

    FFMPEG_PATH: str = ""
    FFPROBE_PATH: str = ""
    FFMPEG_TIMEOUT_SECONDS: int = 600

    # Local Speech Transcription & Silero VAD
    TRANSCRIPTION_PROVIDER: str = "faster-whisper"
    WHISPER_MODEL_SIZE: str = "base"
    WHISPER_DEVICE: str = "auto"
    WHISPER_COMPUTE_TYPE: str = "auto"

    # Local Visual Analysis (PySceneDetect + OpenCV)
    VISION_PROVIDER: str = "opencv_local"

    DEFAULT_BATCH_SIZE: int = 25
    DEFAULT_WORKER_CONCURRENCY: int = 2
    MAX_RETRIES: int = 2

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def local_ai_priority_list(self) -> List[str]:
        return [p.strip() for p in self.LOCAL_AI_PRIORITY.split(",") if p.strip()]

    def _resolve_dir(self, override: str, default_sub: str) -> Path:
        root = Path(self.LOCAL_STORAGE_PATH)
        p = Path(override) if override.strip() else (root / default_sub)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def storage_root(self) -> Path:
        path = Path(self.LOCAL_STORAGE_PATH)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def videos_dir(self) -> Path:
        return self._resolve_dir(self.VIDEOS_DIR, "videos")

    @property
    def audio_dir(self) -> Path:
        return self._resolve_dir(self.AUDIO_DIR, "audio")

    @property
    def transcripts_dir(self) -> Path:
        return self._resolve_dir(self.TRANSCRIPTS_DIR, "transcripts")

    @property
    def reports_dir(self) -> Path:
        return self._resolve_dir(self.REPORTS_DIR, "reports")

    @property
    def logs_dir(self) -> Path:
        return self._resolve_dir(self.LOGS_DIR, "logs")

    @property
    def frames_dir(self) -> Path:
        return self._resolve_dir(self.FRAMES_DIR, "frames")

    @property
    def exports_dir(self) -> Path:
        return self._resolve_dir(self.EXPORTS_DIR, "exports")

    @property
    def training_datasets_dir(self) -> Path:
        return self._resolve_dir(self.TRAINING_DATASETS_DIR, "training_datasets")


@lru_cache()
def get_settings() -> Settings:
    return Settings()
