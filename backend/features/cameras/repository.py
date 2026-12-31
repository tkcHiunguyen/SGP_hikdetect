"""Async MySQL repository for camera_devices and camera_roi_profiles."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import re

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from ...db.connection import current_engine, get_db_session
from ...db.models import CameraDevice, CameraRoiProfile, ClientDevice
from .schemas import CameraRoiRect, CameraSummary

logger = logging.getLogger("uvicorn.hik")

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _clean(value: str | None, max_length: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned[:max_length] if cleaned else None


def build_camera_key(device: CameraSummary) -> str | None:
    """Build a stable hardware key that survives GigE IP changes, or None if unidentifiable."""
    serial = _clean(device.serial, 64)
    transport = _clean(device.transport, 32) or "Camera"
    if serial:
        return f"{transport}:{serial}"[:128]
    mac = _clean(device.mac_address, 32)
    if mac:
        return f"mac:{mac.upper()}"[:128]
    device_id = _clean(device.device_id, 120)
    if device_id:
        return f"id:{device_id}"[:128]
    return None


def _normalize_client_uid(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower()
    return cleaned if UUID_RE.match(cleaned) else None


async def _upsert_camera_row(session: AsyncSession, device: CameraSummary, key: str, now: datetime) -> CameraDevice:
    row = await session.scalar(select(CameraDevice).where(CameraDevice.camera_key == key))
    if row is None:
        row = CameraDevice(
            camera_key=key,
            device_id=_clean(device.device_id, 128),
            serial_number=_clean(device.serial, 64),
            mac_address=_clean(device.mac_address, 32),
            model=_clean(device.model, 128),
            transport=_clean(device.transport, 32),
            last_ip=_clean(device.ip, 45),
            last_seen_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        return row
    if device.device_id:
        row.device_id = _clean(device.device_id, 128)
    if device.serial:
        row.serial_number = _clean(device.serial, 64)
    if device.mac_address:
        row.mac_address = _clean(device.mac_address, 32)
    if device.model:
        row.model = _clean(device.model, 128)
    if device.transport:
        row.transport = _clean(device.transport, 32)
    if device.ip:
        row.last_ip = _clean(device.ip, 45)
    row.last_seen_at = now
    row.updated_at = now
    return row


async def _upsert_roi_row(
    session: AsyncSession,
    *,
    camera_id: int,
    enabled: bool,
    rect: CameraRoiRect,
    frame_width: int,
    frame_height: int,
    client_id: int | None,
    now: datetime,
) -> CameraRoiProfile:
    profile = await session.scalar(select(CameraRoiProfile).where(CameraRoiProfile.camera_id == camera_id))
    if profile is None:
        profile = CameraRoiProfile(
            camera_id=camera_id,
            enabled=enabled,
            x=rect.x,
            y=rect.y,
            width=rect.width,
            height=rect.height,
            frame_width=frame_width,
            frame_height=frame_height,
            updated_by_client_id=client_id,
            updated_at=now,
        )
        session.add(profile)
        return profile
    profile.enabled = enabled
    profile.x = rect.x
    profile.y = rect.y
    profile.width = rect.width
    profile.height = rect.height
    profile.frame_width = frame_width
    profile.frame_height = frame_height
    if client_id is not None:
        profile.updated_by_client_id = client_id
    profile.updated_at = now
    return profile


class CameraRepository:
    """Persist discovered cameras and per-camera ROI profiles in MySQL."""

    def is_available(self) -> bool:
        return current_engine() is not None

    async def upsert_cameras(self, devices: list[CameraSummary]) -> None:
        if not devices or not self.is_available():
            return
        deduped: dict[str, CameraSummary] = {}
        for device in devices:
            key = build_camera_key(device)
            if key is not None:
                deduped[key] = device
        if not deduped:
            return
        now = _utc_now_naive()
        try:
            async for session in get_db_session():
                for key, device in deduped.items():
                    await _upsert_camera_row(session, device, key, now)
                try:
                    await session.commit()
                except IntegrityError:
                    await session.rollback()
                    for key, device in deduped.items():
                        await _upsert_camera_row(session, device, key, now)
                    await session.commit()
        except (SQLAlchemyError, OSError) as exc:
            logger.warning("Could not persist discovered cameras (%s).", exc)

    async def upsert_camera(self, device: CameraSummary) -> int | None:
        if not self.is_available():
            return None
        key = build_camera_key(device)
        if key is None:
            return None
        now = _utc_now_naive()
        try:
            async for session in get_db_session():
                row = await _upsert_camera_row(session, device, key, now)
                try:
                    await session.commit()
                except IntegrityError:
                    await session.rollback()
                    row = await session.scalar(select(CameraDevice).where(CameraDevice.camera_key == key))
                    if row is None:
                        return None
                    row.last_seen_at = now
                    row.updated_at = now
                    await session.commit()
                await session.refresh(row)
                return int(row.id)
        except (SQLAlchemyError, OSError) as exc:
            logger.warning("Could not persist camera '%s' (%s).", key, exc)
        return None

    async def get_roi(self, camera_key: str) -> tuple[bool, CameraRoiRect, int, int] | None:
        if not self.is_available():
            return None
        try:
            async for session in get_db_session():
                camera = await session.scalar(select(CameraDevice).where(CameraDevice.camera_key == camera_key))
                if camera is None:
                    return None
                profile = await session.scalar(
                    select(CameraRoiProfile).where(CameraRoiProfile.camera_id == camera.id)
                )
                if profile is None:
                    return None
                return (
                    bool(profile.enabled),
                    CameraRoiRect(x=profile.x, y=profile.y, width=profile.width, height=profile.height),
                    int(profile.frame_width),
                    int(profile.frame_height),
                )
        except (SQLAlchemyError, OSError) as exc:
            logger.warning("Could not load ROI for camera '%s' (%s).", camera_key, exc)
        return None

    async def save_roi(
        self,
        device: CameraSummary,
        *,
        enabled: bool,
        rect: CameraRoiRect,
        frame_width: int,
        frame_height: int,
        client_uid: str | None = None,
    ) -> bool:
        if not self.is_available():
            return False
        key = build_camera_key(device)
        if key is None:
            return False
        now = _utc_now_naive()
        clean_uid = _normalize_client_uid(client_uid)
        try:
            async for session in get_db_session():
                client_id: int | None = None
                if clean_uid is not None:
                    client = await session.scalar(select(ClientDevice).where(ClientDevice.client_uid == clean_uid))
                    if client is not None:
                        client_id = int(client.id)

                for attempt in range(2):
                    camera = await _upsert_camera_row(session, device, key, now)
                    await session.flush()
                    await _upsert_roi_row(
                        session,
                        camera_id=int(camera.id),
                        enabled=enabled,
                        rect=rect,
                        frame_width=frame_width,
                        frame_height=frame_height,
                        client_id=client_id,
                        now=now,
                    )
                    try:
                        await session.commit()
                        return True
                    except IntegrityError:
                        await session.rollback()
                        if attempt == 1:
                            raise
        except (SQLAlchemyError, OSError) as exc:
            logger.warning("Could not save ROI for camera '%s' (%s).", key, exc)
            return False
        return False
