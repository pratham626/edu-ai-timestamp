from datetime import datetime, timezone
import uuid
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def generate_video_uid() -> str:
    return f"VID-{uuid.uuid4().hex[:10].upper()}"


def generate_batch_uid() -> str:
    return f"BATCH-{uuid.uuid4().hex[:8].upper()}"


class VideoBatch(Base):
    __tablename__ = "video_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    batch_uid: Mapped[str] = mapped_column(String(32), unique=True, index=True, default=generate_batch_uid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(String(50), default="upload")  # upload, csv, excel, folder
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)  # pending, running, paused, completed, cancelled, partial_failure
    batch_size: Mapped[int] = mapped_column(Integer, default=25)
    worker_concurrency: Mapped[int] = mapped_column(Integer, default=4)
    total_videos: Mapped[int] = mapped_column(Integer, default=0)
    completed_videos: Mapped[int] = mapped_column(Integer, default=0)
    failed_videos: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    videos: Mapped[list["Video"]] = relationship("Video", back_populates="batch")
    jobs: Mapped[list["ProcessingJob"]] = relationship("ProcessingJob", back_populates="batch")


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    video_uid: Mapped[str] = mapped_column(String(64), unique=True, index=True, default=generate_video_uid)
    external_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    storage_backend: Mapped[str] = mapped_column(String(32), default="local")  # local storage only
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    audio_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    file_hash: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    format: Mapped[str] = mapped_column(String(16), default="mp4")

    # Educational metadata
    class_name: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    subject: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    chapter: Mapped[str | None] = mapped_column(String(256), index=True, nullable=True)
    language: Mapped[str | None] = mapped_column(String(64), index=True, default="en")
    medium: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)

    # Measured duration & media metadata
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    fps: Mapped[float | None] = mapped_column(Float, nullable=True)
    resolution: Mapped[str | None] = mapped_column(String(32), nullable=True)
    has_audio: Mapped[bool] = mapped_column(Boolean, default=True)

    # Processing & review status
    processing_status: Mapped[str] = mapped_column(
        String(32), default="pending", index=True
    )  # pending, queued, processing, completed, failed, cancelled, paused
    review_status: Mapped[str] = mapped_column(
        String(32), default="not_reviewed", index=True
    )  # not_reviewed, requires_review, approved, rejected, corrected
    requires_review: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    batch_id: Mapped[int | None] = mapped_column(ForeignKey("video_batches.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    batch: Mapped["VideoBatch | None"] = relationship("VideoBatch", back_populates="videos")
    jobs: Mapped[list["ProcessingJob"]] = relationship("ProcessingJob", back_populates="video", cascade="all, delete-orphan")
    transcript: Mapped["Transcript | None"] = relationship("Transcript", back_populates="video", uselist=False, cascade="all, delete-orphan")
    timestamps: Mapped[list["Timestamp"]] = relationship("Timestamp", back_populates="video", cascade="all, delete-orphan")
    topics: Mapped[list["Topic"]] = relationship("Topic", back_populates="video", cascade="all, delete-orphan")
    analysis_report: Mapped["AnalysisReport | None"] = relationship("AnalysisReport", back_populates="video", uselist=False, cascade="all, delete-orphan")
    reviews: Mapped[list["Review"]] = relationship("Review", back_populates="video", cascade="all, delete-orphan")
    logs: Mapped[list["ProcessingLog"]] = relationship("ProcessingLog", back_populates="video", cascade="all, delete-orphan")
    user_corrections: Mapped[list["UserCorrection"]] = relationship("UserCorrection", back_populates="video", cascade="all, delete-orphan")
    feedback_applications: Mapped[list["FeedbackApplication"]] = relationship("FeedbackApplication", back_populates="video", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_videos_filter_combo", "class_name", "subject", "language", "processing_status", "review_status"),
    )


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    celery_task_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("video_batches.id", ondelete="SET NULL"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(
        String(32), default="pending", index=True
    )  # pending, queued, running, paused, completed, failed, cancelled
    current_stage: Mapped[str] = mapped_column(
        String(64), default="queued"
    )  # queued, audio_extraction, transcription, classification, vision, boundary_detection, validation, completed
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=3)
    progress_percent: Mapped[float] = mapped_column(Float, default=0.0)
    processing_time_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    checkpoint_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    video: Mapped["Video"] = relationship("Video", back_populates="jobs")
    batch: Mapped["VideoBatch | None"] = relationship("VideoBatch", back_populates="jobs")
    logs: Mapped[list["ProcessingLog"]] = relationship("ProcessingLog", back_populates="job", cascade="all, delete-orphan")


class ProcessingLog(Base):
    __tablename__ = "processing_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    video_id: Mapped[int | None] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=True, index=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=True, index=True)
    stage: Mapped[str] = mapped_column(String(64), index=True)
    level: Mapped[str] = mapped_column(String(16), default="INFO", index=True)  # INFO, WARNING, ERROR
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    video: Mapped["Video | None"] = relationship("Video", back_populates="logs")
    job: Mapped["ProcessingJob | None"] = relationship("ProcessingJob", back_populates="logs")
