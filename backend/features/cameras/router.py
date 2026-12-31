from fastapi import APIRouter

from .controller import (
    connect_camera_device, discard_camera_recording, disconnect_camera_device, download_camera_recording,
    get_camera_auto_exposure, get_camera_connection_status, get_camera_image_quality, get_camera_recording,
    get_camera_roi, reboot_camera_device, save_camera_user_set, scan_camera_devices, set_camera_auto_exposure,
    start_camera_recording, start_camera_stream, stop_camera_recording, stop_camera_stream,
    stream_camera_frames, update_camera_image_quality, update_camera_roi,
)
from .schemas import CameraConnectionStatus, ConnectDeviceResponse

camera_router = APIRouter(prefix="/camera", tags=["camera"])
camera_router.get(
    "/scan-devices",
    operation_id="scan_camera_devices",
    summary="Scan camera devices",
    responses={503: {"description": "MVS camera discovery failed"}},
)(scan_camera_devices)
camera_router.get(
    "/connection-status",
    operation_id="get_camera_connection_status",
    summary="Read camera connection status",
    responses={503: {"description": "MVS connection status unavailable"}},
)(get_camera_connection_status)
camera_router.get(
    "/image-quality",
    operation_id="get_camera_image_quality",
    summary="Read Image Quality settings for the active camera connection",
    responses={
        409: {"description": "The requested camera connection is no longer active"},
        503: {"description": "Camera settings unavailable"},
    },
)(get_camera_image_quality)
camera_router.post(
    "/image-quality",
    operation_id="update_camera_image_quality",
    summary="Write Image Quality settings for the active camera connection",
    responses={
        409: {"description": "Camera session changed or the setting is locked"},
        422: {"description": "Invalid parameter or value outside the camera range"},
        503: {"description": "Camera settings could not be applied"},
    },
)(update_camera_image_quality)
camera_router.get(
    "/auto-exposure",
    operation_id="get_camera_auto_exposure",
    summary="Read app Auto Exposure and latest measured Mono8 mean",
)(get_camera_auto_exposure)
camera_router.post(
    "/auto-exposure",
    operation_id="set_camera_auto_exposure",
    summary="Update app Auto Exposure settings for the active camera connection",
    responses={
        409: {"description": "Camera session changed, Mono8 unavailable or exposure is locked"},
        422: {"description": "Missing or invalid Auto Exposure setting"},
        503: {"description": "Auto Exposure could not be configured"},
    },
)(set_camera_auto_exposure)
camera_router.get(
    "/roi",
    operation_id="get_camera_roi",
    summary="Read persisted ROI profile for the active camera connection",
    responses={
        409: {"description": "The requested camera connection is no longer active"},
        503: {"description": "Camera ROI unavailable"},
    },
)(get_camera_roi)
camera_router.post(
    "/roi",
    operation_id="update_camera_roi",
    summary="Persist ROI profile for the active camera connection",
    responses={
        409: {"description": "Camera session changed or Live Detect is running"},
        422: {"description": "ROI rectangle is outside the frame dimensions"},
        503: {"description": "Database unavailable"},
    },
)(update_camera_roi)
camera_router.post(
    "/connect-device",
    operation_id="connect_camera_device",
    summary="Connect a camera device",
    responses={
        404: {"description": "Camera is no longer present"},
        409: {"description": "Camera information changed or another camera is connected"},
        503: {"model": ConnectDeviceResponse, "description": "MVS camera connection failed"},
    },
)(connect_camera_device)
camera_router.post(
    "/disconnect-device",
    operation_id="disconnect_camera_device",
    summary="Disconnect a camera device",
    responses={
        409: {"description": "Another camera is connected"},
        503: {"description": "MVS camera disconnection failed"},
    },
)(disconnect_camera_device)
camera_router.post(
    "/reboot-device",
    operation_id="reboot_camera_device",
    summary="Stop acquisition and reboot the connected camera",
    responses={
        409: {"description": "The confirmed camera connection is no longer active"},
        503: {"description": "Reboot unconfirmed or handle cleanup failed after an accepted reboot"},
    },
)(reboot_camera_device)
camera_router.post(
    "/user-set-save",
    operation_id="save_camera_user_set",
    summary="Save settings to UserSet1, select it at startup and resume active acquisition",
    responses={
        409: {"description": "Camera connection, acquisition state or Image Quality changed"},
        503: {"description": "UserSet1 save could not be confirmed"},
    },
)(save_camera_user_set)
camera_router.post(
    "/start-stream",
    operation_id="start_camera_stream",
    summary="Start newest-frame camera stream",
    response_model=CameraConnectionStatus,
    responses={
        409: {"description": "Camera is not connected"},
        503: {"description": "MVS stream start failed"},
    },
)(start_camera_stream)
camera_router.post(
    "/stop-stream",
    operation_id="stop_camera_stream",
    summary="Stop newest-frame camera stream",
    response_model=CameraConnectionStatus,
    responses={
        409: {"description": "Another camera is connected"},
        503: {"description": "MVS stream stop failed"},
    },
)(stop_camera_stream)
camera_router.get(
    "/recording",
    operation_id="get_camera_recording",
    summary="Read current MP4 recording state",
)(get_camera_recording)
camera_router.post(
    "/start-recording",
    operation_id="start_camera_recording",
    summary="Start backend MP4 recording for the active stream",
    responses={
        409: {"description": "Camera is not streaming, session changed or recording is already active"},
        503: {"description": "FFmpeg or temporary recording storage failed"},
    },
)(start_camera_recording)
camera_router.post(
    "/stop-recording",
    operation_id="stop_camera_recording",
    summary="Stop MP4 recording and prepare a one-time download",
    responses={
        409: {"description": "The confirmed camera connection is no longer active"},
        503: {"description": "Recording finalization failed or produced no frames"},
    },
)(stop_camera_recording)
camera_router.get(
    "/recording-files/{recording_id}",
    operation_id="download_camera_recording",
    summary="Download a temporary MP4 recording and delete it immediately",
    responses={404: {"description": "Temporary recording file is unavailable or already deleted"}},
)(download_camera_recording)
camera_router.delete(
    "/recording-files/{recording_id}",
    operation_id="discard_camera_recording",
    summary="Discard a temporary MP4 recording immediately",
)(discard_camera_recording)

camera_stream_router = APIRouter(prefix="/ws/camera")
camera_stream_router.websocket("/stream", name="camera_stream")(stream_camera_frames)
