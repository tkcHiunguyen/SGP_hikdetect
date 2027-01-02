"""FastAPI HTTP and WebSocket routes for camera spot detection."""

from fastapi import APIRouter

from .controller import (
    apply_paper_reference,
    capture_paper_snapshot,
    clear_paper_reference,
    get_detection_config,
    get_detection_status,
    get_paper_reference,
    get_paper_reference_image,
    get_paper_snapshot_image,
    start_live_detection,
    stop_live_detection,
    stream_detection_frames,
    update_detection_config,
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
detection_router.get(
    "/config",
    operation_id="get_detection_config",
    summary="Read persisted detection configuration for the active camera",
    responses={409: {"description": "Camera session inactive"}},
)(get_detection_config)
detection_router.put(
    "/config",
    operation_id="update_detection_config",
    summary="Persist detection configuration and hot-update active worker",
    responses={
        409: {"description": "Camera session inactive"},
        422: {"description": "Invalid detection configuration"},
    },
)(update_detection_config)
detection_router.get(
    "/paper-reference",
    operation_id="get_paper_reference",
    summary="Read persisted clean paper sample for the active camera",
    responses={409: {"description": "Camera session inactive"}},
)(get_paper_reference)
detection_router.post(
    "/paper-reference/snapshot",
    operation_id="capture_paper_snapshot",
    summary="Acquire a single camera frame for clean paper ROI selection",
    responses={
        409: {"description": "Camera disconnected, timed out, or Live Detect active"},
        422: {"description": "Unsupported frame format"},
    },
)(capture_paper_snapshot)
detection_router.get(
    "/paper-reference/snapshots/{snapshot_id}",
    operation_id="get_paper_snapshot_image",
    summary="Fetch temporary captured snapshot PNG",
    responses={404: {"description": "Snapshot expired or not found"}},
)(get_paper_snapshot_image)
detection_router.post(
    "/paper-reference",
    operation_id="apply_paper_reference",
    summary="Compute and persist clean paper reference from snapshot crop",
    responses={
        409: {"description": "Camera session inactive, snapshot expired, or Live Detect active"},
        422: {"description": "Invalid crop or dark region"},
    },
)(apply_paper_reference)
detection_router.delete(
    "/paper-reference",
    operation_id="clear_paper_reference",
    summary="Clear persisted clean paper sample for the active camera",
    responses={409: {"description": "Camera session inactive or Live Detect active"}},
)(clear_paper_reference)
detection_router.get(
    "/paper-reference/image",
    operation_id="get_paper_reference_image",
    summary="Serve persisted preview or context PNG for the active camera",
    responses={
        404: {"description": "Clean paper sample image not found"},
        409: {"description": "Camera session inactive"},
    },
)(get_paper_reference_image)

detection_stream_router = APIRouter(prefix="/ws/detection")
detection_stream_router.websocket("/stream", name="detection_stream")(stream_detection_frames)
