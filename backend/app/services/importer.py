from pathlib import Path
from typing import Any, BinaryIO, Dict, List, Optional
import pandas as pd
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.security import ALLOWED_VIDEO_EXTENSIONS, compute_file_sha256, sanitize_filename, validate_video_extension
from app.models import Video, VideoBatch
from app.services.media.ffmpeg_service import probe_media_metadata
from app.services.storage import get_storage_adapter


COLUMN_ALIASES = {
    "video_id": ["video_id", "video id", "external_id", "id"],
    "filename": ["filename", "video_filename", "video filename", "file_name", "video name", "file_path", "path"],
    "title": ["title", "video_title", "video name"],
    "class_name": ["class", "class_name", "grade", "standard"],
    "subject": ["subject", "course"],
    "chapter": ["chapter", "unit", "module"],
    "language": ["language", "lang"],
    "duration_seconds": ["duration", "video_duration", "duration_seconds", "duration (s)"],
    "storage_path": ["storage_path", "path", "file_path", "url"],
}


def _normalize_row(row: Dict[str, Any]) -> Dict[str, Any]:
    lowered = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
    mapped: Dict[str, Any] = {}
    for canonical, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in lowered and pd.notna(lowered[alias]):
                mapped[canonical] = lowered[alias]
                break
    return mapped


def _parse_duration(val: Any) -> Optional[float]:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    text = str(val).strip()
    if not text:
        return None
    if ":" in text:
        parts = [float(p) for p in text.split(":")]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        if len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
    try:
        return float(text)
    except ValueError:
        return None


def import_uploaded_file(
    db: Session,
    file_obj: BinaryIO,
    filename: str,
    metadata: Optional[Dict[str, Any]] = None,
    batch_id: Optional[int] = None,
) -> Video:
    settings = get_settings()
    storage = get_storage_adapter(settings)
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    safe_name = sanitize_filename(filename)
    ext = validate_video_extension(safe_name)
    storage_path, size_bytes = storage.save_upload(file_obj, safe_name, max_bytes=max_bytes)

    local_path = storage.resolve_local_path(storage_path)
    file_hash = compute_file_sha256(local_path) if local_path.exists() else None

    meta = metadata or {}
    probed_duration = _parse_duration(meta.get("duration_seconds"))
    probed_fps = None
    probed_resolution = None
    probed_has_audio = True
    if local_path.exists():
        try:
            media_info = probe_media_metadata(local_path)
            if probed_duration is None:
                probed_duration = media_info.get("duration_seconds")
            probed_fps = media_info.get("fps")
            probed_resolution = media_info.get("resolution")
            probed_has_audio = bool(media_info.get("has_audio", True))
        except Exception:
            pass

    video = Video(
        external_id=meta.get("external_id"),
        filename=safe_name,
        title=meta.get("title") or Path(safe_name).stem.replace("_", " "),
        storage_backend=settings.STORAGE_BACKEND,
        storage_path=storage_path,
        file_hash=file_hash,
        file_size_bytes=size_bytes,
        format=ext.lstrip("."),
        class_name=meta.get("class_name"),
        subject=meta.get("subject"),
        chapter=meta.get("chapter"),
        language=meta.get("language") or "auto",
        duration_seconds=probed_duration,
        fps=probed_fps,
        resolution=probed_resolution,
        has_audio=probed_has_audio,
        batch_id=batch_id,
        processing_status="pending",
        review_status="not_reviewed",
    )
    db.add(video)
    db.commit()
    db.refresh(video)
    return video


