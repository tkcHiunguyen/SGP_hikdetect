"""Shared camera use cases used by every camera route."""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from . import mvs
from .errors import CameraConflictError, CameraNotFoundError, CameraParameterError
from .events import CameraEventPublisher, camera_events
from .recorder import (
    FFmpegMp4Writer, RecordingFileManager, RecordingResult, VideoRecorder, build_download_filename,
    choose_recording_fps,
)
from .repository import CameraRepository, build_camera_key
from .schemas import (
    AutoExposureRequest, AutoExposureStatusResponse, CameraConnectionStatus, CameraRoiResponse,
    CameraRoiUpdateRequest, CameraSummary, ConnectDeviceRequest, DiscardRecordingResponse, ImageQualityResponse,
    ImageQualityUpdateRequest, RecordingStatusResponse, UserSetSaveRequest, UserSetSaveResponse,
)
from .stream_runtime import Frame, StreamRuntime

logger = logging.getLogger("uvicorn.hik")


class CameraService:
    def __init__(
        self,
        events: CameraEventPublisher | None = None,
        *,
        recording_files: RecordingFileManager | None = None,
        writer_factory: Callable = FFmpegMp4Writer,
        repository: CameraRepository | None = None,
        roi_lock_check: Callable[[], bool] | None = None,
    ):
        self._device_lock = asyncio.Lock()
        self._devices: list[CameraSummary] | None = None
        self._connected_summary: CameraSummary | None = None
        self._connected_connection_id: str | None = None
        self._events = events if events is not None else CameraEventPublisher()
        self._recording_files = recording_files if recording_files is not None else RecordingFileManager()
        self._writer_factory = writer_factory
        self._repo = repository if repository is not None else CameraRepository()
        self._roi_lock_check = roi_lock_check
        self._recorder: VideoRecorder | None = None
        self._recording_stream: StreamRuntime | None = None
        self._recording_status = RecordingStatusResponse()
        self._background_tasks: set[asyncio.Task] = set()

    def set_roi_lock_check(self, check: Callable[[], bool] | None) -> None:
        self._roi_lock_check = check

    def startup(self) -> None:
        self._recording_files.cleanup_directory()

    async def scan_devices(self) -> list[CameraSummary]:
        async with self._device_lock:
            logger.info("Scanning for cameras.")
            devices = await asyncio.to_thread(mvs.enumerate_devices)
            logger.info("Camera scan complete (%d found).", len(devices))
            self._devices = devices
        await self._repo.upsert_cameras(devices)
        await self._events.publish_devices(devices)
        return devices

    def current_devices(self) -> list[CameraSummary] | None:
        return self._devices.copy() if self._devices is not None else None

    async def current_stream(self) -> StreamRuntime | None:
        # A preview reconnecting during Apply must wait for acquisition to resume.
        async with self._device_lock:
            return mvs.current_stream()

    async def confirmed_camera_summary(self, device_id: str, connection_id: str) -> CameraSummary:
        async with self._device_lock:
            status = await asyncio.to_thread(mvs.connection_status)
            if not status.connected or status.device_id != device_id or status.connection_id != connection_id:
                raise CameraConflictError("The confirmed camera connection is no longer active.")
            return self._resolve_camera_summary(device_id)

    async def confirmed_active_stream(
        self,
        device_id: str,
        connection_id: str,
    ) -> tuple[CameraSummary, StreamRuntime, Frame]:
        """Atomically verify camera session + active stream + first frame and return cached summary."""
        async with self._device_lock:
            status = await asyncio.to_thread(mvs.connection_status)
            if not status.connected or status.device_id != device_id or status.connection_id != connection_id:
                raise CameraConflictError("The confirmed camera connection is no longer active.")
            stream = mvs.current_stream()
            if not status.streaming or stream is None or not stream.running or stream.device_id != device_id:
                raise CameraConflictError("Start camera acquisition before running detection.")
            latest = stream.latest_frame()
            if latest is None:
                raise CameraConflictError("Waiting for the first camera frame before running detection.")
            return self._resolve_camera_summary(device_id), stream, latest

    async def acquire_single_frame(
        self,
        device_id: str,
        connection_id: str,
        *,
        fresh: bool = False,
    ) -> tuple[CameraSummary, Frame]:
        """Return one raw frame: reuse the active stream if running, or grab once from MVS."""
        stream_wait: tuple[CameraSummary, StreamRuntime, int] | None = None
        async with self._device_lock:
            status = await asyncio.to_thread(mvs.connection_status)
            if not status.connected or status.device_id != device_id or status.connection_id != connection_id:
                raise CameraConflictError("The confirmed camera connection is no longer active.")
            summary = self._resolve_camera_summary(device_id)
            stream = mvs.current_stream()
            if status.streaming and stream is not None and stream.running and stream.device_id == device_id:
                if not fresh:
                    latest = stream.latest_frame()
                    if latest is not None:
                        return summary, latest
                after_rev = stream.current_revision() if fresh else 0
                stream_wait = (summary, stream, after_rev)
            else:
                try:
                    frame = await asyncio.to_thread(mvs.grab_single_frame, device_id, connection_id)
                except (ValueError, TimeoutError) as exc:
                    raise CameraConflictError(str(exc)) from exc
                except (OSError, RuntimeError):
                    await self._publish_after_error()
                    raise
                return summary, frame

        summary, stream, after_rev = stream_wait
        _, frame = await asyncio.to_thread(stream.wait_next, after_rev)
        if frame is None:
            if not stream.running:
                raise CameraConflictError("Camera stream stopped while capturing a frame.")
            raise CameraConflictError(
                "Timed out waiting for a new camera frame." if fresh else "Waiting for the first camera frame."
            )
        return summary, frame

    async def _publish_connection(self, status: CameraConnectionStatus) -> CameraConnectionStatus:
        await self._events.publish_connection(status)
        return status

    async def _publish_recording(self, status: RecordingStatusResponse) -> RecordingStatusResponse:
        self._recording_status = status
        await self._events.publish_recording(status)
        return status

    def _device_label(self, device_id: str) -> str:
        match = next((device for device in self._devices or () if device.device_id == device_id), None)
        return (match.serial or match.model) if match is not None else device_id

    def _result_to_status(self, result: RecordingResult) -> RecordingStatusResponse:
        has_file = self._recording_files.register(result)
        state = "error" if result.error else ("ready" if has_file else "error")
        return RecordingStatusResponse(
            device_id=result.device_id,
            connection_id=result.connection_id,
            state=state,
            recording=False,
            recording_id=result.recording_id if has_file else None,
            filename=result.filename if has_file else None,
            size_bytes=result.size_bytes if has_file else None,
            encoded_frames=result.encoded_frames,
            dropped_frames=result.dropped_frames,
            duration_seconds=result.duration_seconds,
            error=result.error or (None if has_file else "Recording output file is unavailable."),
        )

    async def _finalize_active_recording_locked(self, reason: str | None = None) -> RecordingStatusResponse | None:
        recorder = self._recorder
        if recorder is None:
            return None
        stream = self._recording_stream
        if stream is not None:
            stream.remove_frame_sink("recording")
        self._recorder = None
        self._recording_stream = None
        result = await asyncio.to_thread(recorder.stop, reason)
        return await self._publish_recording(self._result_to_status(result))

    def _schedule_recorder_finish(self, loop: asyncio.AbstractEventLoop, recorder: VideoRecorder,
                                  result: RecordingResult) -> None:
        def enqueue() -> None:
            task = loop.create_task(self._on_recorder_finished(recorder, result))
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)

        try:
            loop.call_soon_threadsafe(enqueue)
        except RuntimeError:
            pass

    async def _on_recorder_finished(self, recorder: VideoRecorder, result: RecordingResult) -> None:
        async with self._device_lock:
            if self._recorder is not recorder:
                return
            if self._recording_stream is not None:
                self._recording_stream.remove_frame_sink("recording")
            self._recorder = None
            self._recording_stream = None
            await self._publish_recording(self._result_to_status(result))

    async def recording_status(self) -> RecordingStatusResponse:
        async with self._device_lock:
            status = self._recording_status
            if not status.recording and status.recording_id and not self._recording_files.has_file(status.recording_id):
                self._recording_status = RecordingStatusResponse()
            return self._recording_status

    async def start_recording(self, device_id: str, connection_id: str) -> RecordingStatusResponse:
        async with self._device_lock:
            status = await asyncio.to_thread(mvs.connection_status)
            if not status.connected or status.device_id != device_id or status.connection_id != connection_id:
                raise CameraConflictError("The confirmed camera connection is no longer active.")
            stream = mvs.current_stream()
            if not status.streaming or stream is None or not stream.running:
                raise CameraConflictError("Start camera acquisition before recording.")
            if self._recorder is not None:
                raise CameraConflictError("A recording is already active.")
            latest = stream.latest_frame()
            if latest is None:
                raise CameraConflictError("Waiting for the first camera frame before recording.")

            self._recording_files.clear_previous()
            recording_id = uuid4().hex
            filename = build_download_filename(self._device_label(device_id))
            path = self._recording_files.directory / f"{recording_id}.mp4"
            fps = choose_recording_fps(latest.fps)
            loop = asyncio.get_running_loop()
            recorder: VideoRecorder | None = None

            def on_finish(result: RecordingResult) -> None:
                if recorder is not None:
                    self._schedule_recorder_finish(loop, recorder, result)

            try:
                recorder = VideoRecorder(
                    device_id=device_id,
                    connection_id=connection_id,
                    path=path,
                    filename=filename,
                    width=latest.width,
                    height=latest.height,
                    pixel_format=latest.pixel_format,
                    fps=fps,
                    recording_id=recording_id,
                    writer_factory=self._writer_factory,
                    on_finish=on_finish,
                )
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc

            try:
                await asyncio.to_thread(recorder.start)
            except Exception:
                path.unlink(missing_ok=True)
                raise

            self._recorder = recorder
            self._recording_stream = stream
            stream.add_frame_sink("recording", recorder.enqueue)
            return await self._publish_recording(RecordingStatusResponse(
                device_id=device_id,
                connection_id=connection_id,
                state="recording",
                recording=True,
                recording_id=recording_id,
                filename=filename,
                started_at_unix_ms=time.time_ns() // 1_000_000,
            ))

    async def stop_recording(self, device_id: str, connection_id: str) -> RecordingStatusResponse:
        async with self._device_lock:
            recorder = self._recorder
            if recorder is None:
                if self._recording_status.state == "idle":
                    return self._recording_status
                if (
                    self._recording_status.device_id == device_id
                    and self._recording_status.connection_id == connection_id
                ):
                    return self._recording_status
                status = await asyncio.to_thread(mvs.connection_status)
                if status.connected and status.device_id == device_id and status.connection_id == connection_id:
                    return RecordingStatusResponse(device_id=device_id, connection_id=connection_id, state="idle")
                raise CameraConflictError("The confirmed camera connection is no longer active.")
            if recorder.device_id != device_id or recorder.connection_id != connection_id:
                raise CameraConflictError("The confirmed camera connection is no longer active.")
            final = await self._finalize_active_recording_locked()
            if final is None:
                raise RuntimeError("Recording could not be finalized.")
            if final.error and final.recording_id is None:
                raise RuntimeError(final.error)
            return final

    async def acquire_recording_download(self, recording_id: str) -> tuple[Path, str, Callable[[], None]]:
        async with self._device_lock:
            acquired = self._recording_files.acquire_download(recording_id)
            if acquired is None:
                raise CameraNotFoundError("Recording file is no longer available.")
            _, _, cleanup = acquired
            try:
                if self._recording_status.recording_id == recording_id and not self._recording_status.recording:
                    await self._publish_recording(RecordingStatusResponse())
            except Exception:
                cleanup()
                raise
            return acquired

    async def discard_recording(self, recording_id: str) -> DiscardRecordingResponse:
        async with self._device_lock:
            discarded = self._recording_files.discard(recording_id)
            if self._recording_status.recording_id == recording_id and not self._recording_status.recording:
                await self._publish_recording(RecordingStatusResponse())
            return DiscardRecordingResponse(discarded=discarded, recording_id=recording_id)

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

    def _resolve_camera_summary(self, device_id: str) -> CameraSummary:
        if self._connected_summary is not None and self._connected_summary.device_id == device_id:
            return self._connected_summary
        match = next((device for device in self._devices or () if device.device_id == device_id), None)
        if match is not None:
            return match
        return CameraSummary(
            device_id=device_id,
            model="",
            serial="",
            ip=None,
            transport="",
            device_user=None,
            mac_address=None,
            subnet_mask=None,
            gateway=None,
            manufacturer=None,
            version=None,
            occupy_user=None,
        )

    async def get_roi(self, device_id: str, connection_id: str) -> CameraRoiResponse:
        async with self._device_lock:
            status = await asyncio.to_thread(mvs.connection_status)
            if not status.connected or status.device_id != device_id or status.connection_id != connection_id:
                raise CameraConflictError("The confirmed camera connection is no longer active.")
            summary = self._resolve_camera_summary(device_id)
        camera_key = build_camera_key(summary)
        stored = await self._repo.get_roi(camera_key) if camera_key is not None else None
        if stored is None:
            return CameraRoiResponse(device_id=device_id, connection_id=connection_id)
        enabled, rect, frame_width, frame_height = stored
        return CameraRoiResponse(
            device_id=device_id,
            connection_id=connection_id,
            enabled=enabled,
            rect=rect,
            frame_width=frame_width,
            frame_height=frame_height,
        )

    async def save_roi(
        self,
        request: CameraRoiUpdateRequest,
        *,
        client_uid: str | None = None,
    ) -> CameraRoiResponse:
        async with self._device_lock:
            status = await asyncio.to_thread(mvs.connection_status)
            if (
                not status.connected
                or status.device_id != request.device_id
                or status.connection_id != request.connection_id
            ):
                raise CameraConflictError("The confirmed camera connection is no longer active.")
            if self._roi_lock_check is not None and self._roi_lock_check():
                raise CameraConflictError("Stop Live Detect before changing ROI.")
            stream = mvs.current_stream()
            latest = stream.latest_frame() if stream is not None and stream.running else None
            if latest is not None and (
                request.rect.x + request.rect.width > latest.width
                or request.rect.y + request.rect.height > latest.height
            ):
                raise CameraParameterError(
                    f"ROI ({request.rect.x}, {request.rect.y}, {request.rect.width}x{request.rect.height}) "
                    f"is outside the {latest.width}x{latest.height} camera frame."
                )
            summary = self._resolve_camera_summary(request.device_id)
        saved = await self._repo.save_roi(
            summary,
            enabled=request.enabled,
            rect=request.rect,
            frame_width=request.frame_width,
            frame_height=request.frame_height,
            client_uid=client_uid,
        )
        if not saved:
            raise RuntimeError("Could not save ROI because the database is unavailable.")
        response = CameraRoiResponse(
            device_id=request.device_id,
            connection_id=request.connection_id,
            enabled=request.enabled,
            rect=request.rect,
            frame_width=request.frame_width,
            frame_height=request.frame_height,
        )
        async with self._device_lock:
            if self._connected_connection_id in (None, request.connection_id):
                await self._events.publish_roi(response)
        return response

    async def refresh_connection_status(self) -> CameraConnectionStatus:
        async with self._device_lock:
            status = await asyncio.to_thread(mvs.connection_status)
            if not status.connected:
                self._connected_summary = None
                self._connected_connection_id = None
            else:
                self._connected_connection_id = status.connection_id
            if self._recorder is not None and (not status.connected or not status.streaming):
                reason = "Camera disconnected during recording." if not status.connected else "Camera stream stopped during recording."
                await self._finalize_active_recording_locked(reason)
            return await self._publish_connection(status)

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
            self._connected_summary = current
            self._connected_connection_id = status.connection_id
            published = await self._publish_connection(status)
        await self._repo.upsert_camera(current)
        camera_key = build_camera_key(current)
        if published.connected and published.device_id and published.connection_id and camera_key is not None:
            stored = await self._repo.get_roi(camera_key)
            if stored is not None:
                enabled, rect, frame_width, frame_height = stored
                async with self._device_lock:
                    if self._connected_summary is current and self._connected_connection_id == published.connection_id:
                        await self._events.publish_roi(CameraRoiResponse(
                            device_id=published.device_id,
                            connection_id=published.connection_id,
                            enabled=enabled,
                            rect=rect,
                            frame_width=frame_width,
                            frame_height=frame_height,
                        ))
        return published

    async def _publish_after_error(self) -> None:
        # Acquisition can stop even when a later SDK call fails.
        try:
            await self._publish_connection(await asyncio.to_thread(mvs.connection_status))
        except (OSError, RuntimeError) as exc:
            logger.warning("Could not refresh camera connection after SDK error (%s).", exc)

    async def set_streaming(self, device_id: str, enabled: bool) -> CameraConnectionStatus:
        async with self._device_lock:
            if not enabled and self._recorder is not None and self._recorder.device_id == device_id:
                await self._finalize_active_recording_locked()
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
            if self._recorder is not None:
                raise CameraConflictError("Stop recording before rebooting the camera.")
            try:
                await asyncio.to_thread(mvs.reboot_device, device_id, connection_id)
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc
            except (OSError, RuntimeError):
                await self._publish_after_error()
                raise
            self._connected_summary = None
            self._connected_connection_id = None
            return await self._publish_connection(CameraConnectionStatus(connected=False, device_id=None))

    async def save_user_set(self, request: UserSetSaveRequest) -> UserSetSaveResponse:
        async with self._device_lock:
            if self._recorder is not None:
                raise CameraConflictError("Stop recording before saving UserSet1.")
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
            if self._recorder is not None and self._recorder.device_id == device_id:
                await self._finalize_active_recording_locked()
            try:
                await asyncio.to_thread(mvs.disconnect_device, device_id)
            except ValueError as exc:
                raise CameraConflictError(str(exc)) from exc
            self._connected_summary = None
            self._connected_connection_id = None
            return await self._publish_connection(CameraConnectionStatus(connected=False, device_id=None))

    def shutdown(self) -> None:
        try:
            if self._recording_stream is not None:
                self._recording_stream.remove_frame_sink("recording")
                self._recording_stream = None
            if self._recorder is not None:
                try:
                    self._recorder.stop("Backend shutting down.")
                except Exception as exc:
                    logger.warning("Could not stop active recording during shutdown (%s).", exc)
                self._recorder = None
            self._recording_files.cleanup_directory()
            self._recording_status = RecordingStatusResponse()
            mvs.close_sdk()
        finally:
            self._devices = None
            self._connected_summary = None
            self._connected_connection_id = None
            self._events.reset()


camera_service = CameraService(camera_events)
