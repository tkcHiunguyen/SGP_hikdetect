from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, Field, with_config

DeviceId = Annotated[str, Field(pattern=r"\S", max_length=128)]
ConnectionId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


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


class ImageQualityResponse(BaseModel):
    device_id: DeviceId
    connection_id: ConnectionId
    exposure_us: CameraParameter | None
    gain_db: CameraParameter | None
    frame_rate: CameraParameter | None
    auto_exposure: bool | None


class ImageQualityUpdateRequest(DeviceRequest):
    connection_id: ConnectionId
    parameter: Literal["exposure_us", "gain_db", "frame_rate"]
    value: float = Field(strict=True, allow_inf_nan=False)


class UserSetSaveResponse(CameraConnectionStatus):
    user_set: Literal["UserSet1"] = "UserSet1"
    startup_set: bool