def import_from_spreadsheet(
    db: Session,
    file_path: Path,
    source_type: str = "csv",
    batch_name: Optional[str] = None,
) -> Dict[str, Any]:
    if source_type == "csv":
        df = pd.read_csv(file_path)
    else:
        df = pd.read_excel(file_path)

    batch = VideoBatch(
        name=batch_name or f"{source_type.upper()} Import - {file_path.name}",
        source_type=source_type,
        status="pending",
    )
    db.add(batch)
    db.flush()

    created: List[Video] = []
    skipped: List[Dict[str, Any]] = []

    for idx, raw_row in enumerate(df.to_dict(orient="records"), start=1):
        row = _normalize_row(raw_row)
        raw_filename = str(row.get("filename") or "").strip()
        raw_path = str(row.get("storage_path") or raw_filename).strip()
        if not raw_filename and not raw_path:
            skipped.append({"row": idx, "reason": "Missing filename/path"})
            continue

        filename = Path(raw_filename or raw_path).name
        try:
            ext = validate_video_extension(filename)
        except ValueError as exc:
            skipped.append({"row": idx, "filename": filename, "reason": str(exc)})
            continue

        external_id = str(row["video_id"]).strip() if row.get("video_id") else None
        if external_id:
            existing = db.query(Video).filter(Video.external_id == external_id).first()
            if existing:
                skipped.append({"row": idx, "filename": filename, "reason": f"Duplicate Video ID '{external_id}'"})
                continue

        video = Video(
            external_id=external_id,
            filename=filename,
            title=str(row.get("title") or Path(filename).stem.replace("_", " ")),
            storage_backend="local",
            storage_path=raw_path,
            format=ext.lstrip("."),
            class_name=str(row["class_name"]).strip() if row.get("class_name") else None,
            subject=str(row["subject"]).strip() if row.get("subject") else None,
            chapter=str(row["chapter"]).strip() if row.get("chapter") else None,
            language=str(row["language"]).strip() if row.get("language") else "auto",
            duration_seconds=_parse_duration(row.get("duration_seconds")),
            batch_id=batch.id,
            processing_status="pending",
            review_status="not_reviewed",
        )
        db.add(video)
        created.append(video)

    batch.total_videos = len(created)
    db.commit()

    return {
        "batch_id": batch.id,
        "batch_uid": batch.batch_uid,
        "imported_count": len(created),
        "skipped_count": len(skipped),
        "skipped": skipped[:50],
    }


def import_from_local_folder(
    db: Session,
    folder_path: str,
    recursive: bool = True,
    batch_name: Optional[str] = None,
    default_class_name: Optional[str] = None,
    default_subject: Optional[str] = None,
    default_language: str = "auto",
) -> Dict[str, Any]:
    root = Path(folder_path).resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Folder does not exist or is not a directory: {folder_path}")

    pattern = "**/*" if recursive else "*"
    files = [
        p for p in root.glob(pattern)
        if p.is_file() and p.suffix.lower() in ALLOWED_VIDEO_EXTENSIONS
    ]

    batch = VideoBatch(
        name=batch_name or f"Folder Import - {root.name}",
        source_type="folder",
        status="pending",
    )
    db.add(batch)
    db.flush()

    imported = 0
    skipped = 0
    for file_path in files:
        resolved = str(file_path.resolve())
        existing = db.query(Video).filter(Video.storage_path == resolved).first()
        if existing:
            skipped += 1
            continue

        probed_duration = None
        try:
            probed_duration = probe_media_metadata(file_path).get("duration_seconds")
        except Exception:
            pass

        video = Video(
            filename=file_path.name,
            title=file_path.stem.replace("_", " "),
            storage_backend="local",
            storage_path=resolved,
            file_size_bytes=file_path.stat().st_size,
            format=file_path.suffix.lower().lstrip("."),
            class_name=default_class_name,
            subject=default_subject,
            language=default_language,
            duration_seconds=probed_duration,
            batch_id=batch.id,
            processing_status="pending",
            review_status="not_reviewed",
        )
        db.add(video)
        imported += 1

    batch.total_videos = imported
    db.commit()

    return {
        "batch_id": batch.id,
        "batch_uid": batch.batch_uid,
        "folder": str(root),
        "discovered_files": len(files),
        "imported_count": imported,
        "skipped_duplicates": skipped,
    }
