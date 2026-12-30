"""Validated detector settings and clean background reference helpers."""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass, fields, replace
from functools import lru_cache
import json
import math
from typing import Any

import cv2
import numpy as np

BACKGROUND_REFERENCE_MAX_LENGTH = 131072
PREVIEW_MAX_SIDE = 192
CONTEXT_MAX_SIDE = 640

PAPER_SETTING_RANGES = {
    "paper_resize_scale": (0.01, 1.0),
    "paper_confirm_frames": (1, None),
    "paper_release_frames": (1, None),
    "paper_brightness_tolerance": (0.0, 255.0),
    "paper_accept_ratio": (0.01, 1.0),
}
PAPER_BOOLEAN_SETTINGS = frozenset(("paper_flatten_enabled",))
PAPER_SETTING_NAMES = (*PAPER_SETTING_RANGES, "paper_flatten_enabled")
PAPER_INTEGER_SETTINGS = frozenset(("paper_confirm_frames", "paper_release_frames"))
SPOT_INTEGER_SETTINGS = frozenset((
    "spot_bbox_merge_padding",
    "spot_guided_radius",
    "spot_close_kernel_size",
    "spot_close_iterations",
    "spot_background_gap",
    "spot_background_width",
    "spot_min_background_pixels",
))

SETTING_RANGES = {
    "spot_guided_radius": (1, 64),
    "spot_guided_eps": (0.01, 65535.0),
    "spot_blur_sigma": (0.1, 20.0),
    "spot_low_threshold_multiplier": (0.1, 100.0),
    "spot_high_threshold_multiplier": (0.1, 100.0),
    "spot_close_kernel_size": (1, 31),
    "spot_close_iterations": (0, 10),
    "spot_background_gap": (0, 128),
    "spot_background_width": (1, 256),
    "spot_min_background_pixels": (1, 65535),
    "spot_min_gray_difference": (0.1, 255.0),
    "spot_bbox_merge_padding": (0, 65535),
    "absolute_min_contrast": (0.1, 255.0),
    "relative_min_contrast": (0.001, 1.0),
    "brightness_floor": (1.0, 255.0),
    "noise_sigma_multiplier": (0.1, 10.0),
    "noise_floor": (0.01, 50.0),
    "temporal_confirm_frames": (1, 30),
    "temporal_release_frames": (1, 30),
    "max_aspect_ratio": (0.0, 65535.0),
}


@lru_cache(maxsize=16)
def read_background_reference(raw: str) -> dict[str, Any] | None:
    if not isinstance(raw, str) or len(raw) > BACKGROUND_REFERENCE_MAX_LENGTH:
        raise ValueError("Invalid clean background sample size")
    if not raw:
        return None
    try:
        sample = json.loads(raw)
        if not isinstance(sample, dict) or type(sample.get("schema")) is not int or sample["schema"] != 1:
            raise ValueError("Invalid clean background sample version")
        if not isinstance(sample.get("camera_id"), str) or not 1 <= len(sample["camera_id"]) <= 128:
            raise ValueError("A clean background sample must identify its camera")
        for key in ("source_width", "source_height"):
            if type(sample.get(key)) is not int or not 1 <= sample[key] <= 65535:
                raise ValueError("Invalid clean background source dimensions")
        if type(sample.get("frame_index")) is not int or sample["frame_index"] < 0:
            raise ValueError("Invalid clean background source frame")
        crop = sample.get("crop")
        if not isinstance(crop, list) or len(crop) != 4 or any(type(value) is not int for value in crop):
            raise ValueError("Invalid clean background crop")
        left, top, width, height = crop
        if (
            min(left, top) < 0
            or min(width, height) < 8
            or left + width > sample["source_width"]
            or top + height > sample["source_height"]
        ):
            raise ValueError("Clean background crop must be at least 8x8 pixels and inside the image")
        for key, minimum in (("level", 1.0), ("sigma", 0.0)):
            value = sample.get(key)
            if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= 255:
                raise ValueError("Invalid clean background brightness or noise")
        for key, max_side in (("preview_png", PREVIEW_MAX_SIDE), ("context_png", CONTEXT_MAX_SIDE)):
            if key == "context_png" and key not in sample:
                continue
            preview = base64.b64decode(sample[key], validate=True)
            if (
                len(preview) < 24
                or preview[:8] != b"\x89PNG\r\n\x1a\n"
                or preview[12:16] != b"IHDR"
                or not 1 <= int.from_bytes(preview[16:20], "big") <= max_side
                or not 1 <= int.from_bytes(preview[20:24], "big") <= max_side
            ):
                raise ValueError(f"Invalid clean background thumbnail: {key}")
        return sample
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Invalid clean background sample: {error}") from error


