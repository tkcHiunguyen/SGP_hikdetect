"""Discover cameras and acquire the newest frame through the bundled SDK."""

import ctypes
import logging
import math
import time
from collections import Counter
from dataclasses import dataclass, field, replace
from ipaddress import IPv4Address
from pathlib import Path
from threading import Event, Lock
from uuid import uuid4

from .auto_exposure import (
    MAX_EXPOSURE_US, MIN_EXPOSURE_US, SAMPLE_FRAME_INTERVAL, AutoExposure, AutoExposureWorker as _AutoExposureWorker,
)
from .errors import CameraParameterError, MvsCleanupError, RebootCleanupError
from .schemas import (
    AutoExposureRequest, AutoExposureStatusResponse, CameraConnectionStatus, CameraParameter, CameraSummary,
    ImageQualityResponse, ImageQualityUpdateRequest, UserSetSaveRequest, UserSetSaveResponse,
)
from .stream_runtime import Frame, StreamRuntime

logger = logging.getLogger("uvicorn.hik")
IMAGE_BUFFER_TIMEOUT_MS = 150
SINGLE_FRAME_TIMEOUT_SECONDS = 2.0
METRICS_INTERVAL_SECONDS = 1
_PACKET_DIR = Path(__file__).resolve().parents[3] / "storage" / "gige"

_sdk_lock = Lock()  # Serialize lifecycle changes. Acquisition owns its handle until stop() joins.
_node_lock = Lock()  # Serialize GenICam access with the stream header, never buffer acquisition.
_device_info_by_id = {}
_active_camera = None  # ponytail: one open camera. Use a map by device_id for simultaneous streams.
_pending_destroy = None  # A reset handle is never live again, even if DestroyHandle fails.
_stream: StreamRuntime | None = None
_grabbing = False  # Native acquisition may remain active after the worker stops.
_sdk = None


@dataclass(slots=True)
class _OpenCamera:
    device_id: str
    camera: object
    connection_id: str
    original_packet_size: int | None = None
    optimal_packet_size: int | None = None
    packet_restore_pending: bool = False
    auto_exposure: AutoExposure = field(default_factory=AutoExposure)
    auto_exposure_worker: _AutoExposureWorker | None = field(default=None, init=False, repr=False)

    @property
    def _packet_file(self) -> Path:
        return _PACKET_DIR / (self.device_id.encode().hex() + ".txt")

    def _read_packet_size(self) -> int | None:
        node = _get_sdk().MVCC_INTVALUE_EX()
        try:
            _check(self.camera.MV_CC_GetIntValueEx("GevSCPSPacketSize", node), "Read GigE packet size")
        except (OSError, RuntimeError) as exc:
            logger.warning("GigE packet size unavailable (%s).", exc)
            return None
        return node.nCurValue if 0 < node.nCurValue <= 65535 else None

    def _recover_packet_size(self) -> None:
        """Recognize our temporary value across link loss or a backend restart."""
        try:
            record = self._packet_file.read_text(encoding="ascii")
            original, temporary = map(int, record.split())
            if not (0 < original <= 65535 and 0 < temporary <= 65535 and original != temporary):
                raise ValueError("Invalid packet sizes")
        except FileNotFoundError:
            return
        except ValueError as exc:
            raise RuntimeError("Invalid GigE packet recovery record") from exc
        if self.original_packet_size is None:
            raise RuntimeError("Cannot verify pending GigE packet recovery")
        if self.original_packet_size == temporary:
            self.original_packet_size = original
            self.packet_restore_pending = True
        else:
            # Already restored or changed externally. Do not overwrite another configuration.
            self._packet_file.unlink(missing_ok=True)

    def probe_packet_size(self) -> None:
        self.original_packet_size = self._read_packet_size()
        self._recover_packet_size()
        if self.original_packet_size is None:
            return
        try:
            size = self.camera.MV_CC_GetOptimalPacketSize()
            # The SDK also returns unsigned error codes here.
            if not 0 < size <= 65535:
                raise RuntimeError(f"Invalid SDK packet size: 0x{size & 0xFFFFFFFF:08X}")
            logger.info("GigE packet size: %d bytes, optimal: %d bytes.", self.original_packet_size, size)
            if size != self.original_packet_size:
                self.optimal_packet_size = size
        except (OSError, RuntimeError) as exc:
            logger.warning("Skipping GigE packet size optimization (%s).", exc)

    def _set_packet_size(self, size: int) -> None:
        _check(self.camera.MV_CC_SetIntValue("GevSCPSPacketSize", size), "Set GigE packet size")
        if self._read_packet_size() != size:
            raise RuntimeError(f"Camera did not confirm GigE packet size {size}")

    def use_stream_packet_size(self) -> None:
        if self.optimal_packet_size is None:
            return
        # Record the original before changing the device, never on the capture thread.
        try:
            _PACKET_DIR.mkdir(parents=True, exist_ok=True)
            pending = self._packet_file.with_suffix(".tmp")
            pending.write_text(f"{self.original_packet_size} {self.optimal_packet_size}", encoding="ascii")
            pending.replace(self._packet_file)
        except OSError as exc:
            logger.warning("Skipping GigE optimization without a recovery record (%s).", exc)
            return
        self.packet_restore_pending = True
        try:
            self._set_packet_size(self.optimal_packet_size)
        except (OSError, RuntimeError) as exc:
            logger.warning("Skipping GigE packet size optimization (%s).", exc)
            self.optimal_packet_size = None
            self.restore_packet_size(check_first=True)

    def has_pending_packet_recovery(self) -> bool:
        return self.original_packet_size is None and self.device_id.startswith("GigE:") and self._packet_file.is_file()

    def restore_packet_size(self, *, check_first: bool = False) -> None:
        # Keep the original value pending until confirmed, especially before UserSetSave.
        if self.packet_restore_pending:
            if not check_first or self._read_packet_size() != self.original_packet_size:
                self._set_packet_size(self.original_packet_size)
            self._packet_file.unlink(missing_ok=True)
            self.packet_restore_pending = False

    def status(self) -> CameraConnectionStatus:
        return CameraConnectionStatus(
            connected=True, device_id=self.device_id, connection_id=self.connection_id,
            streaming=current_stream() is not None,
        )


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


