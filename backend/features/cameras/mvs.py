"""Discover cameras and acquire the newest frame through the bundled SDK."""

import ctypes
import logging
import math
import time
from collections import Counter
from dataclasses import dataclass, replace
from ipaddress import IPv4Address
from threading import Event, Lock

from .errors import MvsCleanupError
from .schemas import CameraSummary
from .stream_runtime import Frame, StreamRuntime

logger = logging.getLogger("uvicorn.hik")
IMAGE_BUFFER_TIMEOUT_MS = 150
METRICS_INTERVAL_SECONDS = 1

_sdk_lock = Lock()  # Serialize lifecycle changes. Acquisition owns its handle until stop() joins.
_device_info_by_id = {}
_active_camera = None  # ponytail: one open camera. Use a map by device_id for simultaneous streams.
_stream: StreamRuntime | None = None
_grabbing = False  # Native acquisition may remain active after the worker stops.
_sdk = None


def _check(code: int, operation: str) -> None:
    if code:
        raise RuntimeError(f"{operation} failed: 0x{code & 0xFFFFFFFF:08X}")


def _text(field) -> str:
    return bytes(field).partition(b"\0")[0].decode("utf-8", errors="replace").strip()


def _get_sdk():
    global _sdk
    if _sdk is None:
        from vendor.hikrobot_mvs.MvImport import MvCameraControl_class as sdk

        _check(sdk.MvCamera.MV_CC_Initialize(), "MV_CC_Initialize")
        _sdk = sdk
        logger.info("Hikrobot MVS SDK ready.")
    return _sdk


def enumerate_devices() -> list[CameraSummary]:
    global _device_info_by_id
    with _sdk_lock:
        sdk = _get_sdk()
        devices = sdk.MV_CC_DEVICE_INFO_LIST()
        mask = sdk.MV_GIGE_DEVICE | sdk.MV_GENTL_GIGE_DEVICE | sdk.MV_USB_DEVICE
        _check(sdk.MvCamera.MV_CC_EnumDevices(mask, devices), "MV_CC_EnumDevices")

        found = {}
        for index in range(devices.nDeviceNum):
            info = devices.pDeviceInfo[index].contents
            key = index
            same_subnet = False
            if info.nTLayerType in (sdk.MV_GIGE_DEVICE, sdk.MV_GENTL_GIGE_DEVICE):
                data = info.SpecialInfo.stGigEInfo
                ip, transport = str(IPv4Address(data.nCurrentIp)), "GigE"
                mac = ((info.nMacAddrHigh & 0xFFFF) << 32) | info.nMacAddrLow
                subnet = data.nCurrentSubNetMask
                mac_address = mac.to_bytes(6, "big").hex(":").upper() if mac else None
                device_id = f"GigE:mac:{mac_address}" if mac_address else None
                subnet_mask = str(IPv4Address(subnet))
                gateway = str(IPv4Address(data.nDefultGateWay))
                same_subnet = bool(subnet and data.nNetExport and
                                   (data.nNetExport & subnet) == (data.nCurrentIp & subnet))
            elif info.nTLayerType == sdk.MV_USB_DEVICE:
                data = info.SpecialInfo.stUsb3VInfo
                ip, transport = None, "USB3"
                mac_address = subnet_mask = gateway = None
                guid = _text(data.chDeviceGUID)
                device_id = f"USB3:guid:{guid}" if guid else None
            else:
                continue

            serial = _text(data.chSerialNumber)
            if not device_id and serial:
                device_id = f"{transport}:serial:{serial}"
            if transport == "GigE" and device_id:
                key = (device_id, ip)
            if key not in found or (same_subnet and not found[key][1]):
                summary = CameraSummary(
                    device_id=device_id,
                    model=_text(data.chModelName) or "Unknown",
                    serial=serial,
                    ip=ip,
                    transport=transport,
                    device_user=_text(data.chUserDefinedName) or None,
                    mac_address=mac_address,
                    subnet_mask=subnet_mask,
                    gateway=gateway,
                    manufacturer=_text(data.chManufacturerName) or None,
                    version=_text(data.chDeviceVersion) or None,
                    occupy_user=None,  # MV_CC_EnumDevices does not report the controlling client.
                )
                found[key] = summary, same_subnet, info

        counts = Counter(summary.device_id for summary, _, _ in found.values())
        summaries = []
        by_id = {}
        for summary, _, info in found.values():
            device_id = summary.device_id
            if device_id and counts[device_id] == 1:
                by_id[device_id] = sdk.MV_CC_DEVICE_INFO.from_buffer_copy(info)
            elif device_id:
                summary = replace(summary, device_id=None)
            summaries.append(summary)
        _device_info_by_id = by_id
        return summaries


def current_stream() -> StreamRuntime | None:
    stream = _stream
    return stream if stream and stream.running else None


def _stop_grabbing_locked(camera) -> None:
    global _grabbing, _stream
    if _stream is not None:
        _stream.stop()
        _stream = None
    if not _grabbing:
        return
    result = int(camera.MV_CC_StopGrabbing()) & 0xFFFFFFFF
    if result != _get_sdk().MV_E_CALLORDER:  # Already stopped after transport loss.
        _check(result, "MV_CC_StopGrabbing")
    _grabbing = False


