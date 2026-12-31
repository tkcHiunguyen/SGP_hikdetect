"""Initial HIKDetectWeb MySQL 8 schema (10 tables).

Revision ID: 0001
Revises:
Create Date: 2026-12-31 15:18:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MYSQL_OPTS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}
NOW_MS = sa.text("CURRENT_TIMESTAMP(3)")
ON_UPDATE_NOW_MS = sa.text("CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3)")


def upgrade() -> None:
    op.create_table(
        "client_devices",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("client_uid", sa.CHAR(36), nullable=False),
        sa.Column("label", sa.String(100), nullable=True),
        sa.Column("client_type", sa.Enum("web", "desktop", name="client_device_type"), nullable=False, server_default="web"),
        sa.Column("user_agent", sa.String(255), nullable=True),
        sa.Column("last_ip", sa.String(45), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("first_seen_at", mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS),
        sa.Column("last_seen_at", mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS),
        sa.UniqueConstraint("client_uid", name="uq_client_devices_client_uid"),
        **MYSQL_OPTS,
    )
    op.create_index("ix_client_devices_last_seen_at", "client_devices", ["last_seen_at"])

    op.create_table(
        "camera_devices",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("camera_key", sa.String(128), nullable=False),
        sa.Column("device_id", sa.String(128), nullable=True),
        sa.Column("serial_number", sa.String(64), nullable=True),
        sa.Column("mac_address", sa.String(32), nullable=True),
        sa.Column("model", sa.String(128), nullable=True),
        sa.Column("transport", sa.String(32), nullable=True),
        sa.Column("last_ip", sa.String(45), nullable=True),
        sa.Column("display_name", sa.String(100), nullable=True),
        sa.Column("last_seen_at", mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS),
        sa.Column("created_at", mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS),
        sa.Column("updated_at", mysql.DATETIME(fsp=3), nullable=False, server_default=ON_UPDATE_NOW_MS),
        sa.UniqueConstraint("camera_key", name="uq_camera_devices_camera_key"),
        **MYSQL_OPTS,
    )
    op.create_index("ix_camera_devices_serial_number", "camera_devices", ["serial_number"])

    op.create_table(
        "camera_roi_profiles",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("camera_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("camera_devices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("x", mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("0")),
        sa.Column("y", mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("0")),
        sa.Column("width", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("height", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("frame_width", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("frame_height", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("updated_by_client_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("client_devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", mysql.DATETIME(fsp=3), nullable=False, server_default=ON_UPDATE_NOW_MS),
        sa.UniqueConstraint("camera_id", name="uq_camera_roi_profiles_camera_id"),
        **MYSQL_OPTS,
    )

    op.create_table(
        "detection_configs",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("camera_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("camera_devices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("params_json", sa.JSON(), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("1")),
        sa.Column("updated_by_client_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("client_devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS),
        sa.Column("updated_at", mysql.DATETIME(fsp=3), nullable=False, server_default=ON_UPDATE_NOW_MS),
        **MYSQL_OPTS,
    )
    op.create_index("ix_detection_configs_camera_active", "detection_configs", ["camera_id", "is_active"])

    op.create_table(
        "spot_references",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("camera_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("camera_devices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ref_key", sa.String(128), nullable=False),
        sa.Column("area_bucket_px2", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("x", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("y", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("width", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("height", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("area_px", sa.Float(), nullable=False),
        sa.Column("frame_index", mysql.BIGINT(unsigned=True), nullable=True),
        sa.Column("captured_at", mysql.DATETIME(fsp=3), nullable=False),
        sa.Column("source_image_path", sa.String(255), nullable=True),
        sa.Column("patch_path", sa.String(255), nullable=False),
        sa.Column("context_path", sa.String(255), nullable=True),
        sa.Column("context_x", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("context_y", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS),
        sa.UniqueConstraint("ref_key", name="uq_spot_references_ref_key"),
        **MYSQL_OPTS,
    )
    op.create_index("ix_spot_references_camera_bucket", "spot_references", ["camera_id", "area_bucket_px2"])

    op.create_table(
        "app_settings",
        sa.Column("setting_key", sa.String(64), primary_key=True),
        sa.Column("value_json", sa.JSON(), nullable=False),
        sa.Column("description", sa.String(255), nullable=True),
        sa.Column("updated_by_client_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("client_devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", mysql.DATETIME(fsp=3), nullable=False, server_default=ON_UPDATE_NOW_MS),
        **MYSQL_OPTS,
    )

    op.create_table(
        "detection_runs",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("run_uid", sa.String(36), nullable=False),
        sa.Column("camera_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("camera_devices.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("config_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("detection_configs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("started_by_client_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("client_devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.Enum("running", "stopped", "error", name="detection_run_status"), nullable=False, server_default="running"),
        sa.Column("roi_json", sa.JSON(), nullable=True),
        sa.Column("config_snapshot_json", sa.JSON(), nullable=True),
        sa.Column("processed_frames", mysql.BIGINT(unsigned=True), nullable=False, server_default=sa.text("0")),
        sa.Column("skipped_frames", mysql.BIGINT(unsigned=True), nullable=False, server_default=sa.text("0")),
        sa.Column("defect_frame_count", mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("0")),
        sa.Column("total_spot_count", mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("0")),
        sa.Column("started_at", mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS),
        sa.Column("ended_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.UniqueConstraint("run_uid", name="uq_detection_runs_run_uid"),
        **MYSQL_OPTS,
    )
    op.create_index("ix_detection_runs_camera_started", "detection_runs", ["camera_id", "started_at"])

    op.create_table(
        "defect_frames",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("event_uid", sa.CHAR(36), nullable=False),
        sa.Column("run_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("detection_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("camera_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("camera_devices.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("stream_epoch", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("frame_index", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("captured_at", mysql.DATETIME(fsp=3), nullable=False),
        sa.Column("defect_type", sa.Enum("spot", "paper_break", "both", name="defect_frame_type"), nullable=False, server_default="spot"),
        sa.Column("spot_count", mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("0")),
        sa.Column("frame_width", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("frame_height", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("image_path", sa.String(255), nullable=True),
        sa.Column("thumbnail_path", sa.String(255), nullable=True),
        sa.Column("elapsed_ms", sa.Float(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS),
        sa.UniqueConstraint("event_uid", name="uq_defect_frames_event_uid"),
        **MYSQL_OPTS,
    )
    op.create_index("ix_defect_frames_camera_captured", "defect_frames", ["camera_id", "captured_at"])
    op.create_index("ix_defect_frames_run_captured", "defect_frames", ["run_id", "captured_at"])

    op.create_table(
        "spot_defects",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("defect_frame_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("defect_frames.id", ondelete="CASCADE"), nullable=False),
        sa.Column("spot_no", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("track_id", mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("0")),
        sa.Column("x", sa.Integer(), nullable=False),
        sa.Column("y", sa.Integer(), nullable=False),
        sa.Column("width", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("height", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("center_x", sa.Float(), nullable=False),
        sa.Column("center_y", sa.Float(), nullable=False),
        sa.Column("area_px", sa.Float(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("width_mm", sa.Float(), nullable=True),
        sa.Column("height_mm", sa.Float(), nullable=True),
        sa.Column("area_mm2", sa.Float(), nullable=True),
        **MYSQL_OPTS,
    )
    op.create_index("ix_spot_defects_frame", "spot_defects", ["defect_frame_id"])
    op.create_index("ix_spot_defects_area_px", "spot_defects", ["area_px"])
    op.create_index("ix_spot_defects_area_mm2", "spot_defects", ["area_mm2"])

    op.create_table(
        "report_exports",
        sa.Column("id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True),
        sa.Column("run_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("detection_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by_client_id", mysql.BIGINT(unsigned=True), sa.ForeignKey("client_devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("filter_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.Enum("pending", "done", "cancelled", "error", name="report_export_status"), nullable=False, server_default="pending"),
        sa.Column("file_path", sa.String(255), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS),
        **MYSQL_OPTS,
    )
    op.create_index("ix_report_exports_created_at", "report_exports", ["created_at"])
    op.create_index("ix_report_exports_run_id", "report_exports", ["run_id"])


def downgrade() -> None:
    op.drop_table("report_exports")
    op.drop_table("spot_defects")
    op.drop_table("defect_frames")
    op.drop_table("detection_runs")
    op.drop_table("app_settings")
    op.drop_table("spot_references")
    op.drop_table("detection_configs")
    op.drop_table("camera_roi_profiles")
    op.drop_table("camera_devices")
    op.drop_table("client_devices")