def _stop_grabbing_locked(active: _OpenCamera) -> None:
    global _grabbing, _stream
    had_stream = _stream is not None
    if _stream is not None:
        _stream.stop()
        _stream = None
    if active.auto_exposure_worker is not None:
        active.auto_exposure_worker.stop()
        active.auto_exposure_worker = None
    if had_stream:
        with _node_lock:
            auto = active.auto_exposure
            if auto.enabled:
                active.auto_exposure = AutoExposure(enabled=True, target_gray=auto.target_gray, status="waiting")
    if _grabbing:
        result = int(active.camera.MV_CC_StopGrabbing()) & 0xFFFFFFFF
        if result != _get_sdk().MV_E_CALLORDER:  # Already stopped after transport loss.
            _check(result, "MV_CC_StopGrabbing")
        _grabbing = False
    active.restore_packet_size()


def _release(active: _OpenCamera, opened: bool) -> None:
    global _grabbing, _stream
    camera = active.camera
    errors = []
    if opened:
        try:
            _stop_grabbing_locked(active)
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


def _destroy_pending_handle() -> None:
    global _pending_destroy
    if _pending_destroy is not None:
        _release(_pending_destroy, opened=False)
        _pending_destroy = None


def _live_camera() -> _OpenCamera | None:
    """Check the open handle under _sdk_lock, never enumerate to infer a connection."""
    global _active_camera
    if _active_camera is None:
        return None
    if _active_camera.camera.MV_CC_IsDeviceConnected():
        return _active_camera
    try:
        _release(_active_camera, opened=True)
    finally:
        _active_camera = None
    return None


def connection_status() -> CameraConnectionStatus:
    with _sdk_lock:
        active = _live_camera()
        if active is None:
            return CameraConnectionStatus(connected=False, device_id=None)
        if _stream and not _stream.running:
            try:
                _stop_grabbing_locked(active)
            except (OSError, RuntimeError) as exc:
                logger.warning("Could not stop camera acquisition (%s).", exc)
        return active.status()


