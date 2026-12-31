"""Request and response schemas for tracked client devices."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

ClientUid = Annotated[
    str,
    Field(pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"),
]
ClientType = Literal["web", "desktop"]


class ClientRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_uid: ClientUid
    client_type: ClientType = "web"
    label: str | None = Field(default=None, max_length=100)
    os_name: str | None = Field(default=None, max_length=64)
    browser_name: str | None = Field(default=None, max_length=64)
    screen_resolution: str | None = Field(default=None, pattern=r"^\d{2,5}x\d{2,5}$", max_length=32)
    device_pixel_ratio: float | None = Field(default=None, gt=0, le=16, allow_inf_nan=False)
    timezone: str | None = Field(default=None, max_length=64)


class ClientDeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_uid: str
    label: str | None = None
    client_type: ClientType
    os_name: str | None = None
    browser_name: str | None = None
    screen_resolution: str | None = None
    device_pixel_ratio: float | None = None
    timezone: str | None = None
    user_agent: str | None = None
    last_ip: str | None = None
    is_active: bool
    first_seen_at: datetime
    last_seen_at: datetime
