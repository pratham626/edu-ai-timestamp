from datetime import datetime, timezone
from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Review(Base):
    """Stores human reviewer decisions and corrections separately from original AI outputs."""
    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_name: Mapped[str] = mapped_column(String(128), default="Admin Reviewer")
    decision: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # approved, rejected, corrected, reprocess_requested
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Corrected values (null if unchanged)
    corrected_intro_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    corrected_intro_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    corrected_main_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    corrected_main_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    corrected_outro_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    corrected_outro_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    corrected_topics_json: Mapped[list | None] = mapped_column(JSON, nullable=True)

    # Snapshot of AI baseline at the time of review for full auditability
    original_ai_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    video: Mapped["Video"] = relationship("Video", back_populates="reviews")


class TimestampRevisionHistory(Base):
    """Immutable audit log of every AI-generated or human-corrected timestamp version."""
    __tablename__ = "timestamp_revision_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)  # ai_pipeline, human_reviewer
    actor_name: Mapped[str] = mapped_column(String(128), default="system")
    boundaries_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    topics_snapshot: Mapped[list] = mapped_column(JSON, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
