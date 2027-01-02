"""Paper-presence gate using clean paper brightness band, optional illumination flattening, and frame hysteresis."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from math import ceil, floor, isfinite
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

PaperState = Literal[
    "PAPER_CHECK_DISABLED",
    "PAPER_REFERENCE_REQUIRED",
    "PAPER_ROI_REQUIRED",
    "PAPER_ROI_INVALID",
    "PAPER_REFERENCE_MISMATCH",
    "PAPER_FLATTEN_REFERENCE_REQUIRED",
    "PAPER_PRESENT",
    "PAPER_BREAK_SUSPECTED",
]

PAPER_SETTING_RANGES: dict[str, tuple[float, float | None]] = {
    "paper_resize_scale": (0.01, 1.0),
    "paper_confirm_frames": (1, None),
    "paper_release_frames": (1, None),
    "paper_brightness_tolerance": (0.0, 255.0),
    "paper_accept_ratio": (0.01, 1.0),
}
PAPER_BOOLEAN_SETTINGS = frozenset(("paper_check_enabled", "paper_flatten_enabled"))
PAPER_INTEGER_SETTINGS = frozenset(("paper_confirm_frames", "paper_release_frames"))
PAPER_SETTING_NAMES = (
    "paper_check_enabled",
    *PAPER_SETTING_RANGES,
    "paper_flatten_enabled",
)
MIN_PAPER_ROI_PX = 8
MIN_ILLUMINATION_FIELD = 10.0


@dataclass(frozen=True, slots=True)
class PaperCheckSettings:
    """Validated parameters for PaperBreakGuard."""

    paper_check_enabled: bool = True
    paper_resize_scale: float = 0.1
    paper_confirm_frames: int = 2
    paper_release_frames: int = 3
    paper_brightness_tolerance: float = 18.0
    paper_accept_ratio: float = 0.90
    paper_flatten_enabled: bool = False

    def __post_init__(self) -> None:
        for name in PAPER_BOOLEAN_SETTINGS:
            if type(getattr(self, name)) is not bool:
                raise ValueError(f"{name} must be a boolean.")
        for name, (minimum, maximum) in PAPER_SETTING_RANGES.items():
            value = getattr(self, name)
            if name in PAPER_INTEGER_SETTINGS:
                if type(value) is not int or value < minimum:
                    raise ValueError(f"{name} must be an integer >= {int(minimum)}.")
                continue
            if type(value) not in (int, float) or not isfinite(value):
                raise ValueError(f"{name} must be a finite number.")
            if value < minimum or (maximum is not None and value > maximum):
                raise ValueError(f"{name} must be between {minimum} and {maximum}.")


@dataclass(frozen=True, slots=True)
class PaperReferenceSample:
    """Clean paper brightness baseline and optional full-frame context for illumination flattening."""

    level: float
    sigma: float
    source_width: int
    source_height: int
    context_path: Path | None = None
    context_gray: np.ndarray | None = None

    def __post_init__(self) -> None:
        if type(self.level) not in (int, float) or not isfinite(self.level) or not 1.0 <= self.level <= 255.0:
            raise ValueError("Clean paper level must be between 1.0 and 255.0.")
        if type(self.sigma) not in (int, float) or not isfinite(self.sigma) or not 0.0 <= self.sigma <= 255.0:
            raise ValueError("Clean paper sigma must be between 0.0 and 255.0.")
        if type(self.source_width) is not int or not 1 <= self.source_width <= 65535:
            raise ValueError("Invalid clean paper source_width.")
        if type(self.source_height) is not int or not 1 <= self.source_height <= 65535:
            raise ValueError("Invalid clean paper source_height.")


@dataclass(frozen=True, slots=True)
class PaperBreakResult:
    """Per-frame outcome of PaperBreakGuard."""

    state: PaperState
    mask: np.ndarray | None = None
    candidate: bool = False
    accepted_ratio: float = 0.0
    brightness_range: tuple[float, float] | None = None
    flattened: np.ndarray | None = None
    illumination_gain: np.ndarray | None = None
    resized: np.ndarray | None = None

    @property
    def allow_downstream(self) -> bool:
        return self.state in ("PAPER_PRESENT", "PAPER_CHECK_DISABLED")


class PaperBreakGuard:
    """Stateful paper-presence gate with brightness-band matching and temporal hysteresis."""

    def __init__(self, settings: PaperCheckSettings | None = None) -> None:
        self._settings_key: tuple | None = None
        self.settings: PaperCheckSettings = PaperCheckSettings()
        self._candidate_frames = 0
        self._clear_frames = 0
        self._broken = False
        self._context_key: tuple | None = None
        self._context_gray: np.ndarray | None = None
        self._illumination_key: tuple | None = None
        self._illumination_gain: np.ndarray | None = None
        self.configure(settings or PaperCheckSettings())

    def configure(self, settings: PaperCheckSettings) -> bool:
        """Apply new settings and reset internal counters only when parameters actually change."""
        key = tuple(getattr(settings, name) for name in PAPER_SETTING_NAMES)
        if key == self._settings_key:
            return False
        self.settings = settings
        self._settings_key = key
        self.reset()
        return True

    def reset(self) -> None:
        """Reset hysteresis counters and cached illumination gain (keeping file-mtime context cache)."""
        self._candidate_frames = 0
        self._clear_frames = 0
        self._broken = False
        self._illumination_key = None
        self._illumination_gain = None

    def _resolve_context_gray(self, reference: PaperReferenceSample) -> tuple[object, np.ndarray | None]:
        if reference.context_gray is not None:
            ctx = reference.context_gray
            if not isinstance(ctx, np.ndarray) or ctx.size == 0:
                return None, None
            if ctx.ndim == 3:
                channels = int(ctx.shape[2])
                if channels == 1:
                    ctx = ctx[:, :, 0]
                elif channels == 3:
                    ctx = cv2.cvtColor(ctx, cv2.COLOR_BGR2GRAY)
                elif channels == 4:
                    ctx = cv2.cvtColor(ctx, cv2.COLOR_BGRA2GRAY)
                else:
                    return None, None
            elif ctx.ndim != 2:
                return None, None
            if ctx.dtype not in (np.uint8, np.float32):
                ctx = ctx.astype(np.float32, copy=False)
            contiguous = np.ascontiguousarray(ctx)
            digest = hashlib.blake2b(contiguous.view(np.uint8), digest_size=16).digest()
            return ("mem", contiguous.shape, contiguous.dtype.str, digest), contiguous
        if reference.context_path is None:
            return None, None
        path = Path(reference.context_path)
        try:
            stat = path.stat()
        except OSError:
            self._context_key = None
            self._context_gray = None
            return None, None
        cache_key = ("file", str(path), stat.st_mtime_ns, stat.st_size)
        if cache_key != self._context_key:
            try:
                raw_bytes = path.read_bytes()
            except OSError:
                self._context_key = None
                self._context_gray = None
                return None, None
            loaded = cv2.imdecode(np.frombuffer(raw_bytes, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            if loaded is None or loaded.size == 0:
                self._context_key = None
                self._context_gray = None
                return None, None
            self._context_key = cache_key
            self._context_gray = loaded
        return cache_key, self._context_gray

    def _flatten(
        self,
        small: np.ndarray,
        roi: tuple[int, int, int, int],
        reference: PaperReferenceSample,
    ) -> np.ndarray | None:
        context_token, context = self._resolve_context_gray(reference)
        if context is None:
            return None
        size = (int(small.shape[1]), int(small.shape[0]))
        key = (context_token, float(reference.level), roi, size)
        if key != self._illumination_key or self._illumination_gain is None:
            left, top, width, height = roi
            sx = context.shape[1] / reference.source_width
            sy = context.shape[0] / reference.source_height
            patch = cv2.getRectSubPix(
                context,
                (max(1, round(width * sx)), max(1, round(height * sy))),
                ((left + width / 2) * sx - 0.5, (top + height / 2) * sy - 0.5),
            )
            field_size = (min(160, size[0]), min(120, size[1]))
            field = cv2.resize(patch, field_size, interpolation=cv2.INTER_LINEAR).astype(np.float32)
            field = cv2.GaussianBlur(
                field,
                (0, 0),
                sigmaX=max(1.0, field_size[0] / 32.0),
                sigmaY=max(1.0, field_size[1] * 3.0 / 40.0),
            )
            gain = float(reference.level) / np.maximum(field, MIN_ILLUMINATION_FIELD)
            self._illumination_gain = cv2.resize(gain, size, interpolation=cv2.INTER_LINEAR)
            self._illumination_key = key
        return cv2.multiply(small, self._illumination_gain, dtype=cv2.CV_32F)

    def _confirm(self, candidate: bool) -> PaperState:
        self._candidate_frames = self._candidate_frames + 1 if candidate else 0
        self._clear_frames = self._clear_frames + 1 if not candidate else 0
        if self._candidate_frames >= self.settings.paper_confirm_frames:
            self._broken = True
        elif self._clear_frames >= self.settings.paper_release_frames:
            self._broken = False
        return "PAPER_BREAK_SUSPECTED" if self._broken else "PAPER_PRESENT"

    def process(
        self,
        image: np.ndarray,
        roi: tuple[int, int, int, int] | None,
        reference: PaperReferenceSample | None,
    ) -> PaperBreakResult:
        """Evaluate paper presence within the ROI using the clean paper reference."""
        if not self.settings.paper_check_enabled:
            self.reset()
            return PaperBreakResult("PAPER_CHECK_DISABLED")
        if reference is None:
            self.reset()
            return PaperBreakResult("PAPER_REFERENCE_REQUIRED")
        if roi is None:
            self.reset()
            return PaperBreakResult("PAPER_ROI_REQUIRED")
        x, y, width, height = roi
        img_h, img_w = int(image.shape[0]), int(image.shape[1])
        if min(x, y) < 0 or min(width, height) < MIN_PAPER_ROI_PX or x + width > img_w or y + height > img_h:
            self.reset()
            return PaperBreakResult("PAPER_ROI_INVALID")
        if (reference.source_width, reference.source_height) != (img_w, img_h):
            self.reset()
            return PaperBreakResult("PAPER_REFERENCE_MISMATCH")

        patch = image[y : y + height, x : x + width]
        scale = self.settings.paper_resize_scale
        small = cv2.resize(
            patch,
            (max(1, round(width * scale)), max(1, round(height * scale))),
            interpolation=cv2.INTER_LINEAR,
        )
        if small.ndim == 3:
            small = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        resized = small
        flattened: np.ndarray | None = None
        if self.settings.paper_flatten_enabled:
            flattened = self._flatten(small, roi, reference)
            if flattened is None:
                self.reset()
                return PaperBreakResult("PAPER_FLATTEN_REFERENCE_REQUIRED")
            small = flattened

        center = float(reference.level)
        lower = max(0.0, center - self.settings.paper_brightness_tolerance)
        upper = min(255.0, center + self.settings.paper_brightness_tolerance)
        if small.dtype == np.uint8:
            accepted = cv2.inRange(small, ceil(lower), floor(upper))
        else:
            accepted = cv2.inRange(small, lower, upper)
        accepted_ratio = cv2.countNonZero(accepted) / small.size
        candidate = accepted_ratio < self.settings.paper_accept_ratio
        mask = cv2.bitwise_not(accepted)
        return PaperBreakResult(
            state=self._confirm(candidate),
            mask=mask,
            candidate=candidate,
            accepted_ratio=float(accepted_ratio),
            brightness_range=(lower, upper),
            flattened=flattened,
            illumination_gain=self._illumination_gain if flattened is not None else None,
            resized=resized,
        )
