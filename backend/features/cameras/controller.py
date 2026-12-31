import asyncio

from fastapi import HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from ...exceptions import AppError
from .errors import CameraConflictError, CameraNotFoundError, CameraParameterError, RebootCleanupError
from .schemas import (
    AutoExposureRequest, AutoExposureStatusResponse, CameraConnectionStatus, CameraRoiResponse,
    CameraRoiUpdateRequest, CameraSummary, ConnectDeviceRequest, ConnectDeviceResponse, ConnectionId, DeviceId,
    DeviceRequest, DiscardRecordingResponse, ImageQualityResponse, ImageQualityUpdateRequest, RebootDeviceRequest,
    RecordingId, RecordingRequest, RecordingStatusResponse, UserSetSaveRequest, UserSetSaveResponse,
)
from .service import camera_service

WEBSOCKET_RECEIVE_TIMEOUT_SECONDS = 1


async def scan_camera_devices() -> list[CameraSummary]:
    """Scan for GigE and USB3 cameras without opening them."""
    try:
        return await camera_service.scan_devices()
    except (ImportError, OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Hikrobot MVS camera discovery failed.") from exc


async def get_camera_connection_status(response: Response) -> CameraConnectionStatus:
    """Return the current MVS connection without scanning or opening a camera."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await camera_service.connection_status()
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Camera connection status unavailable.") from exc


async def get_camera_image_quality(
    device_id: DeviceId, connection_id: ConnectionId, response: Response,
) -> ImageQualityResponse:
    """Read current values, limits and access from the requested camera session."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await camera_service.image_quality(device_id, connection_id)
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Camera settings unavailable.") from exc


async def update_camera_image_quality(request: ImageQualityUpdateRequest, response: Response) -> ImageQualityResponse:
    """Write requested Image Quality nodes and return the confirmed camera values."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await camera_service.update_image_quality(request)
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except CameraParameterError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Camera settings could not be applied.") from exc


async def get_camera_auto_exposure(
    device_id: DeviceId, connection_id: ConnectionId, response: Response,
) -> AutoExposureStatusResponse:
    """Read the state and latest sampled mean without reading SDK exposure nodes."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await camera_service.auto_exposure_status(device_id, connection_id)
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Auto Exposure status unavailable.") from exc


async def set_camera_auto_exposure(request: AutoExposureRequest, response: Response) -> AutoExposureStatusResponse:
    """Configure the backend loop and return its confirmed status."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await camera_service.set_auto_exposure(request)
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Auto Exposure could not be configured.") from exc


async def get_camera_roi(
    device_id: DeviceId, connection_id: ConnectionId, response: Response,
) -> CameraRoiResponse:
    """Read the persisted ROI profile for the active camera session."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await camera_service.get_roi(device_id, connection_id)
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Camera ROI unavailable.") from exc


async def update_camera_roi(
    payload: CameraRoiUpdateRequest, request: Request, response: Response,
) -> CameraRoiResponse:
    """Persist and broadcast the ROI profile for the active camera session."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await camera_service.save_roi(payload, client_uid=request.headers.get("x-client-id"))
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except CameraParameterError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc) or "Camera ROI could not be saved.") from exc


async def connect_camera_device(request: ConnectDeviceRequest) -> ConnectDeviceResponse:
    """Submit one complete scan result to open the camera without starting a stream."""
    try:
        status = await camera_service.connect_device(request)
    except CameraNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ImportError, OSError, RuntimeError) as exc:
        failure = ConnectDeviceResponse(device_id=request.device_id, connected=False, message="Camera connection failed")
        raise AppError(503, failure.message, data=failure) from exc
    return ConnectDeviceResponse(**status.model_dump(), message="Camera connected")


async def disconnect_camera_device(request: DeviceRequest) -> CameraConnectionStatus:
    """Close the specified camera without clearing the device list."""
    try:
        return await camera_service.disconnect_device(request.device_id)
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Camera disconnection failed.") from exc


async def reboot_camera_device(request: RebootDeviceRequest) -> CameraConnectionStatus:
    """Request DeviceReset and release the connection without reconnecting."""
    try:
        return await camera_service.reboot_device(request.device_id, request.connection_id)
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RebootCleanupError as exc:
        raise AppError(503, "Reboot accepted, but camera handle cleanup failed.",
                       code="REBOOT_CLEANUP_FAILED", data=CameraConnectionStatus(connected=False, device_id=None)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Camera reboot could not be confirmed.") from exc


async def save_camera_user_set(request: UserSetSaveRequest) -> UserSetSaveResponse:
    """Persist the active settings in UserSet1 and make it the startup set."""
    try:
        return await camera_service.save_user_set(request)
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Saving UserSet1 could not be confirmed.") from exc


async def _set_streaming(request: DeviceRequest, enabled: bool) -> CameraConnectionStatus:
    try:
        return await camera_service.set_streaming(request.device_id, enabled)
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Camera stream operation failed.") from exc


async def start_camera_stream(request: DeviceRequest) -> CameraConnectionStatus:
    return await _set_streaming(request, True)


async def stop_camera_stream(request: DeviceRequest) -> CameraConnectionStatus:
    return await _set_streaming(request, False)


async def get_camera_recording(response: Response) -> RecordingStatusResponse:
    """Return the active or latest temporary recording state."""
    response.headers["Cache-Control"] = "no-store"
    return await camera_service.recording_status()


async def start_camera_recording(request: RecordingRequest, response: Response) -> RecordingStatusResponse:
    """Start an MP4 recording worker for the active streaming session."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await camera_service.start_recording(request.device_id, request.connection_id)
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


async def stop_camera_recording(request: RecordingRequest, response: Response) -> RecordingStatusResponse:
    """Flush and close the active MP4 recording and expose its one-time download ID."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await camera_service.stop_recording(request.device_id, request.connection_id)
    except CameraConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


async def download_camera_recording(recording_id: RecordingId) -> FileResponse:
    """Stream a completed temporary MP4 to the client and delete it immediately afterwards."""
    try:
        path, filename, cleanup = await camera_service.acquire_recording_download(recording_id)
    except CameraNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=filename,
        headers={"Cache-Control": "no-store"},
        background=BackgroundTask(cleanup),
    )


async def discard_camera_recording(recording_id: RecordingId, response: Response) -> DiscardRecordingResponse:
    """Delete an un-downloaded temporary MP4 recording immediately."""
    response.headers["Cache-Control"] = "no-store"
    return await camera_service.discard_recording(recording_id)


async def stream_camera_frames(websocket: WebSocket) -> None:
    """One request per rendered frame. A viewer never queues work on the camera thread."""
    origin = websocket.headers.get("origin")
    scheme = "https" if websocket.url.scheme == "wss" else "http"
    if origin is not None and origin != f"{scheme}://{websocket.headers.get('host')}":
        await websocket.close(code=1008)
        return
    stream = await camera_service.current_stream()
    await websocket.accept()
    if not stream or websocket.query_params.get("device_id") != stream.device_id:
        await websocket.close(code=1008)
        return
    revision = 0
    try:
        while stream.running:
            try:
                message = await asyncio.wait_for(
                    websocket.receive(), timeout=WEBSOCKET_RECEIVE_TIMEOUT_SECONDS,
                )
            except asyncio.TimeoutError:
                continue  # Notice Stop even when a viewer no longer requests frames.
            if message["type"] == "websocket.disconnect":
                return
            if message.get("text") != "next":
                await websocket.close(code=1008)
                return
            revision, frame = await asyncio.to_thread(stream.wait_next, revision)
            if not stream.running:
                break
            if frame is None:
                await websocket.send_json({"type": "waiting"})
                continue
            await websocket.send_json({
                "type": "frame", "device_id": stream.device_id, "stream_epoch": stream.epoch,
                "frame_index": frame.frame_index, "captured_at_unix_ms": frame.captured_at_unix_ms,
                "width": frame.width, "height": frame.height, "pixel_format": frame.pixel_format,
                "fps": frame.fps, "exposure_us": frame.exposure_us, "gain_db": frame.gain_db,
                "bandwidth_mbps": frame.bandwidth_mbps,
            })
            await websocket.send_bytes(frame.pixels)
            del frame  # Release this viewer's reference before it asks for another image.
        await websocket.close()
    except WebSocketDisconnect:
        return
