from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse, Response, StreamingResponse
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models import Video
from app.services.exports.exporter import (
    export_csv_bytes,
    export_excel_workbook,
    export_json_bytes,
    export_youtube_timestamps,
)

router = APIRouter(prefix="/exports", tags=["Exports"])


def _parse_ids(video_ids: Optional[str]) -> Optional[List[int]]:
    if not video_ids:
        return None
    return [int(x.strip()) for x in video_ids.split(",") if x.strip().isdigit()]


@router.get("/excel")
def download_excel(
    mode: str = Query("completed", pattern="^(completed|selected|failed|topics|all)$"),
    video_ids: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    ids = _parse_ids(video_ids)
    if mode == "selected" and not ids:
        raise HTTPException(status_code=400, detail="Provide video_ids when mode=selected")

    topics_only = mode == "topics"
    effective_mode = "completed" if topics_only else mode
    buf = export_excel_workbook(db, mode=effective_mode, video_ids=ids, topics_only=topics_only)
    filename = f"edustamp_{mode}_report.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/videos/{video_id}/excel")
def download_single_video_excel(video_id: int, db: Session = Depends(get_db)):
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")
    buf = export_excel_workbook(db, mode="selected", video_ids=[video.id])
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{video.video_uid}_report.xlsx"'},
    )


@router.get("/csv")
def download_csv(
    mode: str = Query("completed", pattern="^(completed|selected|failed|all)$"),
    video_ids: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    data = export_csv_bytes(db, mode=mode, video_ids=_parse_ids(video_ids))
    return Response(
        content=data,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="edustamp_{mode}.csv"'},
    )


@router.get("/json")
def download_json(
    mode: str = Query("completed", pattern="^(completed|selected|failed|all)$"),
    video_ids: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    data = export_json_bytes(db, mode=mode, video_ids=_parse_ids(video_ids))
    return Response(
        content=data,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="edustamp_{mode}.json"'},
    )


@router.get("/videos/{video_id}/youtube", response_class=PlainTextResponse)
def download_youtube_description(video_id: int, db: Session = Depends(get_db)):
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")
    return export_youtube_timestamps(db, video)
