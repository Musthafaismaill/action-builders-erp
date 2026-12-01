"""add_http_metric_counter

Revision ID: d3a4b5c6e703
Revises: c2f3b4d5e602
Create Date: 2026-12-01 19:40:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "d3a4b5c6e703"
down_revision: Union[str, None] = "c2f3b4d5e602"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "http_metric_counter",
        sa.Column("metric_key", sa.String(length=255), nullable=False),
        sa.Column("metric_type", sa.String(length=32), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("path", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("label", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("int_value", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("float_value", sa.Float(), nullable=False, server_default=sa.text("0")),
        sa.PrimaryKeyConstraint("metric_key"),
    )


def downgrade() -> None:
    op.drop_table("http_metric_counter")
