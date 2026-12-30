"""FastAPI HTTP and WebSocket routes for camera spot detection."""

from fastapi import APIRouter

from .controller import (
    capture_detection_background,
    get_detection_artifact,
    get_detection_configuration,
    get_detection_status,
    inspect_single_frame,
    update_detection_configuration,
)

detection_router = APIRouter(prefix="/detection", tags=["detection"])
detection_router.get(
    "/status",
    operation_id="get_detection_status",
    summary="Read live detection status, FPS and counters",
)(get_detection_status)
detection_router.get(
    "/configuration",
    operation_id="get_detection_configuration",
    summary="Read active detection settings and background sample",
)(get_detection_configuration)
detection_router.post(
    "/configuration",
    operation_id="update_detection_configuration",
    summary="Validate, apply and persist detection settings",
    responses={422: {"description": "Invalid detection setting"}},
)(update_detection_configuration)
detection_router.post(
    "/background-sample",
    operation_id="capture_detection_background",
    summary="Capture a clean paper background reference from the live frame",
    responses={
        409: {"description": "Camera session inactive, not streaming or waiting for frame"},
        422: {"description": "Invalid ROI or dark frame"},
    },
)(capture_detection_background)
detection_router.post(
    "/inspect",
    operation_id="inspect_single_frame",
    summary="Run an isolated single-frame inspection",
    responses={
        409: {"description": "Camera session inactive, not streaming or waiting for frame"},
        422: {"description": "Invalid ROI or frame format"},
    },
)(inspect_single_frame)
detection_router.get(
    "/results/{result_id}/artifacts/{stage}",
    operation_id="get_detection_artifact",
    summary="Fetch a cached inspection stage PNG",
    responses={404: {"description": "Artifact unavailable or expired"}},
)(get_detection_artifact)