def connect_device(device_id: str) -> CameraConnectionStatus:
    """Open one enumerated camera without starting acquisition."""
    global _active_camera
    with _sdk_lock:
        info = _device_info_by_id.get(device_id)
        if info is None:
            raise LookupError("Camera is no longer present in the latest scan")

        active = _live_camera()
        if active is not None:
            if active.device_id != device_id:
                raise ValueError("Another camera is already connected")
            return active.status()

        _destroy_pending_handle()
        sdk = _get_sdk()
        camera = sdk.MvCamera()
        active = _OpenCamera(device_id, camera, uuid4().hex)
        _check(camera.MV_CC_CreateHandle(info), "MV_CC_CreateHandle")
        opened = False
        try:
            _check(camera.MV_CC_OpenDevice(sdk.MV_ACCESS_Exclusive, 0), "MV_CC_OpenDevice")
            opened = True
            if not camera.MV_CC_IsDeviceConnected():
                raise RuntimeError("MV_CC_IsDeviceConnected returned false")
            if info.nTLayerType == sdk.MV_GIGE_DEVICE:
                active.probe_packet_size()
        except Exception as exc:
            try:
                _release(active, opened)
            except Exception as cleanup_error:
                raise RuntimeError(f"{exc}; {cleanup_error}") from exc
            raise
        _active_camera = active
        return _active_camera.status()


def _read_float_node(camera, sdk, key: str):
    try:
        value = sdk.MVCC_FLOATVALUE()
        if camera.MV_CC_GetFloatValue(key, value):
            return None
    except (OSError, RuntimeError):
        return None
    current = value.fCurValue
    return value if math.isfinite(current) and (key == "Gain" or current >= 0) else None


def _read_float(camera, sdk, key: str) -> float | None:
    node = _read_float_node(camera, sdk, key)
    return node.fCurValue if node is not None else None


def _read_parameter(camera, sdk, key: str) -> CameraParameter | None:
    node = _read_float_node(camera, sdk, key)
    if node is None or not (math.isfinite(node.fMin) and math.isfinite(node.fMax)
                            and node.fMin <= node.fCurValue <= node.fMax):
        return None
    access = sdk.MV_XML_AccessMode()
    try:
        writable = camera.MV_XML_GetNodeAccessMode(key, access) == 0 and access.value == sdk.AM_RW
    except (OSError, RuntimeError):
        writable = False
    return CameraParameter(value=node.fCurValue, min=node.fMin, max=node.fMax, writable=writable)


def _read_auto_exposure(camera, sdk) -> bool | None:
    mode = sdk.MVCC_ENUMVALUE()
    try:
        if camera.MV_CC_GetEnumValue("ExposureAuto", mode):
            return None
    except (OSError, RuntimeError):
        return None
    return mode.nCurValue != sdk.MV_EXPOSURE_AUTO_MODE_OFF


def _confirmed_camera(device_id: str, connection_id: str) -> _OpenCamera:
    active = _live_camera()
    if active is None or active.device_id != device_id or active.connection_id != connection_id:
        raise ValueError("The confirmed camera connection is no longer active")
    return active


_QUALITY_NODES = {"exposure_us": "ExposureTime", "gain_db": "Gain", "frame_rate": "AcquisitionFrameRate"}


def _read_image_quality(active: _OpenCamera, sdk) -> ImageQualityResponse:
    fields = {name: _read_parameter(active.camera, sdk, key) for name, key in _QUALITY_NODES.items()}
    if not any(fields.values()):
        raise RuntimeError("No Image Quality nodes available")
    return ImageQualityResponse(
        device_id=active.device_id, connection_id=active.connection_id,
        auto_exposure=_read_auto_exposure(active.camera, sdk), app_auto_exposure=active.auto_exposure.snapshot(), **fields,
    )


def image_quality(device_id: str, connection_id: str) -> ImageQualityResponse:
    """Read settings once per request, independently of the per-frame header."""
    with _sdk_lock:
        active = _confirmed_camera(device_id, connection_id)
        with _node_lock:
            return _read_image_quality(active, _get_sdk())


