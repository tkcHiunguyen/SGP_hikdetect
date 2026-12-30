"""Publish detection state and configuration over Socket.IO."""

from __future__ import annotations

import asyncio
import logging

from ...socket import register_connect_hook, socket_server
from .schemas import DetectionConfigurationResponse, DetectionStatusResponse

logger = logging.getLogger("uvicorn.hik")

DETECTION_STATE_EVENT = "detection-state"
DETECTION_CONFIG_EVENT = "detection-configuration"
DETECTION_ERROR_EVENT = "detection-error"


class DetectionEventPublisher:
    def __init__(self, server=socket_server):
        self._server = server
        self._lock = asyncio.Lock()
        self.reset()

    def reset(self) -> None:
        self._last_state = DetectionStatusResponse()
        self._last_config: DetectionConfigurationResponse | None = None

    async def _emit(self, event: str, data: dict, sid: str | None = None) -> bool:
        try:
            await self._server.emit(event, data, to=sid)
        except Exception as exc:
            logger.warning("Could not publish %s (%s).", event, exc)
            return False
        return True

    async def publish_state(self, state: DetectionStatusResponse, sid: str | None = None) -> None:
        async with self._lock:
            self._last_state = state
            await self._emit(DETECTION_STATE_EVENT, state.model_dump(), sid)

    async def publish_configuration(self, config: DetectionConfigurationResponse, sid: str | None = None) -> None:
        async with self._lock:
            self._last_config = config
            await self._emit(DETECTION_CONFIG_EVENT, config.model_dump(), sid)

    async def publish_error(self, message: str, *, device_id: str | None = None, connection_id: str | None = None) -> None:
        async with self._lock:
            await self._emit(
                DETECTION_ERROR_EVENT,
                {"message": message, "device_id": device_id, "connection_id": connection_id},
                None,
            )

    async def replay(self, sid: str, state: DetectionStatusResponse, config: DetectionConfigurationResponse) -> None:
        async with self._lock:
            if state.state != "idle":
                await self._emit(DETECTION_STATE_EVENT, state.model_dump(), sid)
            if self._last_config is not None:
                await self._emit(DETECTION_CONFIG_EVENT, config.model_dump(), sid)


detection_events = DetectionEventPublisher()


def register_detection_socket_handlers(
    detection_service,
    publisher: DetectionEventPublisher = detection_events,
) -> None:
    async def on_connect(sid, _environ, _auth=None):
        state = await detection_service.status()
        config = await detection_service.configuration()
        await publisher.replay(sid, state, config)

    register_connect_hook("detection", on_connect)
