"""HTTP controllers for camera spot detection."""

from __future__ import annotations

from fastapi import HTTPException, Response

from .errors import DetectionConflictError, DetectionParameterError
from .schemas import DetectionStatusResponse, StartDetectionRequest, StopDetectionRequest
from .service import detection_service


async def get_detection_status(response: Response) -> DetectionStatusResponse:
    """Return current live detection state."""
    response.headers["Cache-Control"] = "no-store"
    return await detection_service.status()


async def start_live_detection(
    request: StartDetectionRequest,
    response: Response,
) -> DetectionStatusResponse:
    """Start live detection on the active camera stream."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await detection_service.start_live(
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


async def stop_live_detection(
    response: Response,
    request: StopDetectionRequest | None = None,
) -> DetectionStatusResponse:
    """Stop the active live detection worker."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await detection_service.stop_live(
            device_id=request.device_id if request is not None else None,
            connection_id=request.connection_id if request is not None else None,
        )
    except DetectionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
