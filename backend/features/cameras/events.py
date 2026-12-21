"""Publish camera snapshots and replay the latest state to a joining client."""

import asyncio
import logging
from collections import Counter
from dataclasses import asdict

from ...socket import socket_server
from .schemas import CameraConnectionStatus, CameraSummary

logger = logging.getLogger("uvicorn.hik")
DEVICE_LIST_EVENT = "camera-devices"
CONNECTION_EVENT = "camera-connection"


class CameraEventPublisher:
    def __init__(self, server=socket_server):
        self._server = server
        self._lock = asyncio.Lock()
        self.reset()

    def reset(self) -> None:
        self._last_devices: Counter[CameraSummary] | None = None
        self._last_connection: tuple[str | None, bool] = (None, False)

    async def _emit(self, event, data, sid) -> bool:
        try:
            await self._server.emit(event, data, to=sid)
        except Exception as exc:
            logger.warning("Could not publish %s (%s).", event, exc)
            return False
        return True

    async def publish_devices(self, devices: list[CameraSummary], sid: str | None = None) -> None:
        async with self._lock:
            snapshot = Counter(devices)
            if sid is None and snapshot == self._last_devices:
                return
            sent = await self._emit(DEVICE_LIST_EVENT, [asdict(device) for device in devices], sid)
            if sid is None:
                # A replay to one client cannot acknowledge a failed broadcast.
                self._last_devices = snapshot if sent else None

    async def publish_connection(self, status: CameraConnectionStatus, sid: str | None = None) -> None:
        async with self._lock:
            connection = (status.device_id, status.streaming)
            changed = connection != self._last_connection
            if changed or sid is not None:
                if await self._emit(CONNECTION_EVENT, status.model_dump(), None if changed else sid):
                    self._last_connection = connection


camera_events = CameraEventPublisher()


def register_camera_socket_handlers(camera_service, publisher: CameraEventPublisher = camera_events) -> None:
    @socket_server.event
    async def connect(sid, _environ, _auth=None):
        devices = camera_service.current_devices()
        if devices is not None:
            await publisher.publish_devices(devices, sid)
        await publisher.publish_connection(await camera_service.connection_status(), sid)
