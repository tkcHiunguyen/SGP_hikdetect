"""Detection use cases coordinating CameraService and LiveDetectionWorker."""

from __future__ import annotations

import asyncio
from uuid import uuid4

from ..cameras.service import CameraService, camera_service
from ..cameras.stream_runtime import Frame, StreamRuntime
from .core.detection_engine import DetectEngine
from .errors import DetectionConflictError
from .events import DetectionEventPublisher, detection_events
from .schemas import DetectionStatusResponse, RoiRect
from .worker import LiveDetectionWorker, resolve_roi


class DetectionService:
    def __init__(
        self,
        cameras: CameraService = camera_service,
        events: DetectionEventPublisher | None = None,
    ):
        self._cameras = cameras
        self._events = events if events is not None else DetectionEventPublisher()
        self._engine = DetectEngine()
        self._lock = asyncio.Lock()
        self._worker: LiveDetectionWorker | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._background_tasks: set[asyncio.Task] = set()
        self._last_error: str | None = None

    def startup(self) -> None:
        """Initialize detection service during application lifespan startup."""

    def _build_status_locked(self) -> DetectionStatusResponse:
        if self._worker is not None and self._worker.running:
            return self._worker.snapshot()
        return DetectionStatusResponse(
            state="error" if self._last_error else "idle",
            running=False,
            error=self._last_error,
        )

    def _schedule(self, coro) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            coro.close()
            return

        def _spawn() -> None:
            task = loop.create_task(coro)
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)

        try:
            loop.call_soon_threadsafe(_spawn)
        except RuntimeError:
            coro.close()

    def _on_worker_state(self, state: DetectionStatusResponse) -> None:
        self._schedule(self._publish_worker_state(state))

    async def _publish_worker_state(self, state: DetectionStatusResponse) -> None:
        async with self._lock:
            if self._worker is None or not self._worker.running or self._worker.run_id != state.run_id:
                return
            await self._events.publish_state(state)

    def _on_worker_exit(self, worker: LiveDetectionWorker, error: str | None) -> None:
        self._schedule(self._finalize_worker_exit(worker, error))

    async def _finalize_worker_exit(self, worker: LiveDetectionWorker, error: str | None) -> None:
        async with self._lock:
            if self._worker is not worker:
                return
            self._worker = None
            self._last_error = error
            state = self._build_status_locked()
            await self._events.publish_state(state)
        if error:
            await self._events.publish_error(
                error,
                device_id=worker.device_id,
                connection_id=worker.connection_id,
            )

    async def _require_active_stream(
        self,
        device_id: str,
        connection_id: str,
    ) -> tuple[StreamRuntime, Frame]:
        status = await self._cameras.connection_status()
        if not status.connected or status.device_id != device_id or status.connection_id != connection_id:
            raise DetectionConflictError("The confirmed camera connection is no longer active.")
        stream = await self._cameras.current_stream()
        if not status.streaming or stream is None or not stream.running or stream.device_id != device_id:
            raise DetectionConflictError("Start camera acquisition before running detection.")
        latest = stream.latest_frame()
        if latest is None:
            raise DetectionConflictError("Waiting for the first camera frame before running detection.")
        return stream, latest

    async def status(self) -> DetectionStatusResponse:
        async with self._lock:
            return self._build_status_locked()

    def is_live_running(self) -> bool:
        """Return True while a live detection worker is actively processing frames."""
        return self._worker is not None and self._worker.running

    async def current_worker(self) -> LiveDetectionWorker | None:
        async with self._lock:
            return self._worker if self._worker is not None and self._worker.running else None

    async def start_live(
        self,
        device_id: str,
        connection_id: str,
        *,
        roi: RoiRect | None = None,
    ) -> DetectionStatusResponse:
        stream, latest = await self._require_active_stream(device_id, connection_id)
        roi_tuple = resolve_roi(latest.width, latest.height, roi)
        loop = asyncio.get_running_loop()
        async with self._lock:
            if self._worker is not None and self._worker.running:
                raise DetectionConflictError("Live detection is already running.")
            if not stream.running:
                raise DetectionConflictError("Start camera acquisition before running detection.")
            self._loop = loop
            self._last_error = None
            self._engine.reset()
            run_id = f"live_{uuid4().hex[:12]}"
            worker = LiveDetectionWorker(
                engine=self._engine,
                stream=stream,
                device_id=device_id,
                connection_id=connection_id,
                run_id=run_id,
                roi_tuple=roi_tuple,
                on_state=self._on_worker_state,
                on_exit=self._on_worker_exit,
            )
            worker.start()
            self._worker = worker
            state = worker.snapshot(running_override=True)
            await self._events.publish_state(state)
        return state

    async def stop_live(
        self,
        device_id: str | None = None,
        connection_id: str | None = None,
    ) -> DetectionStatusResponse:
        async with self._lock:
            worker = self._worker
            if worker is None:
                return self._build_status_locked()
            if (device_id is not None and worker.device_id != device_id) or (
                connection_id is not None and worker.connection_id != connection_id
            ):
                raise DetectionConflictError("The confirmed camera connection is no longer active.")
            self._worker = None
            await asyncio.to_thread(worker.stop)
            self._last_error = None
            state = self._build_status_locked()
            await self._events.publish_state(state)
        return state

    def shutdown(self) -> None:
        worker = self._worker
        self._worker = None
        self._loop = None
        try:
            if worker is not None:
                worker.stop()
            self._last_error = None
        finally:
            self._events.reset()


detection_service = DetectionService(camera_service, detection_events)
