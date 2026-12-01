"""add_api_rate_limit

Revision ID: b1e2a3c4d501
Revises: 9c4f1d2e8a10
Create Date: 2026-12-01 13:12:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "b1e2a3c4d501"
down_revision: Union[str, None] = "9c4f1d2e8a10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "api_rate_limit",
        sa.Column("bucket_key", sa.String(length=255), nullable=False),
        sa.Column("request_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("window_started_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("bucket_key"),
    )


def downgrade() -> None:
    op.drop_table("api_rate_limit")
