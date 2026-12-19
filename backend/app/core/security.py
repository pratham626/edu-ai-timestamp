import hashlib
import os
import re
from pathlib import Path
from typing import Set

ALLOWED_VIDEO_EXTENSIONS: Set[str] = {".mp4", ".mov", ".mkv", ".avi", ".webm"}

ALLOWED_VIDEO_MIME_PREFIXES = (
    "video/",
    "application/octet-stream",
)


def sanitize_filename(filename: str) -> str:
    """Strip directory traversal and unsafe characters from uploaded filenames."""
    base = Path(filename).name
    cleaned = re.sub(r"[^A-Za-z0-9._\-() ]+", "_", base).strip()
    return cleaned or "video.mp4"


def validate_video_extension(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise ValueError(
            f"Unsupported video format '{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_VIDEO_EXTENSIONS))}"
        )
    return ext


def mask_secret(value: str | None) -> str:
    """Never expose raw API keys to the frontend."""
    if not value:
        return ""
    if len(value) <= 8:
        return "****"
    return f"{value[:4]}...{value[-4:]}"


def compute_file_sha256(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()
