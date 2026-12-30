"""Request and response schemas for the detection feature."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..cameras.schemas import ConnectionId, DeviceId

DetectorState = Literal["idle", "running", "error"]


class RoiRect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: int = Field(ge=0, le=65535)
    y: int = Field(ge=0, le=65535)
    width: int = Field(ge=8, le=65535)
    height: int = Field(ge=8, le=65535)

    def as_tuple(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.width, self.height)


class DetectionSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: DeviceId
    connection_id: ConnectionId


class StartDetectionRequest(DetectionSessionRequest):
    roi: RoiRect | None = None


class StopDetectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: DeviceId | None = None
    connection_id: ConnectionId | None = None


class DetectionStatusResponse(BaseModel):
    state: DetectorState = "idle"
    running: bool = False
    device_id: str | None = None
    connection_id: str | None = None
    stream_epoch: int | None = None
    run_id: str | None = None
    roi: RoiRect | None = None
    input_fps: float = 0.0
    processing_fps: float = 0.0
    processed_frames: int = 0
    skipped_frames: int = 0
    last_elapsed_ms: float = 0.0
    frame_index: int | None = None
    error: str | None = None