def _release(camera, opened: bool) -> None:
    global _grabbing, _stream
    errors = []
    if opened:
        try:
            _stop_grabbing_locked(camera)
        except Exception as exc:
            errors.append(exc)
        finally:
            _grabbing = False
            _stream = None
        try:
            _check(camera.MV_CC_CloseDevice(), "MV_CC_CloseDevice")
        except Exception as exc:
            errors.append(exc)
    try:
        _check(camera.MV_CC_DestroyHandle(), "MV_CC_DestroyHandle")
    except Exception as exc:
        errors.append(exc)
    if errors:
        details = "; ".join(str(error) for error in errors)
        raise MvsCleanupError(f"MVS cleanup failed: {details}")


def _live_device_id() -> str | None:
    """Check the open handle under _sdk_lock, never enumerate to infer a connection."""
    global _active_camera
    if _active_camera is None:
        return None
    device_id, camera = _active_camera
    if camera.MV_CC_IsDeviceConnected():
        return device_id
    try:
        _release(camera, opened=True)
    finally:
        _active_camera = None
    return None


def connected_device_id() -> str | None:
    with _sdk_lock:
        device_id = _live_device_id()
        if device_id is not None and _stream and not _stream.running:
            try:
                _stop_grabbing_locked(_active_camera[1])
            except (OSError, RuntimeError) as exc:
                logger.warning("Could not stop camera acquisition (%s).", exc)
        return device_id


def connect_device(device_id: str) -> None:
    """Open one enumerated camera without starting acquisition."""
    global _active_camera
    with _sdk_lock:
        info = _device_info_by_id.get(device_id)
        if info is None:
            raise LookupError("Camera is no longer present in the latest scan")

        active_id = _live_device_id()
        if active_id is not None:
            if active_id != device_id:
                raise ValueError("Another camera is already connected")
            return

        sdk = _get_sdk()
        camera = sdk.MvCamera()
        _check(camera.MV_CC_CreateHandle(info), "MV_CC_CreateHandle")
        opened = False
        try:
            _check(camera.MV_CC_OpenDevice(sdk.MV_ACCESS_Exclusive, 0), "MV_CC_OpenDevice")
            opened = True
            if not camera.MV_CC_IsDeviceConnected():
                raise RuntimeError("MV_CC_IsDeviceConnected returned false")
            if info.nTLayerType == sdk.MV_GIGE_DEVICE:
                size = camera.MV_CC_GetOptimalPacketSize()
                # The SDK wrapper also returns unsigned error codes here.
                if 0 < size <= 65535:
                    logger.info("Optimal GigE packet size: %d bytes.", size)
                else:
                    logger.warning("GigE packet size unavailable (0x%08X).", size & 0xFFFFFFFF)
        except Exception as exc:
            try:
                _release(camera, opened)
            except Exception as cleanup_error:
                raise RuntimeError(f"{exc}; {cleanup_error}") from exc
            raise
        _active_camera = device_id, camera


def _read_float(camera, sdk, key: str) -> float | None:
    try:
        value = sdk.MVCC_FLOATVALUE()
        if camera.MV_CC_GetFloatValue(key, value):
            return None
    except (OSError, RuntimeError):
        return None
    current = value.fCurValue
    return current if math.isfinite(current) and (key == "Gain" or current >= 0) else None


@dataclass(slots=True)
class _CameraMetrics:
    """Camera readings and the capture rate for one acquisition session."""
    sample_start_seconds: float | None = None
    received_frames: int = 0
    received_fps: float | None = None
    fps: float | None = None
    exposure_us: float | None = None
    gain_db: float | None = None

    def refresh(self, camera, sdk) -> None:
        now = time.monotonic()
        if self.sample_start_seconds is not None:
            self.received_frames += 1
            elapsed = now - self.sample_start_seconds
            if elapsed < METRICS_INTERVAL_SECONDS:
                return
            self.received_fps = self.received_frames / elapsed
        self.sample_start_seconds = now
        self.received_frames = 0
        self.fps = _read_float(camera, sdk, "ResultingFrameRate")
        self.exposure_us = _read_float(camera, sdk, "ExposureTime")
        self.gain_db = _read_float(camera, sdk, "Gain")


