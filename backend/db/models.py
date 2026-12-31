"""SQLAlchemy 2.0 ORM models for the HIKDetectWeb MySQL 8 schema."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from .connection import Base

MYSQL_TABLE_ARGS: dict[str, str] = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}

NOW_MS = sa.text("CURRENT_TIMESTAMP(3)")
ON_UPDATE_NOW_MS = sa.text("CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3)")


def _table_args(*items: sa.SchemaItem) -> tuple[Any, ...]:
    return (*items, MYSQL_TABLE_ARGS)


class ClientDevice(Base):
    __tablename__ = "client_devices"
    __table_args__ = _table_args(
        sa.Index("ix_client_devices_last_seen_at", "last_seen_at"),
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    client_uid: Mapped[str] = mapped_column(sa.CHAR(36), nullable=False, unique=True)
    label: Mapped[str | None] = mapped_column(sa.String(100), nullable=True)
    client_type: Mapped[str] = mapped_column(
        sa.Enum("web", "desktop", name="client_device_type"),
        nullable=False,
        server_default="web",
    )
    os_name: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    browser_name: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    screen_resolution: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    device_pixel_ratio: Mapped[float | None] = mapped_column(sa.Float(), nullable=True)
    timezone: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)
    last_ip: Mapped[str | None] = mapped_column(sa.String(45), nullable=True)
    is_active: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, server_default=sa.text("1"))
    first_seen_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS)
    last_seen_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS)


class CameraDevice(Base):
    __tablename__ = "camera_devices"
    __table_args__ = _table_args(
        sa.Index("ix_camera_devices_serial_number", "serial_number"),
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    camera_key: Mapped[str] = mapped_column(sa.String(128), nullable=False, unique=True)
    device_id: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    serial_number: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    mac_address: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    model: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    transport: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    last_ip: Mapped[str | None] = mapped_column(sa.String(45), nullable=True)
    display_name: Mapped[str | None] = mapped_column(sa.String(100), nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS)
    created_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS)
    updated_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=ON_UPDATE_NOW_MS)


class CameraRoiProfile(Base):
    __tablename__ = "camera_roi_profiles"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    camera_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("camera_devices.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    enabled: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, server_default=sa.text("0"))
    x: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("0"))
    y: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("0"))
    width: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    height: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    frame_width: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    frame_height: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    updated_by_client_id: Mapped[int | None] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("client_devices.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=ON_UPDATE_NOW_MS)


class DetectionConfig(Base):
    __tablename__ = "detection_configs"
    __table_args__ = _table_args(
        sa.Index("ix_detection_configs_camera_active", "camera_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    camera_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("camera_devices.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(sa.String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, server_default=sa.text("0"))
    params_json: Mapped[dict[str, Any]] = mapped_column(sa.JSON(), nullable=False)
    version: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("1"))
    updated_by_client_id: Mapped[int | None] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("client_devices.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS)
    updated_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=ON_UPDATE_NOW_MS)


class SpotReference(Base):
    __tablename__ = "spot_references"
    __table_args__ = _table_args(
        sa.Index("ix_spot_references_camera_bucket", "camera_id", "area_bucket_px2"),
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    camera_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("camera_devices.id", ondelete="CASCADE"),
        nullable=False,
    )
    ref_key: Mapped[str] = mapped_column(sa.String(128), nullable=False, unique=True)
    area_bucket_px2: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    x: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    y: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    width: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    height: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    area_px: Mapped[float] = mapped_column(sa.Float(), nullable=False)
    frame_index: Mapped[int | None] = mapped_column(mysql.BIGINT(unsigned=True), nullable=True)
    captured_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False)
    source_image_path: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)
    patch_path: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    context_path: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)
    context_x: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), nullable=True)
    context_y: Mapped[int | None] = mapped_column(mysql.INTEGER(unsigned=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS)


class DetectionRun(Base):
    __tablename__ = "detection_runs"
    __table_args__ = _table_args(
        sa.Index("ix_detection_runs_camera_started", "camera_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    run_uid: Mapped[str] = mapped_column(sa.String(36), nullable=False, unique=True)
    camera_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("camera_devices.id", ondelete="RESTRICT"),
        nullable=False,
    )
    config_id: Mapped[int | None] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("detection_configs.id", ondelete="SET NULL"),
        nullable=True,
    )
    started_by_client_id: Mapped[int | None] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("client_devices.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        sa.Enum("running", "stopped", "error", name="detection_run_status"),
        nullable=False,
        server_default="running",
    )
    roi_json: Mapped[dict[str, Any] | None] = mapped_column(sa.JSON(), nullable=True)
    config_snapshot_json: Mapped[dict[str, Any] | None] = mapped_column(sa.JSON(), nullable=True)
    processed_frames: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True), nullable=False, server_default=sa.text("0")
    )
    skipped_frames: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True), nullable=False, server_default=sa.text("0")
    )
    defect_frame_count: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("0")
    )
    total_spot_count: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("0")
    )
    started_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS)
    ended_at: Mapped[datetime | None] = mapped_column(mysql.DATETIME(fsp=3), nullable=True)
    error_message: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)


class DefectFrame(Base):
    __tablename__ = "defect_frames"
    __table_args__ = _table_args(
        sa.Index("ix_defect_frames_camera_captured", "camera_id", "captured_at"),
        sa.Index("ix_defect_frames_run_captured", "run_id", "captured_at"),
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    event_uid: Mapped[str] = mapped_column(sa.CHAR(36), nullable=False, unique=True)
    run_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("detection_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    camera_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("camera_devices.id", ondelete="RESTRICT"),
        nullable=False,
    )
    stream_epoch: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), nullable=False)
    frame_index: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False)
    defect_type: Mapped[str] = mapped_column(
        sa.Enum("spot", "paper_break", "both", name="defect_frame_type"),
        nullable=False,
        server_default="spot",
    )
    spot_count: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("0"))
    frame_width: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    frame_height: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    image_path: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)
    thumbnail_path: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)
    elapsed_ms: Mapped[float] = mapped_column(sa.Float(), nullable=False, server_default=sa.text("0"))
    created_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS)


class SpotDefect(Base):
    __tablename__ = "spot_defects"
    __table_args__ = _table_args(
        sa.Index("ix_spot_defects_frame", "defect_frame_id"),
        sa.Index("ix_spot_defects_area_px", "area_px"),
        sa.Index("ix_spot_defects_area_mm2", "area_mm2"),
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    defect_frame_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("defect_frames.id", ondelete="CASCADE"),
        nullable=False,
    )
    spot_no: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    track_id: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False, server_default=sa.text("0"))
    x: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    y: Mapped[int] = mapped_column(sa.Integer(), nullable=False)
    width: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    height: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    center_x: Mapped[float] = mapped_column(sa.Float(), nullable=False)
    center_y: Mapped[float] = mapped_column(sa.Float(), nullable=False)
    area_px: Mapped[float] = mapped_column(sa.Float(), nullable=False)
    score: Mapped[float] = mapped_column(sa.Float(), nullable=False)
    confidence: Mapped[float] = mapped_column(sa.Float(), nullable=False)
    width_mm: Mapped[float | None] = mapped_column(sa.Float(), nullable=True)
    height_mm: Mapped[float | None] = mapped_column(sa.Float(), nullable=True)
    area_mm2: Mapped[float | None] = mapped_column(sa.Float(), nullable=True)


class AppSetting(Base):
    __tablename__ = "app_settings"
    __table_args__ = MYSQL_TABLE_ARGS

    setting_key: Mapped[str] = mapped_column(sa.String(64), primary_key=True)
    value_json: Mapped[Any] = mapped_column(sa.JSON(), nullable=False)
    description: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)
    updated_by_client_id: Mapped[int | None] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("client_devices.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=ON_UPDATE_NOW_MS)


class ReportExport(Base):
    __tablename__ = "report_exports"
    __table_args__ = _table_args(
        sa.Index("ix_report_exports_created_at", "created_at"),
        sa.Index("ix_report_exports_run_id", "run_id"),
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    run_id: Mapped[int | None] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("detection_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_client_id: Mapped[int | None] = mapped_column(
        mysql.BIGINT(unsigned=True),
        sa.ForeignKey("client_devices.id", ondelete="SET NULL"),
        nullable=True,
    )
    filter_json: Mapped[dict[str, Any]] = mapped_column(sa.JSON(), nullable=False)
    status: Mapped[str] = mapped_column(
        sa.Enum("pending", "done", "cancelled", "error", name="report_export_status"),
        nullable=False,
        server_default="pending",
    )
    file_path: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)
    error_message: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=3), nullable=False, server_default=NOW_MS)
