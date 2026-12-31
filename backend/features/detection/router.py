"""FastAPI HTTP and WebSocket routes for camera spot detection."""

from fastapi import APIRouter

from .controller import (
    get_detection_status,
    start_live_detection,
    stop_live_detection,
    stream_detection_frames,
)

detection_router = APIRouter(prefix="/detection", tags=["detection"])
detection_router.get(
    "/status",
    operation_id="get_detection_status",
    summary="Read live detection status",
)(get_detection_status)
detection_router.post(
    "/start",
    operation_id="start_live_detection",
    summary="Start live detection worker on the active camera stream",
    responses={
        409: {"description": "Camera session inactive, not streaming, waiting for frame or already running"},
        422: {"description": "Invalid ROI"},
    },
)(start_live_detection)
detection_router.post(
    "/stop",
    operation_id="stop_live_detection",
    summary="Stop the active live detection worker",
    responses={
        409: {"description": "Another camera detection session is active"},
    },
)(stop_live_detection)

detection_stream_router = APIRouter(prefix="/ws/detection")
detection_stream_router.websocket("/stream", name="detection_stream")(stream_detection_frames)
