"""Detection use cases coordinating CameraService and InspectionRuntime."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..cameras.service import CameraService, camera_service
from ..cameras.stream_runtime import Frame, StreamRuntime
from .artifacts import ArtifactCache, render_stage_pngs
from .core.runtime import CapturedFrame, Configuration, InspectionRuntime
from .core.settings import capture_background_sample, read_background_reference
from .errors import DetectionConflictError, DetectionNotFoundError, DetectionParameterError
from .events import DetectionEventPublisher, detection_events
from .schemas import (
    BackgroundSampleSummary,
    DetectionConfigurationResponse,
    DetectionStatusResponse,
    InspectionResultResponse,
    RoiRect,
)
from .worker import (
    build_result_response,
    frame_to_image,
    resolve_roi,
)

logger = logging.getLogger("uvicorn.hik")

DEFAULT_SETTINGS_PATH = Path(__file__).resolve().parents[3] / "storage" / "detection" / "settings.json"


def _background_summary(config: Configuration) -> BackgroundSampleSummary | None:
    raw = config.settings.background_reference
    if not raw:
        return None
    try:
        sample = read_background_reference(raw)
    except ValueError:
        return None
    if sample is None:
        return None
    return BackgroundSampleSummary(
        camera_id=sample["camera_id"],
        source_width=sample["source_width"],
        source_height=sample["source_height"],
        frame_index=sample["frame_index"],
        crop=list(sample["crop"]),
        level=float(sample["level"]),
        sigma=float(sample["sigma"]),
        preview_png=sample["preview_png"],
        has_context_png=bool(sample.get("context_png")),
    )


def _config_response(config: Configuration, *, persisted: bool = False) -> DetectionConfigurationResponse:
    return DetectionConfigurationResponse(
        version=config.version,
        persisted=persisted,
        settings=config.values(),
        background_sample=_background_summary(config),
    )


class DetectionService:
    def __init__(
        self,
        cameras: CameraService = camera_service,
        events: DetectionEventPublisher | None = None,
        *,
        settings_path: Path | str | None = DEFAULT_SETTINGS_PATH,
        artifacts: ArtifactCache | None = None,
    ):
        self._cameras = cameras
        self._events = events if events is not None else DetectionEventPublisher()
        self._runtime = InspectionRuntime(settings_path=settings_path)
        self._artifacts = artifacts if artifacts is not None else ArtifactCache()
        self._lock = asyncio.Lock()
        self._last_result: InspectionResultResponse | None = None
        self._last_error: str | None = None

    def startup(self) -> None:
        try:
            self._runtime.load()
        except Exception as exc:
            logger.warning("Could not load persisted detection settings (%s); using defaults.", exc)

    def _build_status_locked(self) -> DetectionStatusResponse:
        config = self._runtime.configuration
        has_bg = bool(config.settings.use_background_reference and config.settings.background_reference)
        return DetectionStatusResponse(
            state="error" if self._last_error else "idle",
            running=False,
            device_id=self._last_result.device_id if self._last_result is not None else None,
            connection_id=self._last_result.connection_id if self._last_result is not None else None,
            stream_epoch=self._last_result.stream_epoch if self._last_result is not None else None,
            run_id=self._last_result.run_id if self._last_result is not None else None,
            roi=self._last_result.roi if self._last_result is not None else None,
            config_version=config.version,
            has_background_reference=has_bg,
            last_result_id=self._last_result.result_id if self._last_result is not None else None,
            error=self._last_error,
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

    async def configuration(self) -> DetectionConfigurationResponse:
        async with self._lock:
            return _config_response(self._runtime.configuration, persisted=False)

    async def update_configuration(
        self,
        settings: dict[str, Any],
        *,
        persist: bool = True,
    ) -> DetectionConfigurationResponse:
        async with self._lock:
            try:
                updated = await asyncio.to_thread(
                    self._runtime.configure,
                    settings,
                    persist=persist and self._runtime.settings_path is not None,
                )
            except (TypeError, ValueError) as exc:
                raise DetectionParameterError(str(exc)) from exc
            response = _config_response(updated, persisted=persist and self._runtime.settings_path is not None)
            state = self._build_status_locked()
        await self._events.publish_configuration(response)
        await self._events.publish_state(state)
        return response

    async def capture_background(
        self,
        device_id: str,
        connection_id: str,
        *,
        roi: RoiRect | None = None,
        apply_immediately: bool = True,
        persist: bool = True,
    ) -> DetectionConfigurationResponse:
        _stream, latest = await self._require_active_stream(device_id, connection_id)
        try:
            image = frame_to_image(latest)
            roi_tuple = resolve_roi(latest.width, latest.height, roi)
            raw_json, _sample = await asyncio.to_thread(
                capture_background_sample,
                image,
                roi_tuple,
                camera_id=device_id,
                frame_index=latest.frame_index,
            )
        except (TypeError, ValueError) as exc:
            raise DetectionParameterError(str(exc)) from exc

        async with self._lock:
            changes: dict[str, Any] = {"background_reference": raw_json}
            if apply_immediately:
                changes["use_background_reference"] = True
            try:
                updated = await asyncio.to_thread(
                    self._runtime.configure,
                    changes,
                    persist=persist and self._runtime.settings_path is not None,
                )
            except (TypeError, ValueError) as exc:
                raise DetectionParameterError(str(exc)) from exc
            response = _config_response(updated, persisted=persist and self._runtime.settings_path is not None)
            state = self._build_status_locked()
        await self._events.publish_configuration(response)
        await self._events.publish_state(state)
        return response

    async def inspect_single(
        self,
        device_id: str,
        connection_id: str,
        *,
        roi: RoiRect | None = None,
    ) -> InspectionResultResponse:
        stream, latest = await self._require_active_stream(device_id, connection_id)
        roi_tuple = resolve_roi(latest.width, latest.height, roi)
        image = frame_to_image(latest)
        config = self._runtime.configuration
        captured = CapturedFrame(
            image=image,
            camera_id=device_id,
            stream_epoch=stream.epoch,
            frame_index=latest.frame_index,
            source="single",
            captured_at_unix_ms=latest.captured_at_unix_ms,
            inspection_roi=roi_tuple,
        )
        processed = await asyncio.to_thread(self._runtime.process, captured, config, live=False)
        result_id = uuid4().hex
        run_id = f"single_{uuid4().hex[:12]}"
        pngs = await asyncio.to_thread(render_stage_pngs, processed, roi_tuple, include_original=True)
        stage_keys = self._artifacts.put(result_id, pngs)
        response = build_result_response(
            result_id=result_id,
            run_id=run_id,
            mode="single",
            device_id=device_id,
            connection_id=connection_id,
            stream_epoch=stream.epoch,
            frame=latest,
            roi_tuple=roi_tuple,
            config=config,
            processed=processed,
            stage_keys=stage_keys,
        )
        async with self._lock:
            self._last_result = response
            self._last_error = None
        return response

    def get_artifact(self, result_id: str, stage: str) -> bytes:
        data = self._artifacts.get(result_id, stage)
        if data is None:
            raise DetectionNotFoundError("Detection stage artifact is unavailable or expired.")
        return data

    def shutdown(self) -> None:
        try:
            self._artifacts.clear()
            self._last_result = None
            self._last_error = None
        finally:
            self._events.reset()


detection_service = DetectionService(camera_service, detection_events)
