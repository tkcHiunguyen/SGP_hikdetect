"""Detection use cases coordinating CameraService and LiveDetectionWorker."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

from ..cameras.errors import CameraConflictError
from ..cameras.repository import build_camera_key
from ..cameras.service import CameraService, camera_service
from .core.detection_engine import DetectEngine
from .core.paper_break import PaperCheckSettings, PaperReferenceSample
from .errors import DetectionConflictError, DetectionUnavailableError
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
    DetectionConfigResponse,
    DetectionConfigUpdateRequest,
    DetectionStatusResponse,
    PaperCheckConfig,
    PaperImageKind,
    PaperReferenceApplyRequest,
    PaperReferenceData,
    PaperReferenceResponse,
    PaperSnapshotResponse,
    RoiRect,
)
from .worker import LiveDetectionWorker, resolve_roi

logger = logging.getLogger("uvicorn.hik")


class DetectionService:
    def __init__(
        self,
        cameras: CameraService = camera_service,
        events: DetectionEventPublisher | None = None,
        *,
        repository: DetectionRepository | None = None,
        snapshots: PaperSnapshotStore | None = None,
        artifacts_dir: Path = PAPER_REFERENCES_DIR,
        default_paper_settings: PaperCheckSettings | None = None,
    ):
        self._cameras = cameras
        self._events = events if events is not None else DetectionEventPublisher()
        self._repo = repository if repository is not None else DetectionRepository()
        self._snapshots = snapshots if snapshots is not None else PaperSnapshotStore()
        self._artifacts_dir = artifacts_dir
        self._default_paper_settings = default_paper_settings or PaperCheckSettings()
        self._worker_lock = asyncio.Lock()
        self._persist_lock = asyncio.Lock()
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
        async with self._worker_lock:
            if self._worker is None or not self._worker.running or self._worker.run_id != state.run_id:
                return
            await self._events.publish_state(state)

    def _on_worker_exit(self, worker: LiveDetectionWorker, error: str | None) -> None:
        self._schedule(self._finalize_worker_exit(worker, error))

    async def _finalize_worker_exit(self, worker: LiveDetectionWorker, error: str | None) -> None:
        async with self._worker_lock:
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

    async def status(self) -> DetectionStatusResponse:
        async with self._worker_lock:
            return self._build_status_locked()

    def is_live_running(self) -> bool:
        """Return True while a live detection worker is active or still exiting."""
        return self._worker is not None and (self._worker.running or self._worker.alive)

    async def current_worker(self) -> LiveDetectionWorker | None:
        async with self._worker_lock:
            return self._worker if self._worker is not None and self._worker.running else None

    def _parse_paper_check_config(self, raw: Any) -> PaperCheckConfig:
        if not isinstance(raw, dict):
            return PaperCheckConfig()
        known_fields = PaperCheckConfig.model_fields
        filtered = {key: value for key, value in raw.items() if key in known_fields}
        if len(filtered) != len(raw):
            ignored = sorted(set(raw) - set(known_fields))
            logger.warning("Ignoring unknown stored paper_check keys: %s.", ignored)
        try:
            return PaperCheckConfig(**filtered)
        except ValueError as exc:
            logger.warning("Malformed stored paper_check config; falling back to defaults (%s).", exc)
            return PaperCheckConfig()

    def _build_paper_reference_sample(self, raw: Any) -> PaperReferenceSample | None:
        if not isinstance(raw, dict):
            return None
        context_path = resolve_artifact_path(raw.get("context_path"), base_dir=self._artifacts_dir)
        preview_path = resolve_artifact_path(raw.get("preview_path"), base_dir=self._artifacts_dir)
        if context_path is None or preview_path is None:
            return None
        try:
            return PaperReferenceSample(
                level=float(raw["level"]),
                sigma=float(raw["sigma"]),
                source_width=int(raw["source_width"]),
                source_height=int(raw["source_height"]),
                context_path=context_path,
            )
        except (KeyError, TypeError, ValueError):
            return None

    async def _load_runtime_paper_inputs(
        self,
        camera_key: str | None,
    ) -> tuple[PaperCheckSettings, PaperReferenceSample | None]:
        if camera_key is None or not self._repo.is_available():
            return self._default_paper_settings, None
        active = await self._repo.get_active_params(camera_key)
        if active is None:
            return self._default_paper_settings, None
        params, _ = active
        raw_paper_check = params.get("paper_check")
        settings = (
            self._parse_paper_check_config(raw_paper_check).to_settings()
            if isinstance(raw_paper_check, dict)
            else self._default_paper_settings
        )
        reference = self._build_paper_reference_sample(params.get("paper_reference"))
        return settings, reference

    async def get_config(
        self,
        device_id: str,
        connection_id: str,
    ) -> DetectionConfigResponse:
        try:
            summary = await self._cameras.confirmed_camera_summary(device_id, connection_id)
        except CameraConflictError as exc:
            raise DetectionConflictError(str(exc)) from exc
        camera_key = build_camera_key(summary)
        if camera_key is None:
            return DetectionConfigResponse(device_id=device_id, connection_id=connection_id)
        stored = await self._repo.get_paper_check_config(camera_key)
        if stored is None:
            return DetectionConfigResponse(device_id=device_id, connection_id=connection_id)
        raw, version = stored
        return DetectionConfigResponse(
            device_id=device_id,
            connection_id=connection_id,
            paper_check=self._parse_paper_check_config(raw),
            version=version,
        )

    async def update_config(
        self,
        request: DetectionConfigUpdateRequest,
        *,
        client_uid: str | None = None,
    ) -> DetectionConfigResponse:
        async with self._persist_lock:
            try:
                summary = await self._cameras.confirmed_camera_summary(request.device_id, request.connection_id)
            except CameraConflictError as exc:
                raise DetectionConflictError(str(exc)) from exc
            if build_camera_key(summary) is None:
                raise DetectionConflictError("Camera hardware identity is unavailable.")
            paper_config = request.paper_check.to_config()
            saved, version = await self._repo.save_paper_check_config(
                summary,
                paper_config.model_dump(),
                client_uid=client_uid,
            )
            if not saved:
                raise DetectionUnavailableError(
                    "Could not save detection configuration because the database is unavailable."
                )
            async with self._worker_lock:
                worker = self._worker
                if (
                    worker is not None
                    and worker.running
                    and worker.device_id == request.device_id
                    and worker.connection_id == request.connection_id
                ):
                    worker.update_paper_settings(paper_config.to_settings())
            response = DetectionConfigResponse(
                device_id=request.device_id,
                connection_id=request.connection_id,
                paper_check=paper_config,
                version=version,
            )
            await self._events.publish_config(response)
            return response

    async def start_live(
        self,
        device_id: str,
        connection_id: str,
        *,
        roi: RoiRect | None = None,
    ) -> DetectionStatusResponse:
        async with self._persist_lock:
            try:
                summary, stream, latest = await self._cameras.confirmed_active_stream(device_id, connection_id)
            except CameraConflictError as exc:
                raise DetectionConflictError(str(exc)) from exc
            roi_tuple = resolve_roi(latest.width, latest.height, roi)
            camera_key = build_camera_key(summary)
            paper_settings, paper_reference = await self._load_runtime_paper_inputs(camera_key)
            loop = asyncio.get_running_loop()
            async with self._worker_lock:
                prev = self._worker
                if prev is not None:
                    if prev.running:
                        raise DetectionConflictError("Live detection is already running.")
                    if prev.alive:
                        await asyncio.to_thread(prev.stop)
                    self._worker = None
                try:
                    _, active_stream, active_latest = await self._cameras.confirmed_active_stream(
                        device_id,
                        connection_id,
                    )
                except CameraConflictError as exc:
                    raise DetectionConflictError(str(exc)) from exc
                if active_stream is not stream or (active_latest.width, active_latest.height) != (
                    latest.width,
                    latest.height,
                ):
                    roi_tuple = resolve_roi(active_latest.width, active_latest.height, roi)
                    stream = active_stream
                self._loop = loop
                self._last_error = None
                engine = DetectEngine(paper_settings)
                run_id = f"live_{uuid4().hex[:12]}"
                worker = LiveDetectionWorker(
                    engine=engine,
                    stream=stream,
                    device_id=device_id,
                    connection_id=connection_id,
                    run_id=run_id,
                    roi_tuple=roi_tuple,
                    paper_reference=paper_reference,
                    paper_settings=paper_settings,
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
        async with self._worker_lock:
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
        if self.is_live_running():
            raise DetectionConflictError("Stop Live Detect before capturing a clean paper sample.")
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
        async with self._persist_lock:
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
                if self.is_live_running():
                    raise DetectionConflictError("Stop Live Detect before changing the clean paper sample.")
                saved, version = await self._repo.save_paper_reference(
                    summary,
                    staged.metadata,
                    client_uid=client_uid,
                )
                if not saved:
                    raise DetectionUnavailableError(
                        "Could not save clean paper sample because the database is unavailable."
                    )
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
        async with self._persist_lock:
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
                raise DetectionUnavailableError(
                    "Could not clear clean paper sample because the database is unavailable."
                )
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
