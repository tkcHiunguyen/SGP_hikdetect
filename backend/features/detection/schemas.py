"""Request and response schemas for the detection feature."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..cameras.schemas import ConnectionId, DeviceId
from .core.paper_break import PaperCheckSettings, PaperState

DetectorState = Literal["idle", "running", "error"]
PaperImageKind = Literal["context", "preview"]
SnapshotId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


class RoiRect(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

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


class PaperCheckConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    paper_check_enabled: bool = True
    paper_resize_scale: float = Field(default=0.1, ge=0.01, le=1.0, allow_inf_nan=False)
    paper_confirm_frames: int = Field(default=2, ge=1, le=1000)
    paper_release_frames: int = Field(default=3, ge=1, le=1000)
    paper_brightness_tolerance: float = Field(default=18.0, ge=0.0, le=255.0, allow_inf_nan=False)
    paper_accept_ratio: float = Field(default=0.90, ge=0.01, le=1.0, allow_inf_nan=False)
    paper_flatten_enabled: bool = False

    def to_settings(self) -> PaperCheckSettings:
        return PaperCheckSettings(
            paper_check_enabled=self.paper_check_enabled,
            paper_resize_scale=float(self.paper_resize_scale),
            paper_confirm_frames=int(self.paper_confirm_frames),
            paper_release_frames=int(self.paper_release_frames),
            paper_brightness_tolerance=float(self.paper_brightness_tolerance),
            paper_accept_ratio=float(self.paper_accept_ratio),
            paper_flatten_enabled=self.paper_flatten_enabled,
        )


class PaperCheckConfigUpdate(BaseModel):
    """Full PUT payload requiring every Paper Check field so partial writes cannot reset saved values."""

    model_config = ConfigDict(extra="forbid", strict=True)

    paper_check_enabled: bool
    paper_resize_scale: float = Field(ge=0.01, le=1.0, allow_inf_nan=False)
    paper_confirm_frames: int = Field(ge=1, le=1000)
    paper_release_frames: int = Field(ge=1, le=1000)
    paper_brightness_tolerance: float = Field(ge=0.0, le=255.0, allow_inf_nan=False)
    paper_accept_ratio: float = Field(ge=0.01, le=1.0, allow_inf_nan=False)
    paper_flatten_enabled: bool

    def to_config(self) -> PaperCheckConfig:
        return PaperCheckConfig(**self.model_dump())

    def to_settings(self) -> PaperCheckSettings:
        return self.to_config().to_settings()


class DetectionConfigUpdateRequest(DetectionSessionRequest):
    paper_check: PaperCheckConfigUpdate


class DetectionConfigResponse(BaseModel):
    device_id: str
    connection_id: str
    paper_check: PaperCheckConfig = Field(default_factory=PaperCheckConfig)
    version: int = 0


class PaperSnapshotRequest(DetectionSessionRequest):
    model_config = ConfigDict(extra="forbid", strict=True)

    fresh: bool = False


class PaperSnapshotResponse(BaseModel):
    snapshot_id: SnapshotId
    device_id: str
    connection_id: str
    width: int
    height: int
    frame_index: int
    captured_at_unix_ms: int
    image_url: str


class PaperReferenceApplyRequest(DetectionSessionRequest):
    snapshot_id: SnapshotId
    crop: RoiRect


class PaperReferenceData(BaseModel):
    source_width: int
    source_height: int
    frame_index: int
    captured_at_unix_ms: int
    crop: RoiRect
    level: float
    sigma: float
    preview_url: str
    context_url: str
    version: int


class PaperReferenceResponse(BaseModel):
    device_id: str
    connection_id: str
    sample: PaperReferenceData | None = None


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
    paper_state: PaperState | None = None
    paper_accepted_ratio: float | None = None
    paper_accept_ratio: float | None = None
    paper_brightness_range: tuple[float, float] | None = None
    paper_confirm_frames: int | None = None
    paper_release_frames: int | None = None
    paper_flatten_applied: bool | None = None
    paper_allow_downstream: bool | None = None
    paper_candidate: bool | None = None
    paper_resize_shape: tuple[int, int] | None = None
    error: str | None = None
