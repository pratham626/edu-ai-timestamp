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


def generate_correction_id() -> str:
    return f"COR-{uuid.uuid4().hex[:10].upper()}"


def generate_dataset_uid() -> str:
    return f"DS-{uuid.uuid4().hex[:8].upper()}"


class UserCorrection(Base):
    """
    Persistent local SQLite storage for human corrections as structured feedback.
    Never overwrites original_ai_prediction; preserves full original AI prediction alongside
    corrected values and edit history.
    """

    __tablename__ = "user_corrections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    correction_id: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, default=generate_correction_id
    )
    video_id: Mapped[int] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    video_uid: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    video_name: Mapped[str] = mapped_column(String(512), nullable=False)
    video_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    video_duration: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Categorization of what was corrected
    field_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    correction_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    # Immutable original AI prediction vs human corrected output
    original_ai_prediction: Mapped[dict | list | str | float | None] = mapped_column(JSON, nullable=True)
    corrected_value: Mapped[dict | list | str | float | None] = mapped_column(JSON, nullable=True)

    # Structured metadata diffs
    original_class: Mapped[str | None] = mapped_column(String(128), nullable=True)
    corrected_class: Mapped[str | None] = mapped_column(String(128), nullable=True)
    original_subject: Mapped[str | None] = mapped_column(String(128), nullable=True)
    corrected_subject: Mapped[str | None] = mapped_column(String(128), nullable=True)
    original_topic: Mapped[str | None] = mapped_column(String(512), nullable=True)
    corrected_topic: Mapped[str | None] = mapped_column(String(512), nullable=True)
    topic_name: Mapped[str | None] = mapped_column(String(512), nullable=True)

    # Structured timestamp diffs (both JSON & scalar bounds for fast SQL filtering)
    original_timestamps: Mapped[dict | list | None] = mapped_column(JSON, nullable=True)
    corrected_timestamps: Mapped[dict | list | None] = mapped_column(JSON, nullable=True)
    original_start_time: Mapped[float | None] = mapped_column(Float, nullable=True)
    original_end_time: Mapped[float | None] = mapped_column(Float, nullable=True)
    corrected_start_time: Mapped[float | None] = mapped_column(Float, nullable=True)
    corrected_end_time: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Contextual signals used for relevance retrieval
    language: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    medium: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    transcript_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    related_transcript: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Provenance & model tracking
    correction_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence_before_correction: Mapped[float | None] = mapped_column(Float, nullable=True)
    model_name: Mapped[str] = mapped_column(String(128), default="qwen3-4b")
    model_version: Mapped[str] = mapped_column(String(64), default="local-v1")

    # Validation, holdout split, contradiction & reuse metrics
    validation_status: Mapped[str] = mapped_column(
        String(32), default="validated", index=True
    )  # validated, pending_validation, rejected
    dataset_split: Mapped[str] = mapped_column(
        String(32), default="train", index=True
    )  # train, holdout_validation
    is_contradictory: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    conflict_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    reuse_count: Mapped[int] = mapped_column(Integer, default=0)
    last_reused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_name: Mapped[str] = mapped_column(String(128), default="Admin Reviewer")
    edit_history: Mapped[list | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    video: Mapped["Video"] = relationship("Video", back_populates="user_corrections")
    applications: Mapped[list["FeedbackApplication"]] = relationship(
        "FeedbackApplication", back_populates="correction", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_user_corr_match", "language", "validation_status", "dataset_split"),
        Index("ix_user_corr_video_field", "video_id", "field_name"),
    )


class FeedbackApplication(Base):
    """Audit log recording whenever a past correction is retrieved as context for a new video."""

    __tablename__ = "feedback_applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    video_id: Mapped[int] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id: Mapped[int | None] = mapped_column(
        ForeignKey("processing_jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    correction_pk: Mapped[int] = mapped_column(
        ForeignKey("user_corrections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    correction_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    relevance_score: Mapped[float] = mapped_column(Float, nullable=False)
    match_reasons: Mapped[list | None] = mapped_column(JSON, nullable=True)
    provider_used: Mapped[str] = mapped_column(String(64), default="lm_studio")
    applied_stage: Mapped[str] = mapped_column(String(64), default="classification")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    video: Mapped["Video"] = relationship("Video", back_populates="feedback_applications")
    correction: Mapped["UserCorrection"] = relationship("UserCorrection", back_populates="applications")


class FineTuningDatasetRecord(Base):
    """Tracks optional LoRA training dataset preparation & actual offline training state."""

    __tablename__ = "fine_tuning_datasets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    dataset_uid: Mapped[str] = mapped_column(
        String(32), unique=True, index=True, default=generate_dataset_uid
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="prepared", index=True
    )  # prepared, approved_for_export, exported, training_blocked, fine_tuned
    approved_by_user: Mapped[bool] = mapped_column(Boolean, default=False)
    base_model_name: Mapped[str] = mapped_column(String(128), default="qwen3-4b")
    base_model_version: Mapped[str] = mapped_column(String(64), default="local-v1")
    output_model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actual_fine_tuning_completed: Mapped[bool] = mapped_column(Boolean, default=False)
    model_weights_modified: Mapped[bool] = mapped_column(Boolean, default=False)

    train_sample_count: Mapped[int] = mapped_column(Integer, default=0)
    validation_sample_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicates_removed: Mapped[int] = mapped_column(Integer, default=0)
    conflicts_excluded: Mapped[int] = mapped_column(Integer, default=0)
    incomplete_excluded: Mapped[int] = mapped_column(Integer, default=0)

    train_file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    validation_file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    manifest_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    hardware_check: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
