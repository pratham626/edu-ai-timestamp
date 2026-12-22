"""Add Continuous Feedback Learning, Holdout Evaluation & Optional LoRA Dataset Prep tables

Revision ID: 0003_feedback_learning_system
Revises: 0002_local_only_lmstudio
Create Date: 2026-12-21 15:00:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0003_feedback_learning_system"
down_revision: Union[str, None] = "0002_local_only_lmstudio"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "videos" in tables:
        vcols = {c["name"] for c in insp.get_columns("videos")}
        if "medium" not in vcols:
            op.add_column("videos", sa.Column("medium", sa.String(length=64), nullable=True))

    if "transcript_segments" in tables:
        scols = {c["name"] for c in insp.get_columns("transcript_segments")}
        if "human_corrected_label" not in scols:
            op.add_column("transcript_segments", sa.Column("human_corrected_label", sa.String(length=64), nullable=True))
        if "assigned_topic_number" not in scols:
            op.add_column("transcript_segments", sa.Column("assigned_topic_number", sa.Integer(), nullable=True))

    if "user_corrections" not in tables:
        op.create_table(
            "user_corrections",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("correction_id", sa.String(length=64), nullable=False, unique=True),
            sa.Column("video_id", sa.Integer(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False),
            sa.Column("video_uid", sa.String(length=64), nullable=True),
            sa.Column("video_name", sa.String(length=512), nullable=False),
            sa.Column("video_filename", sa.String(length=512), nullable=False),
            sa.Column("video_duration", sa.Float(), nullable=True),
            sa.Column("field_name", sa.String(length=64), nullable=False),
            sa.Column("correction_type", sa.String(length=64), nullable=False),
            sa.Column("original_ai_prediction", sa.JSON(), nullable=True),
            sa.Column("corrected_value", sa.JSON(), nullable=True),
            sa.Column("original_class", sa.String(length=128), nullable=True),
            sa.Column("corrected_class", sa.String(length=128), nullable=True),
            sa.Column("original_subject", sa.String(length=128), nullable=True),
            sa.Column("corrected_subject", sa.String(length=128), nullable=True),
            sa.Column("original_topic", sa.String(length=512), nullable=True),
            sa.Column("corrected_topic", sa.String(length=512), nullable=True),
            sa.Column("topic_name", sa.String(length=512), nullable=True),
            sa.Column("original_timestamps", sa.JSON(), nullable=True),
            sa.Column("corrected_timestamps", sa.JSON(), nullable=True),
            sa.Column("original_start_time", sa.Float(), nullable=True),
            sa.Column("original_end_time", sa.Float(), nullable=True),
            sa.Column("corrected_start_time", sa.Float(), nullable=True),
            sa.Column("corrected_end_time", sa.Float(), nullable=True),
            sa.Column("language", sa.String(length=64), nullable=True),
            sa.Column("medium", sa.String(length=64), nullable=True),
            sa.Column("transcript_excerpt", sa.Text(), nullable=True),
            sa.Column("related_transcript", sa.Text(), nullable=True),
            sa.Column("correction_reason", sa.Text(), nullable=True),
            sa.Column("confidence_before_correction", sa.Float(), nullable=True),
            sa.Column("model_name", sa.String(length=128), nullable=False, server_default="qwen3-4b"),
            sa.Column("model_version", sa.String(length=64), nullable=False, server_default="local-v1"),
            sa.Column("validation_status", sa.String(length=32), nullable=False, server_default="validated"),
            sa.Column("dataset_split", sa.String(length=32), nullable=False, server_default="train"),
            sa.Column("is_contradictory", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("conflict_details", sa.Text(), nullable=True),
            sa.Column("reuse_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_reused_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("reviewer_name", sa.String(length=128), nullable=False, server_default="Admin Reviewer"),
            sa.Column("edit_history", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_user_corrections_correction_id", "user_corrections", ["correction_id"])
        op.create_index("ix_user_corrections_video_id", "user_corrections", ["video_id"])
        op.create_index("ix_user_corr_match", "user_corrections", ["language", "validation_status", "dataset_split"])
        op.create_index("ix_user_corr_video_field", "user_corrections", ["video_id", "field_name"])

    if "feedback_applications" not in tables:
        op.create_table(
            "feedback_applications",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("video_id", sa.Integer(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False),
            sa.Column("job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="SET NULL"), nullable=True),
            sa.Column("correction_pk", sa.Integer(), sa.ForeignKey("user_corrections.id", ondelete="CASCADE"), nullable=False),
            sa.Column("correction_id", sa.String(length=64), nullable=False),
            sa.Column("relevance_score", sa.Float(), nullable=False),
            sa.Column("match_reasons", sa.JSON(), nullable=True),
            sa.Column("provider_used", sa.String(length=64), nullable=False, server_default="lm_studio"),
            sa.Column("applied_stage", sa.String(length=64), nullable=False, server_default="classification"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_feedback_applications_video_id", "feedback_applications", ["video_id"])
        op.create_index("ix_feedback_applications_correction_pk", "feedback_applications", ["correction_pk"])

    if "fine_tuning_datasets" not in tables:
        op.create_table(
            "fine_tuning_datasets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("dataset_uid", sa.String(length=32), nullable=False, unique=True),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="prepared"),
            sa.Column("approved_by_user", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("base_model_name", sa.String(length=128), nullable=False, server_default="qwen3-4b"),
            sa.Column("base_model_version", sa.String(length=64), nullable=False, server_default="local-v1"),
            sa.Column("output_model_version", sa.String(length=64), nullable=True),
            sa.Column("actual_fine_tuning_completed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("model_weights_modified", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("train_sample_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("validation_sample_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("duplicates_removed", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("conflicts_excluded", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("incomplete_excluded", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("train_file_path", sa.String(length=1024), nullable=True),
            sa.Column("validation_file_path", sa.String(length=1024), nullable=True),
            sa.Column("manifest_path", sa.String(length=1024), nullable=True),
            sa.Column("hardware_check", sa.JSON(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )


def downgrade() -> None:
    pass
