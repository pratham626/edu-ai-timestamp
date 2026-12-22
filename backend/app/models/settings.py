from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AIProviderConfiguration(Base):
    """Persisted 100% local AI configuration (zero cloud providers)."""
    __tablename__ = "ai_provider_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, default="default")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Exact local inference priority: LM Studio -> llama.cpp -> Rule-Based
    local_provider_priority: Mapped[list] = mapped_column(
        JSON, default=lambda: ["lm_studio", "llama_cpp", "rule_based"]
    )
    lm_studio_base_url: Mapped[str] = mapped_column(String(256), default="http://127.0.0.1:1234")
    llama_cpp_base_url: Mapped[str] = mapped_column(String(256), default="http://127.0.0.1:8080")
    llama_cpp_model: Mapped[str] = mapped_column(String(256), default="qwen3-4b-instruct-q4_k_m.gguf")
    llama_cpp_model_path: Mapped[str] = mapped_column(String(512), default="")

    # Local Transcription (always local)
    transcription_provider: Mapped[str] = mapped_column(String(64), default="faster-whisper")
    transcription_model: Mapped[str] = mapped_column(String(128), default="base")

    # Primary Local LLM (lm_studio, llama_cpp, or rule_based)
    llm_provider: Mapped[str] = mapped_column(String(64), default="lm_studio")
    llm_model: Mapped[str] = mapped_column(String(128), default="qwen3-4b")

    # Local Visual Analysis (PySceneDetect + OpenCV)
    vision_provider: Mapped[str] = mapped_column(String(64), default="opencv_local")
    vision_model: Mapped[str] = mapped_column(String(128), default="opencv_local")

    # Language & Processing params
    default_language: Mapped[str] = mapped_column(String(32), default="auto")
    supported_languages: Mapped[list] = mapped_column(JSON, default=lambda: ["Hindi", "English", "Hinglish"])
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
            "model_version": "qwen3-4b-local-v1",
            "feedback_learning_enabled": True,
            "feedback_max_examples": 5,
            "feedback_require_validated": False,
            "feedback_min_relevance": 0.20,
            "feedback_holdout_min_samples": 5,
            "auto_lora_training_enabled": False,
        },
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
