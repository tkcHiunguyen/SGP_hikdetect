"""Detection use cases coordinating CameraService and LiveDetectionWorker."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

from ..cameras.errors import CameraConflictError
from ..cameras.repository import build_camera_key
from ..cameras.service import CameraService, camera_service
from ..cameras.stream_runtime import Frame, StreamRuntime
from .core.detection_engine import DetectEngine
from .errors import DetectionConflictError
from .events import DetectionEventPublisher, detection_events
from .paper_reference import (
    PAPER_REFERENCES_DIR,
    PaperSnapshotStore,
    delete_paper_reference_artifacts,
    encode_frame_png,
    resolve_artifact_path,
    stage_paper_reference_artifacts,
)
from .repository import DetectionRepository
from .schemas import (
    DetectionStatusResponse,
    PaperImageKind,
    PaperReferenceApplyRequest,
    PaperReferenceData,
    PaperReferenceResponse,
    PaperSnapshotResponse,
    RoiRect,
)
from .worker import LiveDetectionWorker, resolve_roi


class DetectionService:
    def __init__(
        self,
        cameras: CameraService = camera_service,
        events: DetectionEventPublisher | None = None,
        *,
        repository: DetectionRepository | None = None,
        snapshots: PaperSnapshotStore | None = None,
        artifacts_dir: Path = PAPER_REFERENCES_DIR,
    ):
        self._cameras = cameras
        self._events = events if events is not None else DetectionEventPublisher()
        self._repo = repository if repository is not None else DetectionRepository()
        self._snapshots = snapshots if snapshots is not None else PaperSnapshotStore()
        self._artifacts_dir = artifacts_dir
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

    def _build_paper_image_url(
        self,
        *,
        device_id: str,
        connection_id: str,
        kind: PaperImageKind,
        version: int,
    ) -> str:
        query = urlencode({
            "device_id": device_id,
            "connection_id": connection_id,
            "kind": kind,
            "v": str(version),
        })
        return f"/api/detection/paper-reference/image?{query}"

    def _build_paper_reference_data(
        self,
        ref: dict[str, Any],
        version: int,
        *,
        device_id: str,
        connection_id: str,
    ) -> PaperReferenceData | None:
        context_file = resolve_artifact_path(ref.get("context_path"), base_dir=self._artifacts_dir)
        preview_file = resolve_artifact_path(ref.get("preview_path"), base_dir=self._artifacts_dir)
        if context_file is None or preview_file is None:
            return None
        crop = ref.get("crop")
        if not isinstance(crop, dict):
            return None
        try:
            crop_rect = RoiRect(**crop)
            return PaperReferenceData(
                source_width=int(ref["source_width"]),
                source_height=int(ref["source_height"]),
                frame_index=int(ref["frame_index"]),
                captured_at_unix_ms=int(ref["captured_at_unix_ms"]),
                crop=crop_rect,
                level=float(ref["level"]),
                sigma=float(ref["sigma"]),
                preview_url=self._build_paper_image_url(
                    device_id=device_id,
                    connection_id=connection_id,
                    kind="preview",
                    version=version,
                ),
                context_url=self._build_paper_image_url(
                    device_id=device_id,
                    connection_id=connection_id,
                    kind="context",
                    version=version,
                ),
                version=version,
            )
        except (KeyError, TypeError, ValueError):
            return None

    async def capture_paper_snapshot(
        self,
        device_id: str,
        connection_id: str,
        *,
        fresh: bool = False,
    ) -> PaperSnapshotResponse:
        if self.is_live_running():
            raise DetectionConflictError("Stop Live Detect before capturing a clean paper sample.")
        try:
            summary, frame = await self._cameras.acquire_single_frame(
                device_id,
                connection_id,
                fresh=fresh,
            )
        except CameraConflictError as exc:
            raise DetectionConflictError(str(exc)) from exc
        png_bytes = await asyncio.to_thread(encode_frame_png, frame)
        stored = self._snapshots.store(
            device_id=device_id,
            connection_id=connection_id,
            camera_summary=summary,
            frame=frame,
            png_bytes=png_bytes,
        )
        return PaperSnapshotResponse(
            snapshot_id=stored.snapshot_id,
            device_id=device_id,
            connection_id=connection_id,
            width=frame.width,
            height=frame.height,
            frame_index=frame.frame_index,
            captured_at_unix_ms=frame.captured_at_unix_ms,
            image_url=f"/api/detection/paper-reference/snapshots/{stored.snapshot_id}",
        )

    def get_paper_snapshot_png(self, snapshot_id: str) -> bytes | None:
        stored = self._snapshots.get(snapshot_id)
        return stored.png_bytes if stored is not None else None

    async def get_paper_reference(
        self,
        device_id: str,
        connection_id: str,
    ) -> PaperReferenceResponse:
        try:
            summary = await self._cameras.confirmed_camera_summary(device_id, connection_id)
        except CameraConflictError as exc:
            raise DetectionConflictError(str(exc)) from exc
        camera_key = build_camera_key(summary)
        if camera_key is None:
            return PaperReferenceResponse(device_id=device_id, connection_id=connection_id)
        stored = await self._repo.get_paper_reference(camera_key)
        if stored is None:
            return PaperReferenceResponse(device_id=device_id, connection_id=connection_id)
        ref, version = stored
        sample = self._build_paper_reference_data(
            ref,
            version,
            device_id=device_id,
            connection_id=connection_id,
        )
        return PaperReferenceResponse(device_id=device_id, connection_id=connection_id, sample=sample)

    async def apply_paper_reference(
        self,
        request: PaperReferenceApplyRequest,
        *,
        client_uid: str | None = None,
    ) -> PaperReferenceResponse:
        async with self._lock:
            if self.is_live_running():
                raise DetectionConflictError("Stop Live Detect before changing the clean paper sample.")
            try:
                summary = await self._cameras.confirmed_camera_summary(request.device_id, request.connection_id)
            except CameraConflictError as exc:
                raise DetectionConflictError(str(exc)) from exc
            stored = self._snapshots.get(request.snapshot_id)
            if (
                stored is None
                or stored.device_id != request.device_id
                or stored.connection_id != request.connection_id
            ):
                raise DetectionConflictError("Captured snapshot expired. Retake a frame and try again.")
            camera_key = build_camera_key(summary)
            if camera_key is None:
                raise DetectionConflictError("Camera hardware identity is unavailable.")
            staged = await asyncio.to_thread(
                stage_paper_reference_artifacts,
                stored.frame,
                request.crop,
                camera_key,
                base_dir=self._artifacts_dir,
            )
            try:
                saved, version = await self._repo.save_paper_reference(
                    summary,
                    staged.metadata,
                    client_uid=client_uid,
                )
                if not saved:
                    raise RuntimeError("Could not save clean paper sample because the database is unavailable.")
                await asyncio.to_thread(staged.commit)
            except BaseException:
                await asyncio.to_thread(staged.cleanup)
                raise
            self._snapshots.remove(request.snapshot_id)
            sample = self._build_paper_reference_data(
                staged.metadata,
                version,
                device_id=request.device_id,
                connection_id=request.connection_id,
            )
            response = PaperReferenceResponse(
                device_id=request.device_id,
                connection_id=request.connection_id,
                sample=sample,
            )
            await self._events.publish_paper_reference(response)
            return response

    async def clear_paper_reference(
        self,
        device_id: str,
        connection_id: str,
        *,
        client_uid: str | None = None,
    ) -> PaperReferenceResponse:
        async with self._lock:
            if self.is_live_running():
                raise DetectionConflictError("Stop Live Detect before clearing the clean paper sample.")
            try:
                summary = await self._cameras.confirmed_camera_summary(device_id, connection_id)
            except CameraConflictError as exc:
                raise DetectionConflictError(str(exc)) from exc
            camera_key = build_camera_key(summary)
            if camera_key is None:
                raise DetectionConflictError("Camera hardware identity is unavailable.")
            saved, _ = await self._repo.save_paper_reference(summary, None, client_uid=client_uid)
            if not saved:
                raise RuntimeError("Could not clear clean paper sample because the database is unavailable.")
            await asyncio.to_thread(delete_paper_reference_artifacts, camera_key, base_dir=self._artifacts_dir)
            response = PaperReferenceResponse(device_id=device_id, connection_id=connection_id, sample=None)
            await self._events.publish_paper_reference(response)
            return response

    async def get_paper_reference_image(
        self,
        device_id: str,
        connection_id: str,
        kind: PaperImageKind,
    ) -> Path | None:
        try:
            summary = await self._cameras.confirmed_camera_summary(device_id, connection_id)
        except CameraConflictError as exc:
            raise DetectionConflictError(str(exc)) from exc
        camera_key = build_camera_key(summary)
        if camera_key is None:
            return None
        stored = await self._repo.get_paper_reference(camera_key)
        if stored is None:
            return None
        ref, _ = stored
        key = "preview_path" if kind == "preview" else "context_path"
        return resolve_artifact_path(ref.get(key), base_dir=self._artifacts_dir)

    def shutdown(self) -> None:
        worker = self._worker
        self._worker = None
        self._loop = None
        try:
            if worker is not None:
                worker.stop()
            self._last_error = None
            self._snapshots.clear()
        finally:
            self._events.reset()


detection_service = DetectionService(camera_service, detection_events)
