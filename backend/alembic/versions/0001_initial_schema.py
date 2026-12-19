"""Initial EduStamp AI schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-18 13:45:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "video_batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("batch_uid", sa.String(length=32), nullable=False, unique=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source_type", sa.String(length=50), nullable=False, server_default="upload"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("batch_size", sa.Integer(), nullable=False, server_default="25"),
        sa.Column("worker_concurrency", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("total_videos", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_videos", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_videos", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_video_batches_batch_uid", "video_batches", ["batch_uid"])
    op.create_index("ix_video_batches_status", "video_batches", ["status"])

    op.create_table(
        "videos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("video_uid", sa.String(length=64), nullable=False, unique=True),
        sa.Column("external_id", sa.String(length=128), nullable=True),
        sa.Column("filename", sa.String(length=512), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=True),
        sa.Column("storage_backend", sa.String(length=32), nullable=False, server_default="local"),
        sa.Column("storage_path", sa.String(length=1024), nullable=False),
        sa.Column("audio_path", sa.String(length=1024), nullable=True),
        sa.Column("file_hash", sa.String(length=64), nullable=True),
        sa.Column("file_size_bytes", sa.Integer(), nullable=True),
        sa.Column("format", sa.String(length=16), nullable=False, server_default="mp4"),
        sa.Column("class_name", sa.String(length=128), nullable=True),
        sa.Column("subject", sa.String(length=128), nullable=True),
        sa.Column("chapter", sa.String(length=256), nullable=True),
        sa.Column("language", sa.String(length=64), nullable=True, server_default="en"),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("fps", sa.Float(), nullable=True),
        sa.Column("resolution", sa.String(length=32), nullable=True),
        sa.Column("has_audio", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("processing_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("review_status", sa.String(length=32), nullable=False, server_default="not_reviewed"),
        sa.Column("requires_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("batch_id", sa.Integer(), sa.ForeignKey("video_batches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_videos_video_uid", "videos", ["video_uid"])
    op.create_index("ix_videos_external_id", "videos", ["external_id"])
    op.create_index("ix_videos_processing_status", "videos", ["processing_status"])
    op.create_index("ix_videos_review_status", "videos", ["review_status"])
    op.create_index("ix_videos_filter_combo", "videos", ["class_name", "subject", "language", "processing_status", "review_status"])

    op.create_table(
        "processing_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
        sa.Column("video_id", sa.Integer(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("batch_id", sa.Integer(), sa.ForeignKey("video_batches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("current_stage", sa.String(length=64), nullable=False, server_default="queued"),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_retries", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("progress_percent", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("processing_time_seconds", sa.Float(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("checkpoint_data", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_processing_jobs_video_id", "processing_jobs", ["video_id"])
    op.create_index("ix_processing_jobs_status", "processing_jobs", ["status"])

    op.create_table(
        "processing_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("video_id", sa.Integer(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=True),
        sa.Column("stage", sa.String(length=64), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False, server_default="INFO"),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "transcripts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("video_id", sa.Integer(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column("detected_language", sa.String(length=32), nullable=True),
        sa.Column("full_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("word_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("vad_silence_intervals", sa.JSON(), nullable=True),
        sa.Column("audio_duration_seconds", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "transcript_segments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("transcript_id", sa.Integer(), sa.ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("segment_index", sa.Integer(), nullable=False),
        sa.Column("start_time", sa.Float(), nullable=False),
        sa.Column("end_time", sa.Float(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("words_json", sa.JSON(), nullable=True),
        sa.Column("avg_logprob", sa.Float(), nullable=True),
        sa.Column("no_speech_prob", sa.Float(), nullable=True),
        sa.Column("classification_label", sa.String(length=64), nullable=True),
        sa.Column("classification_confidence", sa.Float(), nullable=True),
        sa.Column("classification_reason", sa.Text(), nullable=True),
    )
    op.create_index("ix_transcript_segments_time", "transcript_segments", ["transcript_id", "start_time", "end_time"])

    op.create_table(
        "timestamps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("video_id", sa.Integer(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("section_type", sa.String(length=32), nullable=False),
        sa.Column("start_time", sa.Float(), nullable=False),
        sa.Column("end_time", sa.Float(), nullable=False),
        sa.Column("duration", sa.Float(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="ai"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("evidence", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_timestamps_active_lookup", "timestamps", ["video_id", "section_type", "is_active"])

    op.create_table(
        "topics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("video_id", sa.Integer(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("topic_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("start_time", sa.Float(), nullable=False),
        sa.Column("end_time", sa.Float(), nullable=False),
        sa.Column("duration", sa.Float(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="ai"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("evidence", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "analysis_reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("video_id", sa.Integer(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("intro_start", sa.Float(), nullable=True),
        sa.Column("intro_end", sa.Float(), nullable=True),
        sa.Column("intro_duration", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("main_content_start", sa.Float(), nullable=True),
        sa.Column("main_content_end", sa.Float(), nullable=True),
        sa.Column("main_content_duration", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("outro_start", sa.Float(), nullable=True),
        sa.Column("outro_end", sa.Float(), nullable=True),
        sa.Column("outro_duration", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("effective_intro_start", sa.Float(), nullable=True),
        sa.Column("effective_intro_end", sa.Float(), nullable=True),
        sa.Column("effective_intro_duration", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("effective_main_start", sa.Float(), nullable=True),
        sa.Column("effective_main_end", sa.Float(), nullable=True),
        sa.Column("effective_main_duration", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("effective_outro_start", sa.Float(), nullable=True),
        sa.Column("effective_outro_end", sa.Float(), nullable=True),
        sa.Column("effective_outro_duration", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("overall_confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("requires_manual_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("review_reasons", sa.JSON(), nullable=True),
        sa.Column("validation_report", sa.JSON(), nullable=True),
        sa.Column("visual_analysis", sa.JSON(), nullable=True),
        sa.Column("ai_evidence", sa.JSON(), nullable=True),
        sa.Column("pipeline_metadata", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("video_id", sa.Integer(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_name", sa.String(length=128), nullable=False, server_default="Admin Reviewer"),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("corrected_intro_start", sa.Float(), nullable=True),
        sa.Column("corrected_intro_end", sa.Float(), nullable=True),
        sa.Column("corrected_main_start", sa.Float(), nullable=True),
        sa.Column("corrected_main_end", sa.Float(), nullable=True),
        sa.Column("corrected_outro_start", sa.Float(), nullable=True),
        sa.Column("corrected_outro_end", sa.Float(), nullable=True),
        sa.Column("corrected_topics_json", sa.JSON(), nullable=True),
        sa.Column("original_ai_snapshot", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "timestamp_revision_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("video_id", sa.Integer(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("actor_type", sa.String(length=32), nullable=False),
        sa.Column("actor_name", sa.String(length=128), nullable=False, server_default="system"),
        sa.Column("boundaries_snapshot", sa.JSON(), nullable=False),
        sa.Column("topics_snapshot", sa.JSON(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "ai_provider_configurations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=64), nullable=False, unique=True, server_default="default"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("transcription_provider", sa.String(length=64), nullable=False, server_default="faster-whisper"),
        sa.Column("transcription_model", sa.String(length=128), nullable=False, server_default="base"),
        sa.Column("llm_provider", sa.String(length=64), nullable=False, server_default="gemini"),
        sa.Column("llm_model", sa.String(length=128), nullable=False, server_default="gemini-2.5-flash"),
        sa.Column("vision_provider", sa.String(length=64), nullable=False, server_default="gemini"),
        sa.Column("vision_model", sa.String(length=128), nullable=False, server_default="gemini-2.5-flash"),
        sa.Column("default_language", sa.String(length=32), nullable=False, server_default="auto"),
        sa.Column("supported_languages", sa.JSON(), nullable=False),
        sa.Column("processing_params", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    for table in [
        "ai_provider_configurations",
        "timestamp_revision_history",
        "reviews",
        "analysis_reports",
        "topics",
        "timestamps",
        "transcript_segments",
        "transcripts",
        "processing_logs",
        "processing_jobs",
        "videos",
        "video_batches",
    ]:
        op.drop_table(table)
