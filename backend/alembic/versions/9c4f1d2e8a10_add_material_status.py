"""add_material_status

Revision ID: 9c4f1d2e8a10
Revises: 2a76bcdbe240
Create Date: 2026-11-30 21:15:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "9c4f1d2e8a10"
down_revision: Union[str, None] = "2a76bcdbe240"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("material", sa.Column("status", sa.String(length=30), nullable=False, server_default="ACTIVE"))


def downgrade() -> None:
    op.drop_column("material", "status")
