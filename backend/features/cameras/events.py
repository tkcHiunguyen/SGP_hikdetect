"""Publish camera snapshots and replay the latest state to a joining client."""

import asyncio
import logging
from collections import Counter
from dataclasses import asdict

from ...socket import register_connect_hook, socket_server
from .schemas import (
    AutoExposureStatusResponse, CameraConnectionStatus, CameraRoiResponse, CameraSummary, RecordingStatusResponse,
)

logger = logging.getLogger("uvicorn.hik")
DEVICE_LIST_EVENT = "camera-devices"
CONNECTION_EVENT = "camera-connection"
AUTO_EXPOSURE_EVENT = "camera-auto-exposure"
RECORDING_EVENT = "camera-recording"
ROI_EVENT = "camera-roi"


class CameraEventPublisher:
    def __init__(self, server=socket_server):
        self._server = server
        self._lock = asyncio.Lock()
        self.reset()

    def reset(self) -> None:
        self._last_devices: Counter[CameraSummary] | None = None
        self._last_connection = CameraConnectionStatus(connected=False, device_id=None)
        self._last_auto_exposure: AutoExposureStatusResponse | None = None
        self._last_recording = RecordingStatusResponse()
        self._last_roi: CameraRoiResponse | None = None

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
            if (
                not status.connected
                or self._last_auto_exposure is not None
                and (
                    self._last_auto_exposure.device_id != status.device_id
                    or self._last_auto_exposure.connection_id != status.connection_id
                )
            ):
                self._last_auto_exposure = None
            if (
                not status.connected
                or self._last_roi is not None
                and (
                    self._last_roi.device_id != status.device_id
                    or self._last_roi.connection_id != status.connection_id
                )
            ):
                self._last_roi = None
            changed = status != self._last_connection
            if changed or sid is not None:
                if await self._emit(CONNECTION_EVENT, status.model_dump(), None if changed else sid):
                    self._last_connection = status

    async def publish_auto_exposure(self, status: AutoExposureStatusResponse) -> None:
        """Broadcast confirmed control changes so every open tab sees the same state."""
        async with self._lock:
            self._last_auto_exposure = status
            await self._emit(AUTO_EXPOSURE_EVENT, status.model_dump(), None)

    async def replay_auto_exposure(self, device_id: str, connection_id: str, sid: str) -> None:
        """Replay the current session's confirmed state to one newly joined tab."""
        async with self._lock:
            status = self._last_auto_exposure
            if status is None or status.device_id != device_id or status.connection_id != connection_id:
                return
            await self._emit(AUTO_EXPOSURE_EVENT, status.model_dump(), sid)

    async def publish_recording(self, status: RecordingStatusResponse) -> None:
        """Broadcast recording lifecycle updates so every open tab stays synchronized."""
        async with self._lock:
            self._last_recording = status
            await self._emit(RECORDING_EVENT, status.model_dump(), None)

    async def replay_recording(self, sid: str) -> None:
        """Replay active recording state to one newly joined tab."""
        async with self._lock:
            if self._last_recording.state == "idle":
                return
            await self._emit(RECORDING_EVENT, self._last_recording.model_dump(), sid)

    async def publish_roi(self, status: CameraRoiResponse) -> None:
        """Broadcast confirmed ROI changes so every open tab sees the same profile."""
        async with self._lock:
            self._last_roi = status
            await self._emit(ROI_EVENT, status.model_dump(), None)

    async def replay_roi(self, device_id: str, connection_id: str, sid: str) -> None:
        """Replay the current session's confirmed ROI to one newly joined tab."""
        async with self._lock:
            status = self._last_roi
            if status is None or status.device_id != device_id or status.connection_id != connection_id:
                return
            await self._emit(ROI_EVENT, status.model_dump(), sid)


camera_events = CameraEventPublisher()


def register_camera_socket_handlers(camera_service, publisher: CameraEventPublisher = camera_events) -> None:
    async def on_connect(sid, _environ, _auth=None):
        devices = camera_service.current_devices()
        if devices is not None:
            await publisher.publish_devices(devices, sid)
        status = await camera_service.connection_status()
        await publisher.publish_connection(status, sid)
        if status.connected:
            await publisher.replay_auto_exposure(status.device_id, status.connection_id, sid)
            await publisher.replay_roi(status.device_id, status.connection_id, sid)
        await publisher.replay_recording(sid)

    register_connect_hook("cameras", on_connect)
