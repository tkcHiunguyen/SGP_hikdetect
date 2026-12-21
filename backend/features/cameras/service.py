"""Shared camera use cases used by every camera route."""

import asyncio
import logging
from dataclasses import asdict

from . import mvs
from .events import CameraEventPublisher, camera_events
from .errors import CameraConflictError, CameraNotFoundError
from .schemas import CameraConnectionStatus, CameraSummary, ConnectDeviceRequest
from .stream_runtime import StreamRuntime

logger = logging.getLogger("uvicorn.hik")


class CameraService:
    def __init__(self, events: CameraEventPublisher | None = None):
        self._device_lock = asyncio.Lock()
        self._devices: list[CameraSummary] | None = None
        self._events = events if events is not None else CameraEventPublisher()

    async def scan_devices(self) -> list[CameraSummary]:
        async with self._device_lock:
            logger.info("Scanning for cameras.")
            devices = await asyncio.to_thread(mvs.enumerate_devices)
            logger.info("Camera scan complete (%d found).", len(devices))
            self._devices = devices
        await self._events.publish_devices(devices)
        return devices

    def current_devices(self) -> list[CameraSummary] | None:
        return self._devices.copy() if self._devices is not None else None

    @staticmethod
    def current_stream() -> StreamRuntime | None:
        return mvs.current_stream()

    @staticmethod
    def _status(device_id: str | None) -> CameraConnectionStatus:
        stream = mvs.current_stream()
        return CameraConnectionStatus(
            connected=device_id is not None, device_id=device_id,
            streaming=stream is not None and stream.device_id == device_id,
        )

    async def _publish_connection(self, device_id: str | None) -> CameraConnectionStatus:
        status = self._status(device_id)
        await self._events.publish_connection(status)
        return status

    async def connection_status(self) -> CameraConnectionStatus:
        async with self._device_lock:
            return self._status(await asyncio.to_thread(mvs.connected_device_id))

    async def refresh_connection_status(self) -> CameraConnectionStatus:
        status = await self.connection_status()
        await self._events.publish_connection(status)
        return status

    async def connect_device(self, request: ConnectDeviceRequest) -> CameraConnectionStatus:
        async with self._device_lock:
            current = next((device for device in self._devices or ()
                            if device.device_id == request.device_id), None)
            if current is None:
                raise CameraNotFoundError("Camera is not present in the latest scan")
            if asdict(current) != asdict(request):
                raise CameraConflictError("Camera information changed. Refresh the device list.")
            try:
                await asyncio.to_thread(mvs.connect_device, request.device_id)
            except LookupError as exc:
                raise CameraNotFoundError(str(exc)) from exc
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc
        return await self._publish_connection(request.device_id)

    async def set_streaming(self, device_id: str, enabled: bool) -> CameraConnectionStatus:
        async with self._device_lock:
            try:
                await asyncio.to_thread(mvs.set_streaming, device_id, enabled)
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc
            except (OSError, RuntimeError):
                try:
                    await self._publish_connection(await asyncio.to_thread(mvs.connected_device_id))
                except (OSError, RuntimeError) as exc:
                    logger.warning("Could not refresh camera connection after stream error (%s).", exc)
                raise
        status = await self._publish_connection(device_id)
        if enabled and not status.streaming:
            raise RuntimeError("Camera acquisition stopped during startup")
        return status

    async def disconnect_device(self, device_id: str) -> CameraConnectionStatus:
        async with self._device_lock:
            try:
                await asyncio.to_thread(mvs.disconnect_device, device_id)
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc
        return await self._publish_connection(None)

    def shutdown(self) -> None:
        try:
            mvs.close_sdk()
        finally:
            self._devices = None
            self._events.reset()


camera_service = CameraService(camera_events)
