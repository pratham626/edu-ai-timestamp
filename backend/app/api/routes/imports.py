from pathlib import Path
import tempfile
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models import Video, VideoBatch
from app.schemas.video import FolderImportRequest
from app.services.importer import import_from_local_folder, import_from_spreadsheet, import_uploaded_file
from app.workers.tasks import dispatch_batch_jobs

router = APIRouter(prefix="/imports", tags=["Imports"])


@router.post("/upload")
def upload_videos(
    files: List[UploadFile] = File(...),
    class_name: Optional[str] = Form(None),
    subject: Optional[str] = Form(None),
    chapter: Optional[str] = Form(None),
    language: str = Form("auto"),
    external_id: Optional[str] = Form(None),
    batch_name: Optional[str] = Form(None),
    auto_process: bool = Form(False),
    db: Session = Depends(get_db),
):
    if not files:
        raise HTTPException(status_code=400, detail="No video files supplied.")

    batch = None
    if len(files) > 1 or batch_name or auto_process:
        batch = VideoBatch(
            name=batch_name or f"Upload Batch ({len(files)} videos)",
            source_type="upload",
            total_videos=len(files),
        )
        db.add(batch)
        db.commit()
        db.refresh(batch)

    uploaded = []
    errors = []
    for idx, f in enumerate(files):
        try:
            meta = {
                "external_id": external_id if len(files) == 1 else None,
                "class_name": class_name,
                "subject": subject,
                "chapter": chapter,
                "language": language,
            }
            video = import_uploaded_file(
                db=db,
                file_obj=f.file,
                filename=f.filename or f"video_{idx}.mp4",
                metadata=meta,
                batch_id=batch.id if batch else None,
            )
            uploaded.append({"id": video.id, "video_uid": video.video_uid, "filename": video.filename, "duration_seconds": video.duration_seconds})
        except Exception as exc:
            errors.append({"filename": f.filename, "error": str(exc)})

    if batch:
        batch.total_videos = len(uploaded)
        db.commit()

    if not uploaded and errors:
        raise HTTPException(status_code=400, detail=errors[0]["error"])

    queued_jobs = 0
    if auto_process and batch and uploaded:
        queued_jobs = dispatch_batch_jobs(db, batch)

    return {
        "uploaded_count": len(uploaded),
        "error_count": len(errors),
        "batch_id": batch.id if batch else None,
        "queued_jobs": queued_jobs,
        "videos": uploaded,
        "errors": errors,
    }


@router.post("/spreadsheet")
def import_spreadsheet(
    file: UploadFile = File(...),
    batch_name: Optional[str] = Form(None),
    auto_process: bool = Form(False),
    db: Session = Depends(get_db),
):
    filename = file.filename or "import.csv"
    ext = Path(filename).suffix.lower()
    if ext not in {".csv", ".xlsx", ".xls"}:
        raise HTTPException(status_code=400, detail="Unsupported spreadsheet format. Use .csv, .xlsx, or .xls")

    source_type = "csv" if ext == ".csv" else "excel"
    with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
        tmp.write(file.file.read())
        tmp_path = Path(tmp.name)

    try:
        res = import_from_spreadsheet(db, tmp_path, source_type=source_type, batch_name=batch_name)
        if auto_process and res.get("batch_id") and res.get("imported_count", 0) > 0:
            batch = db.query(VideoBatch).filter(VideoBatch.id == res["batch_id"]).first()
            if batch:
                res["queued_jobs"] = dispatch_batch_jobs(db, batch)
        return res
    finally:
        tmp_path.unlink(missing_ok=True)


@router.post("/folder")
def import_folder(payload: FolderImportRequest, db: Session = Depends(get_db)):
    try:
        res = import_from_local_folder(
            db=db,
            folder_path=payload.folder_path,
            recursive=payload.recursive,
            batch_name=payload.batch_name,
            default_class_name=payload.default_class_name,
            default_subject=payload.default_subject,
            default_language=payload.default_language,
        )
        if payload.auto_process and res.get("batch_id") and res.get("imported_count", 0) > 0:
            batch = db.query(VideoBatch).filter(VideoBatch.id == res["batch_id"]).first()
            if batch:
                res["queued_jobs"] = dispatch_batch_jobs(db, batch)
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