def _read_latest(camera, sdk, metrics: _CameraMetrics, first_read_done: Event | None = None) -> Frame | None:
    frame = sdk.MV_FRAME_OUT()
    result = camera.MV_CC_GetImageBuffer(frame, IMAGE_BUFFER_TIMEOUT_MS) & 0xFFFFFFFF
    if result in (sdk.MV_E_NODATA, sdk.MV_E_ABNORMAL_IMAGE):
        return None
    _check(result, "MV_CC_GetImageBuffer")
    try:
        info = frame.stFrameInfo
        width, height = info.nExtendWidth or info.nWidth, info.nExtendHeight or info.nHeight
        size = info.nFrameLenEx or info.nFrameLen
        if not frame.pBufAddr or not width or not height or not size or size > 0xFFFFFFFF:
            raise RuntimeError("Invalid MVS image buffer")
        if info.nLostPacket:
            return None
        captured_at_unix_ms = time.time_ns() // 1_000_000
        count = width * height
        pixel_type = info.enPixelType
        fmt = {
            sdk.PixelType_Gvsp_Mono8: "mono8",
            sdk.PixelType_Gvsp_RGB8_Packed: "rgb8",
            sdk.PixelType_Gvsp_BGR8_Packed: "bgr8",
        }.get(pixel_type)
        if fmt:
            length = count if fmt == "mono8" else count * 3
            if size < length:
                raise RuntimeError("Incomplete MVS pixel buffer")
            pixels = ctypes.string_at(frame.pBufAddr, length)
        else:
            # Bayer and higher bit depths need an SDK pixel conversion for the browser.
            if count > size * 8 or count * 3 > 0xFFFFFFFF:
                raise RuntimeError("Invalid MVS conversion dimensions")
            output = (ctypes.c_ubyte * (count * 3))()
            params = sdk.MV_CC_PIXEL_CONVERT_PARAM_EX(
                nWidth=width, nHeight=height, enSrcPixelType=pixel_type,
                pSrcData=frame.pBufAddr, nSrcDataLen=size, enDstPixelType=sdk.PixelType_Gvsp_RGB8_Packed,
                pDstBuffer=output, nDstBufferSize=len(output),
            )
            _check(camera.MV_CC_ConvertPixelTypeEx(params), "MV_CC_ConvertPixelTypeEx")
            if params.nDstLen != len(output):
                raise RuntimeError("Incomplete MVS converted image")
            fmt, pixels = "rgb8", bytes(output)
        index, exposure, gain = info.nFrameNum, info.fExposureTime, info.fGain
    finally:
        _check(camera.MV_CC_FreeImageBuffer(frame), "MV_CC_FreeImageBuffer")
    # Start depends on a successful capture and buffer release, not on optional node reads.
    if first_read_done is not None and not first_read_done.is_set():
        first_read_done.set()
    metrics.refresh(camera, sdk)
    # MVS zero-fills missing chunk fields. Only a successful Gain read can confirm 0 dB.
    return Frame(
        index, captured_at_unix_ms, width, height, fmt, pixels, fps=metrics.fps,
        exposure_us=exposure if math.isfinite(exposure) and exposure > 0 else metrics.exposure_us,
        gain_db=gain if math.isfinite(gain) and gain != 0 else metrics.gain_db,
        # MVS uses the original frame length, before conversion to browser pixels.
        bandwidth_mbps=size * metrics.received_fps * 8 / 1_000_000 if metrics.received_fps is not None else None,
    )


def set_streaming(device_id: str, enabled: bool) -> None:
    global _grabbing, _stream
    with _sdk_lock:
        if _live_device_id() != device_id or _active_camera is None:
            raise ValueError("The requested camera is not connected")
        _, camera = _active_camera
        if not enabled:
            _stop_grabbing_locked(camera)
            return
        if current_stream() is not None:
            return
        _stop_grabbing_locked(camera)
        sdk = _get_sdk()
        _check(camera.MV_CC_SetGrabStrategy(sdk.MV_GrabStrategy_LatestImagesOnly), "MV_CC_SetGrabStrategy")
        metrics = _CameraMetrics()
        session = StreamRuntime(device_id, lambda ready: _read_latest(camera, sdk, metrics, ready))
        _check(camera.MV_CC_StartGrabbing(), "MV_CC_StartGrabbing")
        _grabbing = True
        try:
            session.start()
        except Exception as exc:
            try:
                session.stop()
                _stop_grabbing_locked(camera)
            except Exception as cleanup_error:
                raise RuntimeError(f"{exc}; {cleanup_error}") from exc
            raise
        _stream = session


def disconnect_device(device_id: str) -> None:
    """Release only the requested camera, keeping MVS and the scan cache ready."""
    global _active_camera
    with _sdk_lock:
        if _active_camera is None:
            return
        active_id, camera = _active_camera
        if device_id != active_id:
            raise ValueError("Another camera is connected")
        try:
            _release(camera, opened=True)
        finally:
            _active_camera = None


def close_sdk() -> None:
    global _sdk, _active_camera
    with _sdk_lock:
        errors = []
        try:
            if _active_camera is not None:
                _, camera = _active_camera
                try:
                    _release(camera, opened=True)
                except Exception as exc:
                    errors.append(exc)
                finally:
                    _active_camera = None
        finally:
            _device_info_by_id.clear()
            if _sdk is not None:
                try:
                    _check(_sdk.MvCamera.MV_CC_Finalize(), "MV_CC_Finalize")
                except Exception as exc:
                    errors.append(exc)
                _sdk = None
        if errors:
            details = "; ".join(str(error) for error in errors)
            raise RuntimeError(f"MVS shutdown failed: {details}")
