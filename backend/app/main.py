from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import dashboard, evaluation, exports, imports, jobs, reviews, settings as settings_routes, videos
from app.core.config import get_settings
from app.core.database import Base, engine
import app.models  # noqa: F401


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    # Recover any jobs/videos orphaned in queued/processing state from an interrupted server run
    from app.core.database import SessionLocal
    from app.models import ProcessingJob, Video
    db = SessionLocal()
    try:
        db.query(ProcessingJob).filter(ProcessingJob.status.in_(["queued", "running"])).update(
            {"status": "pending", "error_message": "Recovered after server restart"},
            synchronize_session=False,
        )
        db.query(Video).filter(Video.processing_status.in_(["queued", "processing"])).update(
            {"processing_status": "pending"},
            synchronize_session=False,
        )
        # Backfill duration metadata for any previously imported local videos missing duration
        from app.services.media.ffmpeg_service import probe_media_metadata
        from app.services.storage import get_storage_adapter
        storage = get_storage_adapter()
        for v in db.query(Video).filter(Video.duration_seconds.is_(None)).limit(50).all():
            try:
                lp = storage.resolve_local_path(v.storage_path)
                if lp.exists():
                    meta = probe_media_metadata(lp)
                    v.duration_seconds = meta.get("duration_seconds")
                    v.fps = meta.get("fps")
                    v.resolution = meta.get("resolution")
                    v.has_audio = bool(meta.get("has_audio", True))
            except Exception:
                pass
        db.commit()
    finally:
        db.close()
    yield


cfg = get_settings()
app = FastAPI(
    title=cfg.APP_NAME,
    version="1.0.0",
    description="AI-Powered Bulk Educational Video Timestamp Generator REST API",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

prefix = cfg.API_V1_PREFIX
app.include_router(dashboard.router, prefix=prefix)
app.include_router(videos.router, prefix=prefix)
app.include_router(imports.router, prefix=prefix)
app.include_router(jobs.router, prefix=prefix)
app.include_router(reviews.router, prefix=prefix)
app.include_router(exports.router, prefix=prefix)
app.include_router(settings_routes.router, prefix=prefix)
app.include_router(evaluation.router, prefix=prefix)


@app.get("/health")
def health_check():
    return {"status": "ok", "service": cfg.APP_NAME}
