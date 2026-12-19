from pathlib import Path
from typing import BinaryIO, Optional
import uuid
from app.core.config import Settings, get_settings
from app.core.security import sanitize_filename, validate_video_extension


class LocalStorageAdapter:
    """Strictly local storage manager for original videos, audio, transcripts, reports, logs, and frames."""

    def __init__(self, settings: Optional[Settings] = None):
        cfg = settings or get_settings()
        self.root_dir = cfg.storage_root.resolve()
        self.videos_dir = cfg.videos_dir.resolve()
        self.audio_dir = cfg.audio_dir.resolve()
        self.transcripts_dir = cfg.transcripts_dir.resolve()
        self.reports_dir = cfg.reports_dir.resolve()
        self.logs_dir = cfg.logs_dir.resolve()
        self.frames_dir = cfg.frames_dir.resolve()
        self.exports_dir = cfg.exports_dir.resolve()

    def save_upload(self, file_obj: BinaryIO, filename: str, max_bytes: int) -> tuple[str, int]:
        safe_name = sanitize_filename(filename)
        validate_video_extension(safe_name)
        target_name = f"{uuid.uuid4().hex[:12]}_{safe_name}"
        target_path = (self.videos_dir / target_name).resolve()

        total_bytes = 0
        chunk_size = 1024 * 1024
        with open(target_path, "wb") as out_f:
            while chunk := file_obj.read(chunk_size):
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    out_f.close()
                    target_path.unlink(missing_ok=True)
                    raise ValueError(f"Uploaded file exceeds limit of {max_bytes // (1024 * 1024)} MB")
                out_f.write(chunk)

        return str(target_path), total_bytes

    def resolve_local_path(self, storage_path: str) -> Path:
        p = Path(storage_path)
        if not p.is_absolute():
            p = (self.root_dir / storage_path).resolve()
        return p

    def exists(self, storage_path: str) -> bool:
        return self.resolve_local_path(storage_path).exists()


def get_storage_adapter(settings: Optional[Settings] = None) -> LocalStorageAdapter:
    return LocalStorageAdapter(settings)
