"""Add OS, browser, screen resolution, DPR and timezone columns to client_devices.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-31 15:35:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("client_devices", sa.Column("os_name", sa.String(64), nullable=True))
    op.add_column("client_devices", sa.Column("browser_name", sa.String(64), nullable=True))
    op.add_column("client_devices", sa.Column("screen_resolution", sa.String(32), nullable=True))
    op.add_column("client_devices", sa.Column("device_pixel_ratio", sa.Float(), nullable=True))
    op.add_column("client_devices", sa.Column("timezone", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("client_devices", "timezone")
    op.drop_column("client_devices", "device_pixel_ratio")
    op.drop_column("client_devices", "screen_resolution")
    op.drop_column("client_devices", "browser_name")
    op.drop_column("client_devices", "os_name")