def set_image_quality(request: ImageQualityUpdateRequest) -> ImageQualityResponse:
    """Validate and confirm one manual edit without changing acquisition or auto modes."""
    with _sdk_lock:
        active = _confirmed_camera(request.device_id, request.connection_id)
        camera, sdk = active.camera, _get_sdk()
        key = _QUALITY_NODES[request.parameter]
        with _node_lock:
            current = _read_parameter(camera, sdk, key)
            if current is None:
                raise RuntimeError(f"{key} unavailable")
            if not current.writable or (key == "ExposureTime" and (
                active.auto_exposure.enabled or _read_auto_exposure(camera, sdk)
            )):
                raise ValueError(f"{key} is locked")
            if not current.min <= request.value <= current.max:
                raise CameraParameterError(f"{key} must be between {current.min:g} and {current.max:g}")
            if request.value != current.value:
                _check(camera.MV_CC_SetFloatValue(key, request.value), f"Set {key}")
            result = _read_image_quality(active, sdk)
            if getattr(result, request.parameter) is None:
                raise RuntimeError(f"Could not confirm {key}")
            return result


def _auto_exposure_status(active: _OpenCamera) -> AutoExposureStatusResponse:
    return AutoExposureStatusResponse(
        device_id=active.device_id, connection_id=active.connection_id, **active.auto_exposure.snapshot().model_dump(),
    )


def auto_exposure_status(device_id: str, connection_id: str) -> AutoExposureStatusResponse:
    with _sdk_lock:
        active = _confirmed_camera(device_id, connection_id)
        with _node_lock:
            return _auto_exposure_status(active)


def set_auto_exposure(request: AutoExposureRequest) -> AutoExposureStatusResponse:
    with _sdk_lock:
        active = _confirmed_camera(request.device_id, request.connection_id)
        with _node_lock:
            auto = active.auto_exposure
            enabled = auto.enabled if request.enabled is None else request.enabled
            target = auto.target_gray if request.target_gray is None else request.target_gray
            if request.enabled is True:
                sdk = _get_sdk()
                if _read_auto_exposure(active.camera, sdk) is not False:
                    raise ValueError("Camera ExposureAuto must be Off before enabling app Auto Exposure.")
                pixel_format = sdk.MVCC_ENUMVALUE()
                _check(active.camera.MV_CC_GetEnumValue("PixelFormat", pixel_format), "Read PixelFormat")
                if pixel_format.nCurValue != sdk.PixelType_Gvsp_Mono8:
                    raise ValueError("App Auto Exposure requires Mono8.")
                node = _read_parameter(active.camera, sdk, "ExposureTime")
                if not node or not node.writable or max(node.min, MIN_EXPOSURE_US) >= min(node.max, MAX_EXPOSURE_US):
                    raise ValueError("ExposureTime is unavailable or locked for app Auto Exposure.")
            if auto.enabled != enabled or auto.target_gray != target or (
                request.enabled is False and auto.status != "off"
            ):
                active.auto_exposure = AutoExposure(
                    enabled=enabled, target_gray=target, status="waiting" if enabled else "off",
                )
            return _auto_exposure_status(active)


def _submit_auto_exposure_sample(active: _OpenCamera, worker: _AutoExposureWorker, frame: Frame) -> None:
    """Queue every Nth frame while keeping camera acquisition non-blocking."""
    if not _node_lock.acquire(blocking=False):
        return
    try:
        auto = active.auto_exposure
        if not auto.enabled:
            return
        auto.frames += 1
        if auto.frames % SAMPLE_FRAME_INTERVAL:
            return
    finally:
        _node_lock.release()
    worker.submit((auto, frame))


def _adjust_auto_exposure(active: _OpenCamera, sdk, frame: Frame, expected_auto: AutoExposure | None = None) -> None:
    auto = expected_auto
    if auto is None:
        with _node_lock:
            auto = active.auto_exposure
            if not auto.enabled:
                return
    mean = sum(frame.pixels) / len(frame.pixels) if frame.pixel_format == "mono8" else None
    with _node_lock:
        if auto is not active.auto_exposure or not auto.enabled:
            return
        auto.mean_gray = mean
        if mean is None:
            auto.enabled = False
            auto.status = "unsupported_format"
            return
        try:
            if _read_auto_exposure(active.camera, sdk) is not False:
                raise RuntimeError("Camera ExposureAuto is not confirmed Off")
            node = _read_parameter(active.camera, sdk, "ExposureTime")
            if not node or not node.writable:
                raise RuntimeError("ExposureTime is unavailable or locked")
            auto.exposure_us = node.value
            minimum, maximum = max(node.min, MIN_EXPOSURE_US), min(node.max, MAX_EXPOSURE_US)
            if minimum >= maximum:
                raise RuntimeError("ExposureTime has no adjustable range")
            requested, auto.status = auto.next_exposure(mean, node.value, minimum, maximum)
            if auto.status != "adjusting":
                return
            requested = ctypes.c_float(requested).value
            write = (node.value, requested)
            if requested == node.value or write == auto.unchanged_write:
                auto.status = "unchanged"
                return
            _check(active.camera.MV_CC_SetFloatValue("ExposureTime", requested), "Set ExposureTime")
            confirmed = _read_float(active.camera, sdk, "ExposureTime")
            if confirmed is None:
                raise RuntimeError("Could not confirm ExposureTime")
            auto.exposure_us = confirmed
            auto.unchanged_write = write if confirmed == node.value else None
            if auto.unchanged_write:
                auto.status = "unchanged"
        except (OSError, RuntimeError) as exc:
            logger.warning("App Auto Exposure stopped (%s).", exc)
            auto.enabled = False
            auto.status = "error"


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
        with _node_lock:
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


