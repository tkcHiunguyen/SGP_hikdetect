"""Shared camera use cases used by every camera route."""

import asyncio
import logging
from dataclasses import asdict

from . import mvs
from .events import CameraEventPublisher, camera_events
from .errors import CameraConflictError, CameraNotFoundError
from .schemas import (
    AutoExposureRequest, AutoExposureStatusResponse, CameraConnectionStatus, CameraSummary, ConnectDeviceRequest,
    ImageQualityResponse, ImageQualityUpdateRequest, UserSetSaveRequest, UserSetSaveResponse,
)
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

    async def current_stream(self) -> StreamRuntime | None:
        # A preview reconnecting during Apply must wait for acquisition to resume.
        async with self._device_lock:
            return mvs.current_stream()

    async def _publish_connection(self, status: CameraConnectionStatus) -> CameraConnectionStatus:
        await self._events.publish_connection(status)
        return status

    async def connection_status(self) -> CameraConnectionStatus:
        async with self._device_lock:
            return await asyncio.to_thread(mvs.connection_status)

    async def image_quality(self, device_id: str, connection_id: str) -> ImageQualityResponse:
        async with self._device_lock:
            try:
                return await asyncio.to_thread(mvs.image_quality, device_id, connection_id)
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc

    async def update_image_quality(self, request: ImageQualityUpdateRequest) -> ImageQualityResponse:
        async with self._device_lock:
            try:
                return await asyncio.to_thread(mvs.set_image_quality, request)
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc

    async def auto_exposure_status(self, device_id: str, connection_id: str) -> AutoExposureStatusResponse:
        async with self._device_lock:
            try:
                return await asyncio.to_thread(mvs.auto_exposure_status, device_id, connection_id)
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc

    async def set_auto_exposure(self, request: AutoExposureRequest) -> AutoExposureStatusResponse:
        async with self._device_lock:
            try:
                status = await asyncio.to_thread(mvs.set_auto_exposure, request)
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc
            await self._events.publish_auto_exposure(status)
            return status

    async def refresh_connection_status(self) -> CameraConnectionStatus:
        async with self._device_lock:
            return await self._publish_connection(await asyncio.to_thread(mvs.connection_status))

    async def connect_device(self, request: ConnectDeviceRequest) -> CameraConnectionStatus:
        async with self._device_lock:
            current = next((device for device in self._devices or ()
                            if device.device_id == request.device_id), None)
            if current is None:
                raise CameraNotFoundError("Camera is not present in the latest scan")
            if asdict(current) != asdict(request):
                raise CameraConflictError("Camera information changed. Refresh the device list.")
            try:
                status = await asyncio.to_thread(mvs.connect_device, request.device_id)
            except LookupError as exc:
                raise CameraNotFoundError(str(exc)) from exc
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc
            return await self._publish_connection(status)

    async def _publish_after_error(self) -> None:
        # Acquisition can stop even when a later SDK call fails.
        try:
            await self._publish_connection(await asyncio.to_thread(mvs.connection_status))
        except (OSError, RuntimeError) as exc:
            logger.warning("Could not refresh camera connection after SDK error (%s).", exc)

    async def set_streaming(self, device_id: str, enabled: bool) -> CameraConnectionStatus:
        async with self._device_lock:
            try:
                status = await asyncio.to_thread(mvs.set_streaming, device_id, enabled)
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc
            except (OSError, RuntimeError):
                await self._publish_after_error()
                raise
            await self._publish_connection(status)
        if enabled and not status.streaming:
            raise RuntimeError("Camera acquisition stopped during startup")
        return status

    async def reboot_device(self, device_id: str, connection_id: str) -> CameraConnectionStatus:
        async with self._device_lock:
            try:
                await asyncio.to_thread(mvs.reboot_device, device_id, connection_id)
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc
            except (OSError, RuntimeError):
                await self._publish_after_error()
                raise
            return await self._publish_connection(CameraConnectionStatus(connected=False, device_id=None))

    async def save_user_set(self, request: UserSetSaveRequest) -> UserSetSaveResponse:
        async with self._device_lock:
            try:
                result = await asyncio.to_thread(mvs.save_user_set, request)
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc
            except (OSError, RuntimeError):
                await self._publish_after_error()
                raise
            if request.streaming and not result.streaming:
                await self._publish_after_error()
            return result

    async def disconnect_device(self, device_id: str) -> CameraConnectionStatus:
        async with self._device_lock:
            try:
                await asyncio.to_thread(mvs.disconnect_device, device_id)
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc
            return await self._publish_connection(CameraConnectionStatus(connected=False, device_id=None))

    def shutdown(self) -> None:
        try:
            mvs.close_sdk()
        finally:
            self._devices = None
            self._events.reset()


camera_service = CameraService(camera_events)
