from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator, with_config

DeviceId = Annotated[str, Field(pattern=r"\S", max_length=128)]
ConnectionId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
RecordingId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
GrayTarget = Annotated[int, Field(strict=True, ge=0, le=255)]
AutoExposureState = Literal["off", "waiting", "adjusting", "stable", "limit", "unchanged", "unsupported_format", "error"]
RecordingState = Literal["idle", "recording", "ready", "error"]


@dataclass(frozen=True)
class CameraSummary:
    device_id: str | None
    model: str
    serial: str
    ip: str | None
    transport: str
    device_user: str | None
    mac_address: str | None
    subnet_mask: str | None
    gateway: str | None
    manufacturer: str | None
    version: str | None
    occupy_user: str | None


@with_config(extra="forbid")
@dataclass(frozen=True)
class ConnectDeviceRequest(CameraSummary):
    device_id: DeviceId


class DeviceRequest(BaseModel, extra="forbid"):
    device_id: DeviceId


class RebootDeviceRequest(DeviceRequest):
    connection_id: ConnectionId


class ImageQualityExpectation(BaseModel, strict=True, allow_inf_nan=False, extra="forbid"):
    exposure_us: float | None
    gain_db: float | None
    frame_rate: float | None


class UserSetSaveRequest(DeviceRequest):
    connection_id: ConnectionId
    streaming: bool = Field(strict=True)
    expected_image_quality: ImageQualityExpectation


class CameraConnectionStatus(BaseModel):
    connected: bool
    device_id: str | None
    connection_id: ConnectionId | None = None
    streaming: bool = False


class ConnectDeviceResponse(CameraConnectionStatus):
    device_id: str
    message: str


class CameraParameter(BaseModel, allow_inf_nan=False):
    value: float
    min: float
    max: float
    step: float | None = None  # MVCC_FLOATVALUE does not report an increment.
    writable: bool


class AppAutoExposureStatus(BaseModel):
    enabled: bool
    target_gray: GrayTarget
    mean_gray: float | None = Field(ge=0, le=255)
    exposure_us: float | None = Field(ge=0)
    status: AutoExposureState


class AutoExposureStatusResponse(AppAutoExposureStatus):
    device_id: DeviceId
    connection_id: ConnectionId


class AutoExposureRequest(DeviceRequest):
    connection_id: ConnectionId
    enabled: bool | None = Field(default=None, strict=True)
    target_gray: GrayTarget | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> "AutoExposureRequest":
        changes = self.model_fields_set & {"enabled", "target_gray"}
        if not changes or any(getattr(self, name) is None for name in changes):
            raise ValueError("Supply enabled, target_gray, or both with non-null values.")
        return self


class ImageQualityResponse(BaseModel):
    device_id: DeviceId
    connection_id: ConnectionId
    exposure_us: CameraParameter | None
    gain_db: CameraParameter | None
    frame_rate: CameraParameter | None
    auto_exposure: bool | None
    app_auto_exposure: AppAutoExposureStatus


class ImageQualityUpdateRequest(DeviceRequest):
    connection_id: ConnectionId
    parameter: Literal["exposure_us", "gain_db", "frame_rate"]
    value: float = Field(strict=True, allow_inf_nan=False)


class UserSetSaveResponse(CameraConnectionStatus):
    user_set: Literal["UserSet1"] = "UserSet1"
    startup_set: bool


class RecordingRequest(DeviceRequest):
    connection_id: ConnectionId


class RecordingStatusResponse(BaseModel):
    device_id: DeviceId | None = None
    connection_id: ConnectionId | None = None
    state: RecordingState = "idle"
    recording: bool = False
    recording_id: RecordingId | None = None
    filename: str | None = None
    started_at_unix_ms: int | None = Field(default=None, ge=0)
    size_bytes: int | None = Field(default=None, ge=0)
    encoded_frames: int = Field(default=0, ge=0)
    dropped_frames: int = Field(default=0, ge=0)
    duration_seconds: float = Field(default=0.0, ge=0)
    error: str | None = None


class DiscardRecordingResponse(BaseModel):
    discarded: bool
    recording_id: RecordingId


class CameraRoiRect(BaseModel, extra="forbid"):
    x: int = Field(strict=True, ge=0, le=65535)
    y: int = Field(strict=True, ge=0, le=65535)
    width: int = Field(strict=True, ge=8, le=65535)
    height: int = Field(strict=True, ge=8, le=65535)


class CameraRoiResponse(BaseModel):
    device_id: DeviceId
    connection_id: ConnectionId
    enabled: bool = False
    rect: CameraRoiRect | None = None
    frame_width: int | None = Field(default=None, ge=1)
    frame_height: int | None = Field(default=None, ge=1)


class CameraRoiUpdateRequest(DeviceRequest):
    connection_id: ConnectionId
    enabled: bool = Field(strict=True)
    rect: CameraRoiRect
    frame_width: int = Field(strict=True, ge=8, le=65535)
    frame_height: int = Field(strict=True, ge=8, le=65535)

    @model_validator(mode="after")
    def validate_bounds(self) -> "CameraRoiUpdateRequest":
        if self.rect.x + self.rect.width > self.frame_width or self.rect.y + self.rect.height > self.frame_height:
            raise ValueError("ROI rectangle must fit within the frame dimensions.")
        return self
