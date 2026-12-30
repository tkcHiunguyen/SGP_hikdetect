"""HTTP controllers for camera spot detection."""

from __future__ import annotations

from fastapi import HTTPException, Response

from .errors import DetectionConflictError, DetectionNotFoundError, DetectionParameterError
from .schemas import (
    BackgroundSampleRequest,
    DetectionConfigurationRequest,
    DetectionConfigurationResponse,
    DetectionStatusResponse,
    InspectionResultResponse,
    InspectRequest,
    ResultId,
    StageKey,
)
from .service import detection_service



async def get_detection_status(response: Response) -> DetectionStatusResponse:
    """Return current live detection state, FPS, counters and active config version."""
    response.headers["Cache-Control"] = "no-store"
    return await detection_service.status()


async def get_detection_configuration(response: Response) -> DetectionConfigurationResponse:
    """Return active detection parameters, config version and background reference summary."""
    response.headers["Cache-Control"] = "no-store"
    return await detection_service.configuration()


async def update_detection_configuration(
    request: DetectionConfigurationRequest,
    response: Response,
) -> DetectionConfigurationResponse:
    """Validate, apply and atomically persist detection settings."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await detection_service.update_configuration(request.settings, persist=request.persist)
    except DetectionParameterError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


async def capture_detection_background(
    request: BackgroundSampleRequest,
    response: Response,
) -> DetectionConfigurationResponse:
    """Capture a clean paper background reference from the current live camera frame."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await detection_service.capture_background(
            request.device_id,
            request.connection_id,
            roi=request.roi,
            apply_immediately=request.apply_immediately,
            persist=request.persist,
        )
    except DetectionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DetectionParameterError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


async def inspect_single_frame(
    request: InspectRequest,
    response: Response,
) -> InspectionResultResponse:
    """Run an isolated single-frame inspection without mutating live temporal state."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await detection_service.inspect_single(
            request.device_id,
            request.connection_id,
            roi=request.roi,
        )
    except DetectionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DetectionParameterError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def get_detection_artifact(result_id: ResultId, stage: StageKey) -> Response:
    """Serve a cached inspection stage PNG (result, paper_break, spot_gradient, spot_mask)."""
    try:
        data = detection_service.get_artifact(result_id, stage)
    except DetectionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "no-store"})
