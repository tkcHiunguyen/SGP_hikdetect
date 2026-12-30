"""Request and response schemas for the detection feature."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..cameras.schemas import ConnectionId, DeviceId

ResultId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
StageKey = Literal["result", "paper_break", "spot_gradient", "spot_mask"]
RunMode = Literal["single", "live"]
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


class InspectRequest(DetectionSessionRequest):
    roi: RoiRect | None = None


class BackgroundSampleRequest(DetectionSessionRequest):
    roi: RoiRect | None = None
    apply_immediately: bool = True
    persist: bool = True


class DetectionConfigurationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    settings: dict[str, Any]
    persist: bool = True


class BackgroundSampleSummary(BaseModel):
    camera_id: str
    source_width: int
    source_height: int
    frame_index: int
    crop: list[int]
    level: float
    sigma: float
    preview_png: str
    has_context_png: bool = False


class DetectionConfigurationResponse(BaseModel):
    version: int = 1
    persisted: bool = False
    settings: dict[str, Any]
    background_sample: BackgroundSampleSummary | None = None


class SpotDefect(BaseModel):
    id: int = Field(ge=1)
    bbox: tuple[int, int, int, int]
    centroid: tuple[float, float]
    area_px: float = Field(ge=0.0)
    score: float
    confidence: float
    track_id: int = 0


class InspectionResultResponse(BaseModel):
    result_id: str
    run_id: str
    mode: RunMode
    device_id: str
    connection_id: str
    stream_epoch: int
    frame_index: int
    captured_at_unix_ms: int
    width: int
    height: int
    pixel_format: str
    roi: RoiRect | None = None
    config_version: int
    inspection_state: str
    paper_state: str
    inspection_valid: bool
    defects: list[SpotDefect] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    elapsed_ms: float = 0.0
    stage_urls: dict[str, str] = Field(default_factory=dict)
    error: str | None = None


class DetectionStatusResponse(BaseModel):
    state: DetectorState = "idle"
    running: bool = False
    device_id: str | None = None
    connection_id: str | None = None
    stream_epoch: int | None = None
    run_id: str | None = None
    roi: RoiRect | None = None
    config_version: int = 1
    has_background_reference: bool = False
    input_fps: float = 0.0
    processing_fps: float = 0.0
    processed_frames: int = 0
    skipped_frames: int = 0
    total_spots: int = 0
    last_result_id: str | None = None
    error: str | None = None
