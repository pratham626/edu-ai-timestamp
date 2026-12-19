from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AIProviderConfiguration(Base):
    """Persisted 100% local AI provider configuration (no cloud API keys required)."""
    __tablename__ = "ai_provider_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, default="default")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Local Transcription
    transcription_provider: Mapped[str] = mapped_column(String(64), default="faster-whisper")
    transcription_model: Mapped[str] = mapped_column(String(128), default="base")

    # Local LLM (ollama or rule_based)
    llm_provider: Mapped[str] = mapped_column(String(64), default="ollama")
    llm_model: Mapped[str] = mapped_column(String(128), default="qwen2.5:7b")

    # Local Visual Analysis (opencv_local or ollama)
    vision_provider: Mapped[str] = mapped_column(String(64), default="opencv_local")
    vision_model: Mapped[str] = mapped_column(String(128), default="llava")

    # Language & Processing params
    default_language: Mapped[str] = mapped_column(String(32), default="auto")
    supported_languages: Mapped[list] = mapped_column(JSON, default=lambda: ["en", "hi", "hi-en"])
    processing_params: Mapped[dict] = mapped_column(
        JSON,
        default=lambda: {
            "vad_silence_threshold_db": -35,
            "min_silence_duration_sec": 0.7,
            "scene_threshold": 27.0,
            "max_vision_frames_per_video": 18,
            "confidence_review_threshold": 0.72,
            "batch_size": 25,
            "worker_concurrency": 2,
            "whisper_device": "auto",
            "ollama_base_url": "http://127.0.0.1:11434",
        },
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
