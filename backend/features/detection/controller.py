"""HTTP and WebSocket controllers for camera spot detection."""

from __future__ import annotations

import asyncio

from fastapi import HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from ..cameras.schemas import ConnectionId, DeviceId
from .errors import DetectionConflictError, DetectionParameterError, DetectionUnavailableError
from .schemas import (
    DetectionConfigResponse,
    DetectionConfigUpdateRequest,
    DetectionStatusResponse,
    PaperImageKind,
    PaperReferenceApplyRequest,
    PaperReferenceResponse,
    PaperSnapshotRequest,
    PaperSnapshotResponse,
    SnapshotId,
    StartDetectionRequest,
    StopDetectionRequest,
)
from .service import detection_service

WEBSOCKET_RECEIVE_TIMEOUT_SECONDS = 1.0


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
    except DetectionUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (OSError, RuntimeError, asyncio.TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="Could not start live detection.") from exc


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
    except DetectionUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (OSError, RuntimeError, asyncio.TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="Could not stop live detection.") from exc


async def get_detection_config(
    device_id: DeviceId,
    connection_id: ConnectionId,
    response: Response,
) -> DetectionConfigResponse:
    """Read the persisted detection configuration for the active camera session."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await detection_service.get_config(device_id, connection_id)
    except DetectionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DetectionUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (OSError, RuntimeError, asyncio.TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="Detection configuration unavailable.") from exc


async def update_detection_config(
    payload: DetectionConfigUpdateRequest,
    request: Request,
    response: Response,
) -> DetectionConfigResponse:
    """Persist detection configuration in MySQL, hot-update any active worker, and broadcast it."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await detection_service.update_config(
            payload,
            client_uid=request.headers.get("x-client-id"),
        )
    except DetectionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DetectionParameterError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DetectionUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (OSError, RuntimeError, asyncio.TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="Could not save detection configuration.") from exc


async def get_paper_reference(
    device_id: DeviceId,
    connection_id: ConnectionId,
    response: Response,
) -> PaperReferenceResponse:
    """Read the persisted clean paper reference for the active camera session."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await detection_service.get_paper_reference(device_id, connection_id)
    except DetectionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DetectionUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (OSError, RuntimeError, asyncio.TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="Clean paper sample unavailable.") from exc


async def capture_paper_snapshot(
    payload: PaperSnapshotRequest,
    response: Response,
) -> PaperSnapshotResponse:
    """Acquire one raw camera frame for clean paper ROI selection."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await detection_service.capture_paper_snapshot(
            payload.device_id,
            payload.connection_id,
            fresh=payload.fresh,
        )
    except DetectionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DetectionParameterError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DetectionUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (OSError, RuntimeError, asyncio.TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="Could not acquire camera frame.") from exc


async def get_paper_snapshot_image(snapshot_id: SnapshotId) -> Response:
    """Serve a temporary captured snapshot PNG for interactive ROI drawing."""
    png_bytes = detection_service.get_paper_snapshot_png(snapshot_id)
    if png_bytes is None:
        raise HTTPException(status_code=404, detail="Captured snapshot is no longer available.")
    return Response(content=png_bytes, media_type="image/png", headers={"Cache-Control": "no-store"})


async def apply_paper_reference(
    payload: PaperReferenceApplyRequest,
    request: Request,
    response: Response,
) -> PaperReferenceResponse:
    """Compute raw clean-paper stats from a snapshot crop and persist them."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await detection_service.apply_paper_reference(
            payload,
            client_uid=request.headers.get("x-client-id"),
        )
    except DetectionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DetectionParameterError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DetectionUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (OSError, RuntimeError, asyncio.TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="Could not save clean paper sample.") from exc


async def clear_paper_reference(
    device_id: DeviceId,
    connection_id: ConnectionId,
    request: Request,
    response: Response,
) -> PaperReferenceResponse:
    """Delete the persisted clean paper reference for the active camera session."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await detection_service.clear_paper_reference(
            device_id,
            connection_id,
            client_uid=request.headers.get("x-client-id"),
        )
    except DetectionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DetectionUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (OSError, RuntimeError, asyncio.TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="Could not clear clean paper sample.") from exc


async def get_paper_reference_image(
    device_id: DeviceId,
    connection_id: ConnectionId,
    kind: PaperImageKind = "context",
) -> FileResponse:
    """Serve the persisted preview or context PNG for the active camera session."""
    try:
        path = await detection_service.get_paper_reference_image(device_id, connection_id, kind)
    except DetectionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DetectionUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (OSError, RuntimeError, asyncio.TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="Clean paper image unavailable.") from exc
    if path is None:
        raise HTTPException(status_code=404, detail="Clean paper sample image not found.")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})


async def stream_detection_frames(websocket: WebSocket) -> None:
    """One pull request per rendered detection output frame."""
    origin = websocket.headers.get("origin")
    scheme = "https" if websocket.url.scheme == "wss" else "http"
    if origin is not None and origin != f"{scheme}://{websocket.headers.get('host')}":
        await websocket.close(code=1008)
        return
    worker = await detection_service.current_worker()
    await websocket.accept()
    requested_device = websocket.query_params.get("device_id")
    requested_run = websocket.query_params.get("run_id")
    if (
        worker is None
        or requested_device != worker.device_id
        or (requested_run is not None and requested_run != worker.run_id)
    ):
        await websocket.close(code=1008)
        return
    revision = 0
    try:
        while worker.running:
            try:
                message = await asyncio.wait_for(
                    websocket.receive(), timeout=WEBSOCKET_RECEIVE_TIMEOUT_SECONDS,
                )
            except asyncio.TimeoutError:
                continue  # Notice Stop even when a viewer pauses requests.
            if message["type"] == "websocket.disconnect":
                return
            if message.get("text") != "next":
                await websocket.close(code=1008)
                return
            revision, output = await asyncio.to_thread(worker.wait_next_output, revision)
            if not worker.running:
                break
            if output is None:
                await websocket.send_json({"type": "waiting"})
                continue
            await websocket.send_json({
                "type": "frame",
                "device_id": output.device_id,
                "run_id": output.run_id,
                "stream_epoch": output.stream_epoch,
                "frame_index": output.frame_index,
                "captured_at_unix_ms": output.captured_at_unix_ms,
                "width": output.width,
                "height": output.height,
                "pixel_format": output.pixel_format,
                "elapsed_ms": output.elapsed_ms,
            })
            await websocket.send_bytes(output.pixels)
            del output
        await websocket.close()
    except WebSocketDisconnect:
        return
