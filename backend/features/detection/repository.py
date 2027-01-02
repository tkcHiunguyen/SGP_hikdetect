"""Async MySQL repository for per-camera detection_configs."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from ...db.connection import current_engine, get_db_session
from ...db.models import CameraDevice, ClientDevice, DetectionConfig
from ..cameras.repository import _upsert_camera_row, build_camera_key
from ..cameras.schemas import CameraSummary

logger = logging.getLogger("uvicorn.hik")

DEFAULT_CONFIG_NAME = "default"
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _normalize_client_uid(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower()
    return cleaned if UUID_RE.match(cleaned) else None


async def _find_active_config(session: AsyncSession, camera_id: int) -> DetectionConfig | None:
    return await session.scalar(
        select(DetectionConfig)
        .where(DetectionConfig.camera_id == camera_id, DetectionConfig.is_active.is_(True))
        .order_by(DetectionConfig.id.desc())
        .limit(1)
    )


class DetectionRepository:
    """Persist per-camera detection settings and clean paper reference metadata in MySQL."""

    def is_available(self) -> bool:
        return current_engine() is not None

    async def get_paper_reference(self, camera_key: str) -> tuple[dict[str, Any], int] | None:
        if not self.is_available():
            return None
        try:
            async for session in get_db_session():
                camera = await session.scalar(select(CameraDevice).where(CameraDevice.camera_key == camera_key))
                if camera is None:
                    return None
                config = await _find_active_config(session, int(camera.id))
                if config is None or not isinstance(config.params_json, dict):
                    return None
                reference = config.params_json.get("paper_reference")
                if not isinstance(reference, dict):
                    return None
                return dict(reference), int(config.version)
        except (SQLAlchemyError, OSError) as exc:
            logger.warning("Could not load paper reference for camera '%s' (%s).", camera_key, exc)
        return None

    async def save_paper_reference(
        self,
        device: CameraSummary,
        reference: dict[str, Any] | None,
        *,
        client_uid: str | None = None,
    ) -> tuple[bool, int]:
        if not self.is_available():
            return False, 0
        key = build_camera_key(device)
        if key is None:
            return False, 0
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
                    config = await _find_active_config(session, int(camera.id))
                    if config is None:
                        params: dict[str, Any] = {}
                        if reference is not None:
                            params["paper_reference"] = dict(reference)
                        config = DetectionConfig(
                            camera_id=int(camera.id),
                            name=DEFAULT_CONFIG_NAME,
                            is_active=True,
                            params_json=params,
                            version=1,
                            updated_by_client_id=client_id,
                            created_at=now,
                            updated_at=now,
                        )
                        session.add(config)
                    else:
                        next_params = dict(config.params_json) if isinstance(config.params_json, dict) else {}
                        if reference is None:
                            next_params.pop("paper_reference", None)
                        else:
                            next_params["paper_reference"] = dict(reference)
                        config.params_json = next_params
                        config.version = int(config.version) + 1
                        if client_id is not None:
                            config.updated_by_client_id = client_id
                        config.updated_at = now
                    try:
                        await session.commit()
                        return True, int(config.version)
                    except IntegrityError:
                        await session.rollback()
                        if attempt == 1:
                            raise
        except (SQLAlchemyError, OSError) as exc:
            logger.warning("Could not save paper reference for camera '%s' (%s).", key, exc)
            return False, 0
        return False, 0
