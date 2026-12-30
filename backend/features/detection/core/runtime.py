"""Paper gate and detector configuration runtime without ROS or Qt dependencies."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import threading
from typing import Any

import numpy as np

from .detection_engine import DetectEngine, ProcessingResult
from .settings import DetectionSettings, read_background_reference


@dataclass(frozen=True)
class CapturedFrame:
    image: np.ndarray
    camera_id: str
    stream_epoch: int
    frame_index: int
    source: str
    captured_at_unix_ms: int
    looped: bool = False
    skipped_frames: int = 0
    inspection_roi: tuple[int, int, int, int] | None = None


@dataclass(frozen=True)
class Configuration:
    settings: DetectionSettings
    min_area: int = 20
    max_area: int = 15000
    version: int = 1
    max_spots_per_frame: int = 10

    def values(self) -> dict[str, Any]:
        return dict(
            self.settings.to_dict(),
            min_area=self.min_area,
            max_area=self.max_area,
            max_spots_per_frame=self.max_spots_per_frame,
        )


def validated_values(values: dict[str, Any]) -> tuple[DetectionSettings, int, int, int]:
    settings = DetectionSettings().updated(values)
    low, high = values.get("min_area", 20), values.get("max_area", 15000)
    if (
        type(low) is not int
        or type(high) is not int
        or not 1 <= low <= 2147483647
        or not (high == 0 or low <= high <= 2147483647)
    ):
        raise ValueError("min_area/max_area must be integers with 1 <= min <= max <= 2147483647, or max = 0 (unlimited)")
    limit = values.get("max_spots_per_frame", 10)
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise ValueError("max_spots_per_frame must be an integer in 1..10000")
    return settings, low, high, limit


class InspectionRuntime:
    def __init__(self, values: dict[str, Any] | None = None, settings_path: Path | str | None = None):
        self.engine = DetectEngine()
        self.settings_path = Path(settings_path) if settings_path else None
        settings, low, high, limit = validated_values(values or {})
        self.configuration = Configuration(settings, low, high, max_spots_per_frame=limit)
        self._configuration_lock = threading.RLock()

    def load(self) -> None:
        if self.settings_path is not None and self.settings_path.exists():
            values = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if not isinstance(values, dict):
                raise ValueError("Detection preset must be a JSON object")
            if "spot_min_gray_difference" not in values:
                values.update(min_area=20, max_area=15000)
            self.configure(values)

    def configure(self, changes: dict[str, Any], *, persist: bool = False) -> Configuration:
        with self._configuration_lock:
            current = self.configuration
            values = dict(current.values(), **changes)
            settings, low, high, limit = validated_values(values)
            changed = values != current.values()
            updated = Configuration(settings, low, high, current.version + int(changed), limit)
            if persist:
                if self.settings_path is None:
                    raise ValueError("settings_path is required to persist a preset")
                self.settings_path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.settings_path.with_suffix(self.settings_path.suffix + ".tmp")
                temporary.write_text(json.dumps(updated.values(), indent=2), encoding="utf-8")
                temporary.replace(self.settings_path)
            self.configuration = updated
            return updated

    def reset_live(self) -> None:
        self.engine = DetectEngine()

    def process(
        self,
        frame: CapturedFrame,
        configuration: Configuration | None = None,
        *,
        live: bool = True,
    ) -> ProcessingResult:
        if not frame.camera_id or frame.stream_epoch <= 0 or frame.frame_index < 0:
            raise ValueError("Acquisition camera_id, nonzero stream_epoch and frame_index are required")
        config = configuration or self.configuration
        settings = config.settings
        reference = read_background_reference(settings.background_reference) if settings.use_background_reference else None
        context = (
            frame.camera_id,
            frame.source,
            frame.stream_epoch,
            frame.inspection_roi,
            settings.background_reference,
            settings.use_background_reference,
        )
        engine = self.engine if live else DetectEngine()
        return engine.process(
            frame.image,
            roi=frame.inspection_roi,
            reference=reference,
            context=context,
            frame_index=frame.frame_index,
            settings=settings,
            min_area=config.min_area,
            max_area=config.max_area,
            max_spots=config.max_spots_per_frame,
            live=live,
            looped=frame.looped,
        )
