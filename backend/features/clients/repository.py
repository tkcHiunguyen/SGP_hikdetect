"""Async MySQL repository for client_devices persistence."""

from __future__ import annotations

from datetime import datetime, timezone
import logging

from sqlalchemy import desc, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from ...db.connection import current_engine, get_db_session
from ...db.models import ClientDevice
from .schemas import ClientDeviceResponse

logger = logging.getLogger("uvicorn.hik")


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ClientDeviceRepository:
    """Read/write operations against client_devices with graceful DB-offline fallback."""

    def is_available(self) -> bool:
        return current_engine() is not None

    async def upsert(
        self,
        *,
        client_uid: str,
        client_type: str,
        label: str | None,
        overwrite_label: bool = False,
        os_name: str | None,
        browser_name: str | None,
        screen_resolution: str | None,
        device_pixel_ratio: float | None,
        timezone_name: str | None,
        user_agent: str | None,
        last_ip: str | None,
        is_active: bool,
    ) -> ClientDeviceResponse | None:
        if not self.is_available():
            return None
        now = _utc_now_naive()
        try:
            async for session in get_db_session():
                row = await session.scalar(select(ClientDevice).where(ClientDevice.client_uid == client_uid))
                if row is None:
                    row = ClientDevice(
                        client_uid=client_uid,
                        label=label,
                        client_type=client_type,
                        os_name=os_name,
                        browser_name=browser_name,
                        screen_resolution=screen_resolution,
                        device_pixel_ratio=device_pixel_ratio,
                        timezone=timezone_name,
                        user_agent=user_agent,
                        last_ip=last_ip,
                        is_active=is_active,
                        first_seen_at=now,
                        last_seen_at=now,
                    )
                    session.add(row)
                else:
                    if label and (overwrite_label or not row.label):
                        row.label = label
                    row.client_type = client_type
                    if os_name is not None:
                        row.os_name = os_name
                    if browser_name is not None:
                        row.browser_name = browser_name
                    if screen_resolution is not None:
                        row.screen_resolution = screen_resolution
                    if device_pixel_ratio is not None:
                        row.device_pixel_ratio = device_pixel_ratio
                    if timezone_name is not None:
                        row.timezone = timezone_name
                    if user_agent is not None:
                        row.user_agent = user_agent
                    if last_ip is not None:
                        row.last_ip = last_ip
                    row.is_active = is_active
                    row.last_seen_at = now
                try:
                    await session.commit()
                except IntegrityError:
                    await session.rollback()
                    row = await session.scalar(select(ClientDevice).where(ClientDevice.client_uid == client_uid))
                    if row is None:
                        return None
                    row.is_active = is_active
                    row.last_seen_at = now
                    await session.commit()
                await session.refresh(row)
                return ClientDeviceResponse.model_validate(row)
        except (SQLAlchemyError, OSError) as exc:
            logger.warning("Could not upsert client device '%s' (%s).", client_uid, exc)
        return None

    async def mark_inactive(self, client_uid: str) -> None:
        if not self.is_available():
            return
        now = _utc_now_naive()
        try:
            async for session in get_db_session():
                await session.execute(
                    update(ClientDevice)
                    .where(ClientDevice.client_uid == client_uid)
                    .values(is_active=False, last_seen_at=now)
                )
                await session.commit()
        except (SQLAlchemyError, OSError) as exc:
            logger.warning("Could not mark client '%s' inactive (%s).", client_uid, exc)

    async def reset_all_inactive(self) -> None:
        if not self.is_available():
            return
        try:
            async for session in get_db_session():
                await session.execute(update(ClientDevice).where(ClientDevice.is_active.is_(True)).values(is_active=False))
                await session.commit()
        except (SQLAlchemyError, OSError) as exc:
            logger.warning("Could not reset active client flags (%s).", exc)

    async def list_all(self) -> list[ClientDeviceResponse]:
        if not self.is_available():
            return []
        try:
            async for session in get_db_session():
                result = await session.scalars(
                    select(ClientDevice).order_by(desc(ClientDevice.is_active), desc(ClientDevice.last_seen_at))
                )
                return [ClientDeviceResponse.model_validate(row) for row in result.all()]
        except (SQLAlchemyError, OSError) as exc:
            logger.warning("Could not list client devices (%s).", exc)
        return []
