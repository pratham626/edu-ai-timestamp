"""Local-only LM Studio and llama.cpp configuration columns

Revision ID: 0002_local_only_lmstudio
Revises: 0001_initial_schema
Create Date: 2026-12-21 11:40:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0002_local_only_lmstudio"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_cols = {c["name"] for c in inspector.get_columns("ai_provider_configurations")}

    if "local_provider_priority" not in existing_cols:
        op.add_column("ai_provider_configurations", sa.Column("local_provider_priority", sa.JSON(), nullable=True))
    if "lm_studio_base_url" not in existing_cols:
        op.add_column("ai_provider_configurations", sa.Column("lm_studio_base_url", sa.String(length=256), nullable=False, server_default="http://127.0.0.1:1234"))
    if "llama_cpp_base_url" not in existing_cols:
        op.add_column("ai_provider_configurations", sa.Column("llama_cpp_base_url", sa.String(length=256), nullable=False, server_default="http://127.0.0.1:8080"))
    if "llama_cpp_model" not in existing_cols:
        op.add_column("ai_provider_configurations", sa.Column("llama_cpp_model", sa.String(length=256), nullable=False, server_default="qwen3-4b-instruct-q4_k_m.gguf"))
    if "llama_cpp_model_path" not in existing_cols:
        op.add_column("ai_provider_configurations", sa.Column("llama_cpp_model_path", sa.String(length=512), nullable=False, server_default=""))


def downgrade() -> None:
    pass