def _start_stream_locked(active: _OpenCamera) -> None:
    global _grabbing, _stream
    if current_stream() is not None:
        return
    camera = active.camera
    _stop_grabbing_locked(active)
    sdk = _get_sdk()
    _check(camera.MV_CC_SetGrabStrategy(sdk.MV_GrabStrategy_LatestImagesOnly), "MV_CC_SetGrabStrategy")
    metrics = _CameraMetrics()
    auto_worker = _AutoExposureWorker(
        lambda sample: _adjust_auto_exposure(active, sdk, sample[1], sample[0]),
    )

    def read_frame(ready: Event) -> Frame | None:
        frame = _read_latest(camera, sdk, metrics, ready)
        if frame is not None:
            _submit_auto_exposure_sample(active, auto_worker, frame)
        return frame

    session = StreamRuntime(active.device_id, read_frame)
    active.auto_exposure_worker = auto_worker
    active.use_stream_packet_size()
    try:
        auto_worker.start()
        _check(camera.MV_CC_StartGrabbing(), "MV_CC_StartGrabbing")
        _grabbing = True
        session.start()
    except Exception as exc:
        try:
            session.stop()
            _stop_grabbing_locked(active)
        except Exception as cleanup_error:
            raise RuntimeError(f"{exc}; {cleanup_error}") from exc
        raise
    _stream = session


def set_streaming(device_id: str, enabled: bool) -> CameraConnectionStatus:
    with _sdk_lock:
        active = _live_camera()
        if active is None or active.device_id != device_id:
            raise ValueError("The requested camera is not connected")
        if not enabled:
            _stop_grabbing_locked(active)
        else:
            _start_stream_locked(active)
        return active.status()


def grab_single_frame(
    device_id: str,
    connection_id: str,
    *,
    timeout_seconds: float = SINGLE_FRAME_TIMEOUT_SECONDS,
) -> Frame:
    """Acquire one raw frame from an idle connected camera without starting a stream session."""
    global _grabbing
    with _sdk_lock:
        active = _confirmed_camera(device_id, connection_id)
        stream = current_stream()
        if stream is not None and stream.device_id == device_id:
            latest = stream.latest_frame()
            if latest is not None:
                return latest
            raise TimeoutError("Waiting for the first camera frame.")
        _stop_grabbing_locked(active)
        sdk = _get_sdk()
        _check(active.camera.MV_CC_SetGrabStrategy(sdk.MV_GrabStrategy_LatestImagesOnly), "MV_CC_SetGrabStrategy")
        active.use_stream_packet_size()
        metrics = _CameraMetrics()
        deadline = time.monotonic() + max(0.2, timeout_seconds)
        primary_error: BaseException | None = None
        try:
            _check(active.camera.MV_CC_StartGrabbing(), "MV_CC_StartGrabbing")
            _grabbing = True
            while time.monotonic() < deadline:
                frame = _read_latest(active.camera, sdk, metrics)
                if frame is not None:
                    return frame
            raise TimeoutError("Timed out waiting for a camera frame.")
        except BaseException as exc:
            primary_error = exc
            raise
        finally:
            try:
                _stop_grabbing_locked(active)
            except Exception as cleanup_error:
                if not active.camera.MV_CC_IsDeviceConnected():
                    _grabbing = False
                if primary_error is not None:
                    logger.warning("Single-frame grab cleanup failed after error (%s).", cleanup_error)
                else:
                    raise


