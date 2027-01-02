"""Clean paper snapshot cache, raw pixel statistics, and bounded PNG artifact storage."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
from threading import Lock
import time
from typing import Any
from uuid import uuid4

import cv2
import numpy as np

from ..cameras.schemas import CameraSummary
from ..cameras.stream_runtime import Frame
from .errors import DetectionParameterError
from .schemas import RoiRect

PAPER_REFERENCES_DIR = Path(__file__).resolve().parents[3] / "storage" / "paper_references"
PREVIEW_MAX_SIDE = 192
CONTEXT_MAX_SIDE = 640
MIN_CROP_PX = 8
MAD_TO_SIGMA = 1.4826
SNAPSHOT_MAX_ENTRIES = 2
SNAPSHOT_TTL_SECONDS = 600.0


def camera_artifact_dir_name(camera_key: str) -> str:
    """Map a hardware camera_key to a safe, deterministic directory name."""
    return hashlib.sha256(camera_key.encode("utf-8")).hexdigest()[:24]


def _frame_to_array(frame: Frame) -> np.ndarray:
    width, height = int(frame.width), int(frame.height)
    if width <= 0 or height <= 0:
        raise DetectionParameterError("Camera frame has invalid dimensions.")
    if frame.pixel_format == "mono8":
        expected = width * height
        if len(frame.pixels) < expected:
            raise DetectionParameterError("Camera frame buffer is incomplete.")
        return np.frombuffer(frame.pixels, dtype=np.uint8, count=expected).reshape((height, width))
    if frame.pixel_format in ("rgb8", "bgr8"):
        expected = width * height * 3
        if len(frame.pixels) < expected:
            raise DetectionParameterError("Camera frame buffer is incomplete.")
        return np.frombuffer(frame.pixels, dtype=np.uint8, count=expected).reshape((height, width, 3))
    raise DetectionParameterError(f"Unsupported pixel format for clean paper sample: {frame.pixel_format}")


def decode_frame_to_gray(frame: Frame) -> np.ndarray:
    """Convert a raw Mono8/RGB8/BGR8 camera frame into a 2D uint8 grayscale array."""
    image = _frame_to_array(frame)
    if frame.pixel_format == "mono8":
        return image
    if frame.pixel_format == "rgb8":
        return cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def encode_frame_png(frame: Frame) -> bytes:
    """Encode a raw camera frame as lossless PNG bytes for browser display."""
    image = _frame_to_array(frame)
    if frame.pixel_format == "rgb8":
        image = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise RuntimeError("Could not encode camera snapshot to PNG.")
    return encoded.tobytes()


def _resize_bounded(image: np.ndarray, max_side: int) -> np.ndarray:
    height, width = image.shape[:2]
    longest = max(width, height)
    if longest <= max_side:
        return image
    scale = max_side / longest
    new_width = max(1, round(width * scale))
    new_height = max(1, round(height * scale))
    return cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_AREA)


def _encode_png(image: np.ndarray) -> bytes:
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise RuntimeError("Could not encode paper reference thumbnail.")
    return encoded.tobytes()


@dataclass(frozen=True, slots=True)
class StagedPaperArtifacts:
    metadata: dict[str, Any]
    preview_tmp: Path
    context_tmp: Path
    preview_dest: Path
    context_dest: Path

    def commit(self) -> None:
        self.preview_tmp.replace(self.preview_dest)
        self.context_tmp.replace(self.context_dest)

    def cleanup(self) -> None:
        self.preview_tmp.unlink(missing_ok=True)
        self.context_tmp.unlink(missing_ok=True)


def stage_paper_reference_artifacts(
    frame: Frame,
    crop: RoiRect,
    camera_key: str,
    *,
    base_dir: Path = PAPER_REFERENCES_DIR,
) -> StagedPaperArtifacts:
    """Compute raw clean-paper median/MAD stats and write staged PNG files without overwriting active ones."""
    if (
        crop.x < 0
        or crop.y < 0
        or crop.width < MIN_CROP_PX
        or crop.height < MIN_CROP_PX
        or crop.x + crop.width > frame.width
        or crop.y + crop.height > frame.height
    ):
        raise DetectionParameterError(
            f"Clean paper ROI must be at least {MIN_CROP_PX}x{MIN_CROP_PX} px and inside the "
            f"{frame.width}x{frame.height} frame."
        )

    gray = decode_frame_to_gray(frame)
    patch = gray[crop.y : crop.y + crop.height, crop.x : crop.x + crop.width]
    level = float(np.median(patch))
    if not math.isfinite(level) or level < 1.0:
        raise DetectionParameterError("Selected region is too dark for a clean paper sample.")
    sigma = float(MAD_TO_SIGMA * np.median(np.abs(patch.astype(np.float32) - level)))
    if not math.isfinite(sigma):
        sigma = 0.0

    preview_bytes = _encode_png(_resize_bounded(patch, PREVIEW_MAX_SIDE))
    context_bytes = _encode_png(_resize_bounded(gray, CONTEXT_MAX_SIDE))

    folder_name = camera_artifact_dir_name(camera_key)
    folder = base_dir / folder_name
    folder.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex[:8]
    preview_dest = folder / "preview.png"
    context_dest = folder / "context.png"
    preview_tmp = folder / f"preview.{token}.staged"
    context_tmp = folder / f"context.{token}.staged"
    try:
        preview_tmp.write_bytes(preview_bytes)
        context_tmp.write_bytes(context_bytes)
    except BaseException:
        preview_tmp.unlink(missing_ok=True)
        context_tmp.unlink(missing_ok=True)
        raise

    metadata = {
        "schema": 1,
        "source_width": int(frame.width),
        "source_height": int(frame.height),
        "frame_index": int(frame.frame_index),
        "captured_at_unix_ms": int(frame.captured_at_unix_ms),
        "crop": {
            "x": int(crop.x),
            "y": int(crop.y),
            "width": int(crop.width),
            "height": int(crop.height),
        },
        "level": round(level, 2),
        "sigma": round(sigma, 2),
        "preview_path": f"{folder_name}/preview.png",
        "context_path": f"{folder_name}/context.png",
    }
    return StagedPaperArtifacts(
        metadata=metadata,
        preview_tmp=preview_tmp,
        context_tmp=context_tmp,
        preview_dest=preview_dest,
        context_dest=context_dest,
    )


def build_paper_reference_artifacts(
    frame: Frame,
    crop: RoiRect,
    camera_key: str,
    *,
    base_dir: Path = PAPER_REFERENCES_DIR,
) -> dict[str, Any]:
    """Compute raw clean-paper median/MAD stats and persist preview + context PNGs."""
    staged = stage_paper_reference_artifacts(frame, crop, camera_key, base_dir=base_dir)
    try:
        staged.commit()
    except BaseException:
        staged.cleanup()
        raise
    return staged.metadata


def resolve_artifact_path(
    relative_path: str | None,
    *,
    base_dir: Path = PAPER_REFERENCES_DIR,
) -> Path | None:
    """Resolve a stored artifact path and ensure it stays inside the storage root."""
    if not isinstance(relative_path, str) or not relative_path.strip():
        return None
    root = base_dir.resolve()
    candidate = (base_dir / relative_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def delete_paper_reference_artifacts(
    camera_key: str,
    *,
    base_dir: Path = PAPER_REFERENCES_DIR,
) -> None:
    """Remove persisted preview/context PNGs for a camera when clearing its sample."""
    folder = base_dir / camera_artifact_dir_name(camera_key)
    for name in ("preview.png", "context.png"):
        (folder / name).unlink(missing_ok=True)
    try:
        folder.rmdir()
    except OSError:
        pass


@dataclass(frozen=True, slots=True)
class StoredPaperSnapshot:
    snapshot_id: str
    device_id: str
    connection_id: str
    camera_summary: CameraSummary
    frame: Frame
    png_bytes: bytes
    created_at_monotonic: float


class PaperSnapshotStore:
    """Bounded in-memory cache of recently captured raw snapshots for ROI selection."""

    def __init__(
        self,
        *,
        max_entries: int = SNAPSHOT_MAX_ENTRIES,
        ttl_seconds: float = SNAPSHOT_TTL_SECONDS,
    ):
        self._max_entries = max(1, max_entries)
        self._ttl_seconds = max(1.0, ttl_seconds)
        self._lock = Lock()
        self._entries: dict[str, StoredPaperSnapshot] = {}

    def _prune_locked(self, now: float) -> None:
        expired = [
            key
            for key, item in self._entries.items()
            if now - item.created_at_monotonic > self._ttl_seconds
        ]
        for key in expired:
            self._entries.pop(key, None)

    def store(
        self,
        *,
        device_id: str,
        connection_id: str,
        camera_summary: CameraSummary,
        frame: Frame,
        png_bytes: bytes,
    ) -> StoredPaperSnapshot:
        now = time.monotonic()
        entry = StoredPaperSnapshot(
            snapshot_id=uuid4().hex,
            device_id=device_id,
            connection_id=connection_id,
            camera_summary=camera_summary,
            frame=frame,
            png_bytes=png_bytes,
            created_at_monotonic=now,
        )
        with self._lock:
            self._prune_locked(now)
            while len(self._entries) >= self._max_entries:
                oldest_key = next(iter(self._entries))
                self._entries.pop(oldest_key, None)
            self._entries[entry.snapshot_id] = entry
        return entry

    def get(self, snapshot_id: str) -> StoredPaperSnapshot | None:
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now)
            return self._entries.get(snapshot_id)

    def remove(self, snapshot_id: str) -> None:
        with self._lock:
            self._entries.pop(snapshot_id, None)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
