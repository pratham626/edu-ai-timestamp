from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import dashboard, evaluation, exports, feedback, imports, jobs, reviews, settings as settings_routes, videos
from app.core.config import get_settings
from app.core.database import Base, engine
import app.models  # noqa: F401


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    # Safely add local-only LM Studio / llama.cpp columns on existing databases and drop legacy cloud usage table
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    if "free_tier_provider_usage" in insp.get_table_names():
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS free_tier_provider_usage"))

    if "ai_provider_configurations" in insp.get_table_names():
        existing_cols = {c["name"] for c in insp.get_columns("ai_provider_configurations")}
        ddl_stmts = []
        if "local_provider_priority" not in existing_cols:
            ddl_stmts.append("ALTER TABLE ai_provider_configurations ADD COLUMN local_provider_priority JSON")
        if "lm_studio_base_url" not in existing_cols:
            ddl_stmts.append("ALTER TABLE ai_provider_configurations ADD COLUMN lm_studio_base_url VARCHAR(256) NOT NULL DEFAULT 'http://127.0.0.1:1234'")
        if "llama_cpp_base_url" not in existing_cols:
            ddl_stmts.append("ALTER TABLE ai_provider_configurations ADD COLUMN llama_cpp_base_url VARCHAR(256) NOT NULL DEFAULT 'http://127.0.0.1:8080'")
        if "llama_cpp_model" not in existing_cols:
            ddl_stmts.append("ALTER TABLE ai_provider_configurations ADD COLUMN llama_cpp_model VARCHAR(256) NOT NULL DEFAULT 'qwen3-4b-instruct-q4_k_m.gguf'")
        if "llama_cpp_model_path" not in existing_cols:
            ddl_stmts.append("ALTER TABLE ai_provider_configurations ADD COLUMN llama_cpp_model_path VARCHAR(512) NOT NULL DEFAULT ''")
        if ddl_stmts:
            with engine.begin() as conn:
                for stmt in ddl_stmts:
                    conn.execute(text(stmt))

    # Safely add continuous feedback learning columns on existing SQLite databases
    if "videos" in insp.get_table_names():
        vcols = {c["name"] for c in insp.get_columns("videos")}
        if "medium" not in vcols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE videos ADD COLUMN medium VARCHAR(64)"))

    if "transcript_segments" in insp.get_table_names():
        scols = {c["name"] for c in insp.get_columns("transcript_segments")}
        s_ddl = []
        if "human_corrected_label" not in scols:
            s_ddl.append("ALTER TABLE transcript_segments ADD COLUMN human_corrected_label VARCHAR(64)")
        if "assigned_topic_number" not in scols:
            s_ddl.append("ALTER TABLE transcript_segments ADD COLUMN assigned_topic_number INTEGER")
        if s_ddl:
            with engine.begin() as conn:
                for stmt in s_ddl:
                    conn.execute(text(stmt))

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
app.include_router(feedback.router, prefix=prefix)


@app.get("/health")
def health_check():
    return {"status": "ok", "service": cfg.APP_NAME}