def _encode_resized_png_b64(gray: np.ndarray, max_side: int) -> str:
    height, width = gray.shape[:2]
    scale = min(1.0, max_side / max(width, height))
    if scale < 1.0:
        resized = cv2.resize(
            gray,
            (max(1, round(width * scale)), max(1, round(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
    else:
        resized = gray
    ok, encoded = cv2.imencode(".png", resized)
    if not ok:
        raise RuntimeError("Could not encode clean background thumbnail")
    return base64.b64encode(encoded.tobytes()).decode("ascii")


def capture_background_sample(
    image: np.ndarray,
    roi: tuple[int, int, int, int],
    *,
    camera_id: str,
    frame_index: int,
) -> tuple[str, dict[str, Any]]:
    """Build a schema-v1 clean paper background reference JSON from a frame and ROI."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    source_height, source_width = int(gray.shape[0]), int(gray.shape[1])
    left, top, width, height = (int(v) for v in roi)
    if min(left, top) < 0 or min(width, height) < 8 or left + width > source_width or top + height > source_height:
        raise ValueError("Clean background ROI must be at least 8x8 pixels and inside the image")
    patch = gray[top : top + height, left : left + width]
    level = float(np.median(patch))
    mad = float(np.median(np.abs(patch.astype(np.float32) - level)))
    sigma = float(min(255.0, max(0.0, 1.4826 * mad)))
    if level < 1.0:
        raise ValueError("Captured frame is too dark to serve as a clean paper background reference (mean < 1)")

    preview_png = _encode_resized_png_b64(patch, PREVIEW_MAX_SIDE)
    context_png = _encode_resized_png_b64(gray, CONTEXT_MAX_SIDE)
    sample: dict[str, Any] = {
        "schema": 1,
        "camera_id": camera_id,
        "source_width": source_width,
        "source_height": source_height,
        "frame_index": max(0, int(frame_index)),
        "crop": [left, top, width, height],
        "level": round(level, 3),
        "sigma": round(sigma, 3),
        "preview_png": preview_png,
        "context_png": context_png,
    }
    raw = json.dumps(sample, separators=(",", ":"))
    if len(raw) > BACKGROUND_REFERENCE_MAX_LENGTH:
        sample["context_png"] = _encode_resized_png_b64(gray, 320)
        raw = json.dumps(sample, separators=(",", ":"))
    if len(raw) > BACKGROUND_REFERENCE_MAX_LENGTH:
        sample.pop("context_png", None)
        raw = json.dumps(sample, separators=(",", ":"))
    validated = read_background_reference(raw)
    assert validated is not None
    return raw, validated


@dataclass(frozen=True)
class DetectionSettings:
    detection_mode: str = "hybrid"
    absolute_min_contrast: float = 2.0
    relative_min_contrast: float = 0.05
    brightness_floor: float = 25.0
    noise_sigma_multiplier: float = 2.0
    noise_floor: float = 0.5
    temporal_confirm_frames: int = 1
    temporal_release_frames: int = 3
    use_background_reference: bool = False
    background_reference: str = ""
    max_aspect_ratio: float = 8.0
    paper_resize_scale: float = 0.1
    paper_confirm_frames: int = 2
    paper_release_frames: int = 3
    paper_brightness_tolerance: float = 18.0
    paper_accept_ratio: float = 0.90
    paper_flatten_enabled: bool = False
    spot_min_gray_difference: float = 7.0
    spot_bbox_merge_padding: int = 7
    spot_guided_radius: int = 4
    spot_guided_eps: float = 100.0
    spot_blur_sigma: float = 1.2
    spot_low_threshold_multiplier: float = 2.0
    spot_high_threshold_multiplier: float = 10.0
    spot_close_kernel_size: int = 3
    spot_close_iterations: int = 1
    spot_background_gap: int = 3
    spot_background_width: int = 12
    spot_min_background_pixels: int = 32

    def __post_init__(self) -> None:
        if type(self.use_background_reference) is not bool:
            raise ValueError("use_background_reference must be a boolean")
        sample = read_background_reference(self.background_reference)
        if self.use_background_reference and sample is None:
            raise ValueError("Select a clean background sample before enabling it")
        if type(self.paper_flatten_enabled) is not bool:
            raise ValueError("paper_flatten_enabled must be a boolean")
        if self.detection_mode not in ("absolute", "relative", "hybrid"):
            raise ValueError("Unknown detection mode")
        for key in SPOT_INTEGER_SETTINGS:
            if type(getattr(self, key)) is not int:
                raise ValueError(f"{key} must be an integer")
        if self.spot_close_kernel_size % 2 != 1:
            raise ValueError("spot_close_kernel_size must be odd")
        for key, (low, high) in SETTING_RANGES.items():
            value = getattr(self, key)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
                raise ValueError(f"{key} must be a finite number")
            if not low <= value <= high:
                raise ValueError(f"{key} must be between {low} and {high}")
            if key.startswith("temporal_") and int(value) != value:
                raise ValueError(f"{key} must be an integer")
        if self.spot_low_threshold_multiplier > self.spot_high_threshold_multiplier:
            raise ValueError("spot_low_threshold_multiplier must not exceed spot_high_threshold_multiplier")
        for key, (low, high) in PAPER_SETTING_RANGES.items():
            value = getattr(self, key)
            if key in PAPER_INTEGER_SETTINGS:
                if type(value) is not int:
                    raise ValueError(f"{key} must be an integer")
            elif type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{key} must be a finite number")
            if value < low or (high is not None and value > high):
                bounds = f"at least {low}" if high is None else f"between {low} and {high}"
                raise ValueError(f"{key} must be {bounds}")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def updated(self, values: dict[str, Any]) -> DetectionSettings:
        return replace(self, **{f.name: values[f.name] for f in fields(self) if f.name in values})
