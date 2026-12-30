"""Stage PNG rendering and bounded in-memory LRU cache for detection artifacts."""

from __future__ import annotations

from collections import OrderedDict
import threading

import cv2
import numpy as np

from .core.detection_engine import ProcessingResult

STAGE_KEYS = ("result", "paper_break", "spot_gradient", "spot_mask")
MAX_CACHED_RESULTS = 12
PNG_PARAMS = [cv2.IMWRITE_PNG_COMPRESSION, 1]


def _encode_png(image: np.ndarray) -> bytes:
    ok, encoded = cv2.imencode(".png", image, PNG_PARAMS)
    if not ok:
        raise RuntimeError("Could not encode detection stage PNG")
    return encoded.tobytes()


def _resize_max_side(image: np.ndarray, max_side: int | None) -> np.ndarray:
    if max_side is None or max(image.shape[:2]) <= max_side:
        return image
    height, width = image.shape[:2]
    scale = max_side / max(height, width)
    return cv2.resize(
        image,
        (max(1, round(width * scale)), max(1, round(height * scale))),
        interpolation=cv2.INTER_AREA,
    )


def render_stage_pngs(
    result: ProcessingResult,
    roi: tuple[int, int, int, int] | None,
    *,
    include_original: bool = True,
    original_max_side: int | None = None,
) -> dict[str, bytes]:
    """Render operator-facing stage PNGs matching Qt's 4 pipeline stage cards."""
    rendered: dict[str, bytes] = {}
    if include_original:
        rendered["result"] = _encode_png(_resize_max_side(result.image, original_max_side))

    stage_map = dict(result.spot_stages)
    if result.paper_mask is not None:
        # White = pixels inside brightness band; black = outside band (matches Qt PipelineStageBar).
        rendered["paper_break"] = _encode_png(cv2.bitwise_not(result.paper_mask))
    elif stage_map.get("paper_break") is not None:
        rendered["paper_break"] = _encode_png(_resize_max_side(stage_map["paper_break"], original_max_side))

    gradient_map = stage_map.get("spot_gradient")
    if gradient_map is not None:
        high = float(result.metrics.get("gradient_high_threshold") or 0.0)
        scale_max = high if high > 1e-3 else float(np.max(gradient_map)) or 1.0
        normalized = np.clip(gradient_map.astype(np.float32) / scale_max, 0.0, 1.0)
        colored = cv2.applyColorMap((normalized * 255.0).astype(np.uint8), cv2.COLORMAP_TURBO)
        rendered["spot_gradient"] = _encode_png(colored)

    if result.spot_mask is not None and roi is not None:
        left, top, width, height = roi
        patch = result.image[top : top + height, left : left + width]
        bgr = cv2.cvtColor(patch, cv2.COLOR_GRAY2BGR) if patch.ndim == 2 else patch.copy()
        if bgr.shape[:2] == result.spot_mask.shape[:2]:
            mask_bool = result.spot_mask > 0
            if np.any(mask_bool):
                overlay = bgr.copy()
                overlay[mask_bool] = (30, 30, 235)
                bgr = cv2.addWeighted(overlay, 0.55, bgr, 0.45, 0.0)
        rendered["spot_mask"] = _encode_png(bgr)
    elif stage_map.get("spot_mask") is not None:
        rendered["spot_mask"] = _encode_png(_resize_max_side(stage_map["spot_mask"], original_max_side))

    return rendered


class ArtifactCache:
    """Thread-safe bounded LRU cache for inspection stage PNG bytes."""

    def __init__(self, max_entries: int = MAX_CACHED_RESULTS):
        self._max_entries = max(1, int(max_entries))
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, dict[str, bytes]] = OrderedDict()

    def put(self, result_id: str, stages: dict[str, bytes]) -> list[str]:
        if not stages:
            return []
        with self._lock:
            self._entries[result_id] = dict(stages)
            self._entries.move_to_end(result_id)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)
            return list(stages.keys())

    def get(self, result_id: str, stage: str) -> bytes | None:
        with self._lock:
            stages = self._entries.get(result_id)
            if stages is None:
                return None
            self._entries.move_to_end(result_id)
            return stages.get(stage)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
