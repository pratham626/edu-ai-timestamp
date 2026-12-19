from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings for 100% local zero-paid-API execution."""

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "EduStamp AI (Local Edition)"
    APP_ENV: str = "local"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"
    SECRET_KEY: str = "local-edustamp-key"

    # SQLite default; PostgreSQL optional upgrade via DATABASE_URL
    DATABASE_URL: str = "sqlite:///./edustamp_dev.db"

    # Optional Celery/Redis (unused in local worker-pool mode unless Redis is running)
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    # Configurable local storage directories
    STORAGE_BACKEND: str = "local"
    LOCAL_STORAGE_PATH: str = "./storage"
    VIDEOS_DIR: str = ""
    AUDIO_DIR: str = ""
    TRANSCRIPTS_DIR: str = ""
    REPORTS_DIR: str = ""
    LOGS_DIR: str = ""
    FRAMES_DIR: str = ""
    EXPORTS_DIR: str = ""
    MAX_UPLOAD_SIZE_MB: int = 4096

    FFMPEG_PATH: str = ""
    FFPROBE_PATH: str = ""
    FFMPEG_TIMEOUT_SECONDS: int = 600

    # Local AI Providers (zero paid cloud APIs)
    TRANSCRIPTION_PROVIDER: str = "faster-whisper"
    WHISPER_MODEL_SIZE: str = "base"
    WHISPER_DEVICE: str = "auto"  # auto, cpu, cuda
    WHISPER_COMPUTE_TYPE: str = "auto"  # auto, int8, float16

    LLM_PROVIDER: str = "ollama"  # ollama or rule_based (auto-falls back to rule_based if Ollama unavailable)
    LLM_MODEL: str = "qwen2.5:7b"
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"

    VISION_PROVIDER: str = "opencv_local"  # opencv_local or ollama
    VISION_MODEL: str = "llava"

    DEFAULT_BATCH_SIZE: int = 25
    DEFAULT_WORKER_CONCURRENCY: int = 2
    MAX_RETRIES: int = 2

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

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


@lru_cache()
def get_settings() -> Settings:
    return Settings()
