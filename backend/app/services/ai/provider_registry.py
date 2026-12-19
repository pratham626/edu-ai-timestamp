from typing import Any, Dict, List, Optional
import httpx
from sqlalchemy.orm import Session
from app.core.config import Settings, get_settings
from app.models.settings import AIProviderConfiguration


def detect_compute_device(preferred: str = "auto") -> tuple[str, str]:
    """Detect whether NVIDIA CUDA GPU is available for faster-whisper; fallback cleanly to CPU."""
    pref = (preferred or "auto").lower()
    if pref == "cpu":
        return "cpu", "int8"

    try:
        import ctranslate2
        cuda_count = ctranslate2.get_cuda_device_count()
        if cuda_count > 0:
            return "cuda", "float16"
    except Exception:
        pass

    if pref == "cuda":
        # Requested CUDA explicitly; check again and fallback safely
        return "cpu", "int8"
    return "cpu", "int8"


def check_ollama_status(base_url: Optional[str] = None, timeout_sec: float = 0.6) -> Dict[str, Any]:
    """Probe localhost Ollama daemon without making any external network requests."""
    url = (base_url or get_settings().OLLAMA_BASE_URL).rstrip("/")
    try:
        with httpx.Client(timeout=timeout_sec) as client:
            r = client.get(f"{url}/api/tags")
            if r.status_code == 200:
                models = [m.get("name") for m in r.json().get("models", []) if m.get("name")]
                return {"available": True, "url": url, "models": models}
    except Exception:
        pass
    return {"available": False, "url": url, "models": []}


def get_local_runtime_status(settings: Optional[Settings] = None) -> Dict[str, Any]:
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
    try:
        import faster_whisper  # noqa: F401
        fw_ok = True
    except Exception:
        pass

    ollama_info = check_ollama_status(cfg.OLLAMA_BASE_URL)
    return {
        "mode": "100% Local (Zero Paid APIs)",
        "ffmpeg_available": ffmpeg_ok,
        "faster_whisper_available": fw_ok,
        "compute_device": device,
        "compute_type": compute_type,
        "ollama_available": ollama_info["available"],
        "ollama_url": ollama_info["url"],
        "ollama_models": ollama_info["models"],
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
        # Normalize any legacy cloud provider selections automatically to local providers
        llm_p = row.llm_provider if row.llm_provider in ("ollama", "rule_based") else "ollama"
        vis_p = row.vision_provider if row.vision_provider in ("opencv_local", "ollama") else "opencv_local"
        tx_p = row.transcription_provider if row.transcription_provider in ("faster-whisper", "whisperx") else "faster-whisper"
        return {
            "transcription_provider": tx_p,
            "transcription_model": row.transcription_model,
            "llm_provider": llm_p,
            "llm_model": row.llm_model,
            "vision_provider": vis_p,
            "vision_model": row.vision_model,
            "default_language": row.default_language,
            "supported_languages": row.supported_languages or ["en", "hi", "hi-en"],
            "processing_params": row.processing_params or {},
        }

    return {
        "transcription_provider": settings.TRANSCRIPTION_PROVIDER,
        "transcription_model": settings.WHISPER_MODEL_SIZE,
        "llm_provider": settings.LLM_PROVIDER,
        "llm_model": settings.LLM_MODEL,
        "vision_provider": settings.VISION_PROVIDER,
        "vision_model": settings.VISION_MODEL,
        "default_language": "auto",
        "supported_languages": ["en", "hi", "hi-en"],
        "processing_params": {
            "vad_silence_threshold_db": -35,
            "min_silence_duration_sec": 0.7,
            "scene_threshold": 27.0,
            "max_vision_frames_per_video": 18,
            "confidence_review_threshold": 0.72,
            "batch_size": settings.DEFAULT_BATCH_SIZE,
            "worker_concurrency": settings.DEFAULT_WORKER_CONCURRENCY,
            "whisper_device": settings.WHISPER_DEVICE,
            "ollama_base_url": settings.OLLAMA_BASE_URL,
        },
    }
