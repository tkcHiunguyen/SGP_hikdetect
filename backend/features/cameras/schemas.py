from dataclasses import dataclass
from typing import Annotated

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


class CameraConnectionStatus(BaseModel):
    connected: bool
    device_id: str | None
    connection_id: ConnectionId | None = None
    streaming: bool = False


class ConnectDeviceResponse(CameraConnectionStatus):
    device_id: str
    message: str
