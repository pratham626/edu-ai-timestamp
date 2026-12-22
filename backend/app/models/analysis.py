from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Transcript(Base):
    __tablename__ = "transcripts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    detected_language: Mapped[str | None] = mapped_column(String(32), nullable=True)
    full_text: Mapped[str] = mapped_column(Text, default="")
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    vad_silence_intervals: Mapped[list | None] = mapped_column(JSON, nullable=True)
    audio_duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    video: Mapped["Video"] = relationship("Video", back_populates="transcript")
    segments: Mapped[list["TranscriptSegment"]] = relationship(
        "TranscriptSegment",
        back_populates="transcript",
        cascade="all, delete-orphan",
        order_by="TranscriptSegment.segment_index",
    )


class TranscriptSegment(Base):
    __tablename__ = "transcript_segments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    transcript_id: Mapped[int] = mapped_column(ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False, index=True)
    segment_index: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[float] = mapped_column(Float, nullable=False)
    end_time: Mapped[float] = mapped_column(Float, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    words_json: Mapped[list | None] = mapped_column(JSON, nullable=True)  # [{word, start, end, probability}]
    avg_logprob: Mapped[float | None] = mapped_column(Float, nullable=True)
    no_speech_prob: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Stage B classification (original AI prediction preserved; human edits recorded separately)
    classification_label: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    classification_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    human_corrected_label: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    assigned_topic_number: Mapped[int | None] = mapped_column(Integer, nullable=True)

    transcript: Mapped["Transcript"] = relationship("Transcript", back_populates="segments")

    __table_args__ = (
        Index("ix_transcript_segments_time", "transcript_id", "start_time", "end_time"),
    )


class Timestamp(Base):
    """Stores boundary timestamps (intro, main_content, outro) with AI vs corrected provenance."""
    __tablename__ = "timestamps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    section_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # intro, main_content, outro
    start_time: Mapped[float] = mapped_column(Float, nullable=False)
    end_time: Mapped[float] = mapped_column(Float, nullable=False)
    duration: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="ai", index=True)  # ai, human_corrected
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    video: Mapped["Video"] = relationship("Video", back_populates="timestamps")

    __table_args__ = (
        Index("ix_timestamps_active_lookup", "video_id", "section_type", "is_active"),
    )


class Topic(Base):
    __tablename__ = "topics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    topic_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    start_time: Mapped[float] = mapped_column(Float, nullable=False)
    end_time: Mapped[float] = mapped_column(Float, nullable=False)
    duration: Mapped[float] = mapped_column(Float, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="ai")  # ai, human_corrected
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    video: Mapped["Video"] = relationship("Video", back_populates="topics")


class AnalysisReport(Base):
    __tablename__ = "analysis_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)

    # AI-generated boundaries (immutable baseline unless reprocessed; human edits are stored separately)
    intro_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    intro_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    intro_duration: Mapped[float] = mapped_column(Float, default=0.0)

    main_content_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    main_content_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    main_content_duration: Mapped[float] = mapped_column(Float, default=0.0)

    outro_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    outro_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    outro_duration: Mapped[float] = mapped_column(Float, default=0.0)

    # Effective active boundaries (starts equal to AI baseline; updated on human correction while preserving baseline)
    effective_intro_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    effective_intro_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    effective_intro_duration: Mapped[float] = mapped_column(Float, default=0.0)

    effective_main_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    effective_main_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    effective_main_duration: Mapped[float] = mapped_column(Float, default=0.0)

    effective_outro_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    effective_outro_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    effective_outro_duration: Mapped[float] = mapped_column(Float, default=0.0)

    overall_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    requires_manual_review: Mapped[bool] = mapped_column(Boolean, default=False)
    review_reasons: Mapped[list | None] = mapped_column(JSON, nullable=True)
    validation_report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    visual_analysis: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ai_evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    pipeline_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    video: Mapped["Video"] = relationship("Video", back_populates="analysis_report")
