from typing import Any, Dict, Optional
from sqlalchemy.orm import Session
from app.core.config import Settings, get_settings
from app.models.settings import AIProviderConfiguration
from app.services.ai.local_llm_manager import (
    ALLOWED_LOCAL_PROVIDERS,
    DEFAULT_LOCAL_PRIORITY,
    check_llama_cpp_status,
    check_lm_studio_status,
)


def detect_compute_device(preferred: str = "auto") -> tuple[str, str]:
    """Detect whether NVIDIA CUDA GPU is available for faster-whisper; fallback cleanly to CPU."""
    pref = (preferred or "auto").lower()
    if pref == "cpu":
        return "cpu", "int8"

    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16"
    except Exception:
        pass

    return "cpu", "int8"


def get_local_runtime_status(
    settings: Optional[Settings] = None,
    lm_studio_url: Optional[str] = None,
    llama_cpp_url: Optional[str] = None,
    llama_cpp_model_path: Optional[str] = None,
) -> Dict[str, Any]:
    cfg = settings or get_settings()
    device, compute_type = detect_compute_device(cfg.WHISPER_DEVICE)

    ffmpeg_ok = False
    try:
        from app.services.media.ffmpeg_service import resolve_ffmpeg_binary
        resolve_ffmpeg_binary()
        ffmpeg_ok = True
    except Exception:
        pass

    fw_ok = False
    silero_ok = False
    try:
        import faster_whisper  # noqa: F401
        from faster_whisper.vad import get_speech_timestamps  # noqa: F401
        fw_ok = True
        silero_ok = True
    except Exception:
        pass

    lm_status = check_lm_studio_status(lm_studio_url or cfg.LM_STUDIO_BASE_URL)
    llama_status = check_llama_cpp_status(
        llama_cpp_url or cfg.LLAMA_CPP_BASE_URL,
        model_path=llama_cpp_model_path or cfg.LLAMA_CPP_MODEL_PATH,
    )

    return {
        "mode": "100% Local-Only AI (Zero Cloud Providers)",
        "ffmpeg_available": ffmpeg_ok,
        "faster_whisper_available": fw_ok,
        "silero_vad_available": silero_ok,
        "compute_device": device,
        "compute_type": compute_type,
        "lm_studio": lm_status,
        "llama_cpp": llama_status,
        "rule_based_ready": True,
        "storage_paths": {
            "videos": str(cfg.videos_dir),
            "audio": str(cfg.audio_dir),
            "transcripts": str(cfg.transcripts_dir),
            "reports": str(cfg.reports_dir),
            "logs": str(cfg.logs_dir),
            "frames": str(cfg.frames_dir),
            "exports": str(cfg.exports_dir),
        },
    }


def get_active_provider_config(db: Optional[Session] = None) -> Dict[str, Any]:
    settings = get_settings()
    row = None
    if db is not None:
        row = db.query(AIProviderConfiguration).filter(AIProviderConfiguration.is_active == True).first()

    if row:
        llm_p = row.llm_provider if row.llm_provider in ALLOWED_LOCAL_PROVIDERS else "lm_studio"
        tx_p = row.transcription_provider if row.transcription_provider in ("faster-whisper", "whisperx") else "faster-whisper"
        priority = [p for p in (row.local_provider_priority or []) if p in ALLOWED_LOCAL_PROVIDERS]
        if not priority:
            priority = settings.local_ai_priority_list or DEFAULT_LOCAL_PRIORITY
        default_params = {
            "vad_silence_threshold_db": -35,
            "min_silence_duration_sec": 0.7,
            "scene_threshold": 27.0,
            "max_vision_frames_per_video": 18,
            "confidence_review_threshold": 0.72,
            "batch_size": settings.DEFAULT_BATCH_SIZE,
            "worker_concurrency": settings.DEFAULT_WORKER_CONCURRENCY,
            "whisper_device": settings.WHISPER_DEVICE,
            "model_version": "qwen3-4b-local-v1",
            "feedback_learning_enabled": True,
            "feedback_max_examples": 5,
            "feedback_require_validated": False,
            "feedback_min_relevance": 0.20,
            "feedback_holdout_min_samples": 5,
            "auto_lora_training_enabled": False,
        }
        default_params.update(row.processing_params or {})
        return {
            "local_provider_priority": priority,
            "lm_studio_base_url": row.lm_studio_base_url or settings.LM_STUDIO_BASE_URL,
            "llama_cpp_base_url": row.llama_cpp_base_url or settings.LLAMA_CPP_BASE_URL,
            "llama_cpp_model": row.llama_cpp_model or settings.LLAMA_CPP_MODEL,
            "llama_cpp_model_path": row.llama_cpp_model_path or settings.LLAMA_CPP_MODEL_PATH,
            "transcription_provider": tx_p,
            "transcription_model": row.transcription_model,
            "llm_provider": llm_p,
            "llm_model": row.llm_model or settings.LM_STUDIO_MODEL,
            "vision_provider": "opencv_local",
            "vision_model": "opencv_local",
            "default_language": row.default_language,
            "supported_languages": row.supported_languages or ["Hindi", "English", "Hinglish"],
            "processing_params": default_params,
        }

    return {
        "local_provider_priority": settings.local_ai_priority_list or DEFAULT_LOCAL_PRIORITY,
        "lm_studio_base_url": settings.LM_STUDIO_BASE_URL,
        "llama_cpp_base_url": settings.LLAMA_CPP_BASE_URL,
        "llama_cpp_model": settings.LLAMA_CPP_MODEL,
        "llama_cpp_model_path": settings.LLAMA_CPP_MODEL_PATH,
        "transcription_provider": settings.TRANSCRIPTION_PROVIDER,
        "transcription_model": settings.WHISPER_MODEL_SIZE,
        "llm_provider": "lm_studio",
        "llm_model": settings.LM_STUDIO_MODEL,
        "vision_provider": "opencv_local",
        "vision_model": "opencv_local",
        "default_language": "auto",
        "supported_languages": ["Hindi", "English", "Hinglish"],
        "processing_params": {
            "vad_silence_threshold_db": -35,
            "min_silence_duration_sec": 0.7,
            "scene_threshold": 27.0,
            "max_vision_frames_per_video": 18,
            "confidence_review_threshold": 0.72,
            "batch_size": settings.DEFAULT_BATCH_SIZE,
            "worker_concurrency": settings.DEFAULT_WORKER_CONCURRENCY,
            "whisper_device": settings.WHISPER_DEVICE,
            "model_version": "qwen3-4b-local-v1",
            "feedback_learning_enabled": True,
            "feedback_max_examples": 5,
            "feedback_require_validated": False,
            "feedback_min_relevance": 0.20,
            "feedback_holdout_min_samples": 5,
            "auto_lora_training_enabled": False,
        },
    }
