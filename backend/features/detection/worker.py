"""Frame conversion and inspection response builders shared by detection use cases."""

from __future__ import annotations

import cv2
import numpy as np

from ..cameras.stream_runtime import Frame
from .core.detection_engine import ProcessingResult
from .core.runtime import Configuration
from .errors import DetectionParameterError
from .schemas import InspectionResultResponse, RoiRect, SpotDefect


def frame_to_image(frame: Frame) -> np.ndarray:
    """Convert a StreamRuntime Frame into a 2D grayscale or 3D BGR uint8 ndarray."""
    channels = 1 if frame.pixel_format == "mono8" else 3
    expected = frame.width * frame.height * channels
    if len(frame.pixels) != expected:
        raise DetectionParameterError(
            f"Frame byte length ({len(frame.pixels)}) does not match {frame.width}x{frame.height} {frame.pixel_format}."
        )
    if frame.pixel_format == "mono8":
        return np.frombuffer(frame.pixels, dtype=np.uint8).reshape((frame.height, frame.width))
    array = np.frombuffer(frame.pixels, dtype=np.uint8).reshape((frame.height, frame.width, 3))
    if frame.pixel_format == "rgb8":
        return cv2.cvtColor(array, cv2.COLOR_RGB2BGR)
    if frame.pixel_format == "bgr8":
        return array
    raise DetectionParameterError(f"Unsupported pixel format for detection: {frame.pixel_format}")

def resolve_roi(width: int, height: int, roi: RoiRect | None) -> tuple[int, int, int, int]:
    """Return validated ROI tuple. Explicit invalid ROI is rejected rather than falling back."""
    if roi is None:
        if width < 8 or height < 8:
            raise DetectionParameterError("Camera frame is smaller than the minimum 8x8 inspection region.")
        return (0, 0, width, height)
    left, top, roi_w, roi_h = roi.as_tuple()
    if left < 0 or top < 0 or roi_w < 8 or roi_h < 8 or left + roi_w > width or top + roi_h > height:
        raise DetectionParameterError(
            f"ROI ({left}, {top}, {roi_w}x{roi_h}) is outside the {width}x{height} camera frame."
        )
    return (left, top, roi_w, roi_h)

def build_result_response(
    *,
    result_id: str,
    run_id: str,
    mode: str,
    device_id: str,
    connection_id: str,
    stream_epoch: int,
    frame: Frame,
    roi_tuple: tuple[int, int, int, int],
    config: Configuration,
    processed: ProcessingResult,
    stage_keys: list[str],
) -> InspectionResultResponse:
    defects = [
        SpotDefect(
            id=index,
            bbox=tuple(int(v) for v in item["bbox"]),
            centroid=(round(float(item["centroid"][0]), 2), round(float(item["centroid"][1]), 2)),
            area_px=round(float(item["area_px"]), 2),
            score=round(float(item["score"]), 3),
            confidence=round(float(item["confidence"]), 3),
            track_id=int(item.get("track_id", 0)),
        )
        for index, item in enumerate(processed.defects, start=1)
    ]
    stage_urls = {
        key: f"/api/detection/results/{result_id}/artifacts/{key}"
        for key in stage_keys
    }
    return InspectionResultResponse(
        result_id=result_id,
        run_id=run_id,
        mode="live" if mode == "live" else "single",
        device_id=device_id,
        connection_id=connection_id,
        stream_epoch=stream_epoch,
        frame_index=frame.frame_index,
        captured_at_unix_ms=frame.captured_at_unix_ms,
        width=frame.width,
        height=frame.height,
        pixel_format=frame.pixel_format,
        roi=RoiRect(x=roi_tuple[0], y=roi_tuple[1], width=roi_tuple[2], height=roi_tuple[3]),
        config_version=config.version,
        inspection_state=str(processed.metrics.get("inspection_state", "UNKNOWN")),
        paper_state=str(processed.metrics.get("paper_state", "UNKNOWN")),
        inspection_valid=bool(processed.metrics.get("inspection_valid", False)),
        defects=defects,
        metrics=processed.metrics,
        elapsed_ms=round(float(processed.elapsed_ms), 2),
        stage_urls=stage_urls,
    )