def save_user_set(request: UserSetSaveRequest) -> UserSetSaveResponse:
    """Apply saves the current camera configuration once, then resumes the same session."""
    with _sdk_lock:
        active = _confirmed_camera(request.device_id, request.connection_id)
        camera = active.camera
        if request.streaming != (current_stream() is not None) or request.streaming != _grabbing:
            raise ValueError("Camera acquisition state changed. Check the stream and confirm again.")
        # The same camera can reappear via GenTL, which skips direct GigE recovery.
        if active.has_pending_packet_recovery():
            raise RuntimeError("GigE packet recovery requires a direct connection")
        # Hold the same SDK lock through validation and save so another tab cannot edit in between.
        with _node_lock:
            quality = _read_image_quality(active, _get_sdk())
        for name, expected in request.expected_image_quality:
            node = getattr(quality, name)
            if name == "exposure_us" and (
                quality.auto_exposure or (request.streaming and quality.app_auto_exposure.enabled)
            ):
                continue  # Auto exposure varies between frames.
            if (node.value if node else None) != expected:
                raise ValueError("Image Quality changed. Review the new settings and confirm again.")
        try:
            _stop_grabbing_locked(active)
            _check(camera.MV_CC_SetEnumValueByString("UserSetSelector", "UserSet1"), "Select UserSet1")
            _check(camera.MV_CC_SetCommandValue("UserSetSave"), "UserSetSave")
            try:
                _check(camera.MV_CC_SetEnumValueByString("UserSetDefault", "UserSet1"), "Set UserSetDefault")
                startup_set = True
            except (OSError, RuntimeError) as exc:
                logger.warning("UserSet1 saved, but startup selection was not confirmed (%s).", exc)
                startup_set = False
        finally:
            if request.streaming and not _grabbing:
                try:
                    _start_stream_locked(active)
                except (OSError, RuntimeError) as exc:
                    logger.warning("Could not resume acquisition after Apply (%s).", exc)
        return UserSetSaveResponse(**active.status().model_dump(), startup_set=startup_set)


def reboot_device(device_id: str, connection_id: str) -> None:
    """Stop acquisition before resetting the camera that the operator confirmed."""
    global _active_camera, _pending_destroy
    with _sdk_lock:
        active = _confirmed_camera(device_id, connection_id)
        camera = active.camera
        _stop_grabbing_locked(active)
        _check(camera.MV_CC_SetCommandValue("DeviceReset"), "DeviceReset")
        _active_camera = None
        _pending_destroy = active
        try:
            _check(camera.MV_CC_CloseDevice(), "MV_CC_CloseDevice")
        except Exception as exc:
            # An accepted reset can drop the link before CloseDevice returns.
            logger.warning("DeviceReset accepted, camera close reported an error (%s).", exc)
        try:
            _destroy_pending_handle()
        except MvsCleanupError as exc:
            raise RebootCleanupError(f"DeviceReset accepted, {exc}") from exc


def disconnect_device(device_id: str) -> None:
    """Release only the requested camera, keeping MVS and the scan cache ready."""
    global _active_camera
    with _sdk_lock:
        if _active_camera is None:
            return
        if device_id != _active_camera.device_id:
            raise ValueError("Another camera is connected")
        try:
            _release(_active_camera, opened=True)
        finally:
            _active_camera = None


def close_sdk() -> None:
    global _sdk, _active_camera, _pending_destroy
    with _sdk_lock:
        errors = []
        try:
            if _active_camera is not None:
                try:
                    _release(_active_camera, opened=True)
                except Exception as exc:
                    errors.append(exc)
                finally:
                    _active_camera = None
            try:
                _destroy_pending_handle()
            except MvsCleanupError as exc:
                errors.append(exc)
        finally:
            _device_info_by_id.clear()
            if _sdk is not None:
                try:
                    _check(_sdk.MvCamera.MV_CC_Finalize(), "MV_CC_Finalize")
                except Exception as exc:
                    errors.append(exc)
                _sdk = None
                _pending_destroy = None
        if errors:
            details = "; ".join(str(error) for error in errors)
            raise RuntimeError(f"MVS shutdown failed: {details}")
