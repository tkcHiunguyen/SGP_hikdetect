"""Frame conversion, ROI validation and live detection worker."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
import logging
import threading
import time

import cv2
import numpy as np

from ..cameras.stream_runtime import Frame, StreamRuntime
from .core.detection_engine import DetectEngine
from .errors import DetectionParameterError
from .schemas import DetectionStatusResponse, RoiRect

logger = logging.getLogger("uvicorn.hik")

DETECTION_SINK_NAME = "detection"
STATE_PUBLISH_INTERVAL_SECONDS = 0.25
WAIT_POLL_INTERVAL_SECONDS = 0.05
OUTPUT_WAIT_TIMEOUT_SECONDS = 1.0
FPS_WINDOW_SECONDS = 1.0


@dataclass(frozen=True, slots=True)
class DetectionOutputFrame:
    device_id: str
    run_id: str
    stream_epoch: int
    frame_index: int
    captured_at_unix_ms: int
    width: int
    height: int
    pixel_format: str
    pixels: bytes
    elapsed_ms: float


def _root_buffer(array: np.ndarray) -> object:
    base: object = array.base
    while isinstance(base, np.ndarray):
        base = base.base
    return base


def image_to_output_pixels(image: np.ndarray, source_frame: Frame) -> tuple[int, int, str, bytes]:
    """Serialize a 2D mono8 or 3D BGR uint8 image to raw bytes for WebSocket preview."""
    if not isinstance(image, np.ndarray) or image.dtype != np.uint8:
        raise DetectionParameterError("Detection output image must be a uint8 ndarray.")
    if image.ndim == 2:
        height, width = int(image.shape[0]), int(image.shape[1])
        pixel_format = "mono8"
    elif image.ndim == 3 and image.shape[2] == 3:
        height, width = int(image.shape[0]), int(image.shape[1])
        pixel_format = "bgr8"
    else:
        raise DetectionParameterError(f"Unsupported detection output image shape: {image.shape}")
    if width <= 0 or height <= 0:
        raise DetectionParameterError(f"Detection output image must be non-empty, got {width}x{height}.")

    if (
        source_frame.pixel_format == pixel_format
        and source_frame.width == width
        and source_frame.height == height
        and image.flags.c_contiguous
        and not image.flags.writeable
        and image.nbytes == len(source_frame.pixels)
        and _root_buffer(image) is source_frame.pixels
    ):
        return width, height, pixel_format, source_frame.pixels
    return width, height, pixel_format, np.ascontiguousarray(image).tobytes()


def _sliding_fps(
    timestamps: deque[float],
    now: float,
    started_at: float,
    window_s: float = FPS_WINDOW_SECONDS,
) -> float:
    cutoff = now - window_s
    while timestamps and timestamps[0] < cutoff:
        timestamps.popleft()
    if not timestamps:
        return 0.0
    elapsed = min(window_s, max(now - started_at, 0.05))
    return round(len(timestamps) / elapsed, 1)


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


class LiveDetectionWorker:
    """Single-frame mailbox worker processing newest frames from StreamRuntime."""

    def __init__(
        self,
        *,
        engine: DetectEngine,
        stream: StreamRuntime,
        device_id: str,
        connection_id: str,
        run_id: str,
        roi_tuple: tuple[int, int, int, int],
        on_state: Callable[[DetectionStatusResponse], None] | None = None,
        on_exit: Callable[[LiveDetectionWorker, str | None], None] | None = None,
        publish_interval_s: float = STATE_PUBLISH_INTERVAL_SECONDS,
    ) -> None:
        self._engine = engine
        self._stream = stream
        self.device_id = device_id
        self.connection_id = connection_id
        self.run_id = run_id
        self._sink_name = f"{DETECTION_SINK_NAME}:{run_id}"
        self._roi_tuple = roi_tuple
        self._roi_rect = RoiRect(
            x=roi_tuple[0],
            y=roi_tuple[1],
            width=roi_tuple[2],
            height=roi_tuple[3],
        )
        self._on_state = on_state
        self._on_exit = on_exit
        self._publish_interval_s = max(0.02, float(publish_interval_s))
        self._condition = threading.Condition()
        self._output_ready = threading.Condition()
        self._stop_event = threading.Event()
        self._exited = threading.Event()
        self._pending: Frame | None = None
        self._latest_output: DetectionOutputFrame | None = None
        self._output_revision = 0
        self._input_times: deque[float] = deque()
        self._process_times: deque[float] = deque()
        self._processed_frames = 0
        self._skipped_frames = 0
        self._last_elapsed_ms = 0.0
        self._last_frame_index: int | None = None
        self._started_at = time.monotonic()
        self._thread = threading.Thread(target=self._run, name="detection-worker", daemon=True)

    @property
    def running(self) -> bool:
        return not self._stop_event.is_set() and not self._exited.is_set() and self._stream.running

    def start(self) -> None:
        self._started_at = time.monotonic()
        self._stream.add_frame_sink(self._sink_name, self.push_frame)
        self._thread.start()

    def push_frame(self, frame: Frame) -> None:
        """Store the newest frame reference without blocking mvs-acquisition."""
        if self._stop_event.is_set() or self._exited.is_set():
            return
        now = time.monotonic()
        with self._condition:
            if self._stop_event.is_set() or self._exited.is_set():
                return
            self._input_times.append(now)
            if self._pending is not None:
                self._skipped_frames += 1
            self._pending = frame
            self._condition.notify()

    def snapshot(
        self,
        *,
        running_override: bool | None = None,
        error: str | None = None,
    ) -> DetectionStatusResponse:
        now = time.monotonic()
        with self._condition:
            is_running = self.running if running_override is None else running_override
            input_fps = _sliding_fps(self._input_times, now, self._started_at) if is_running else 0.0
            processing_fps = _sliding_fps(self._process_times, now, self._started_at) if is_running else 0.0
            processed_frames = self._processed_frames
            skipped_frames = self._skipped_frames
            last_elapsed_ms = self._last_elapsed_ms if is_running else 0.0
            frame_index = self._last_frame_index if is_running else None
        state = "error" if error else ("running" if is_running else "idle")
        return DetectionStatusResponse(
            state=state,
            running=is_running,
            device_id=self.device_id,
            connection_id=self.connection_id,
            stream_epoch=self._stream.epoch,
            run_id=self.run_id,
            roi=self._roi_rect,
            input_fps=input_fps,
            processing_fps=processing_fps,
            processed_frames=processed_frames,
            skipped_frames=skipped_frames,
            last_elapsed_ms=last_elapsed_ms,
            frame_index=frame_index,
            error=error,
        )

    def _run(self) -> None:
        error_message: str | None = None
        last_publish = time.monotonic()
        try:
            while not self._stop_event.is_set():
                with self._condition:
                    if self._pending is None and self._stream.running and not self._stop_event.is_set():
                        self._condition.wait(timeout=min(WAIT_POLL_INTERVAL_SECONDS, self._publish_interval_s))
                    frame = self._pending
                    self._pending = None
                if self._stop_event.is_set() or not self._stream.running:
                    break
                if frame is not None:
                    image = frame_to_image(frame)
                    result = self._engine.process(image, roi=self._roi_tuple)
                    elapsed_ms = round(float(result.elapsed_ms), 2)
                    width, height, pixel_format, pixels = image_to_output_pixels(result.image, frame)
                    output = DetectionOutputFrame(
                        device_id=self.device_id,
                        run_id=self.run_id,
                        stream_epoch=self._stream.epoch,
                        frame_index=frame.frame_index,
                        captured_at_unix_ms=frame.captured_at_unix_ms,
                        width=width,
                        height=height,
                        pixel_format=pixel_format,
                        pixels=pixels,
                        elapsed_ms=elapsed_ms,
                    )
                    finished_at = time.monotonic()
                    with self._output_ready:
                        self._latest_output = output
                        self._output_revision += 1
                        self._output_ready.notify_all()
                    with self._condition:
                        self._processed_frames += 1
                        self._last_elapsed_ms = elapsed_ms
                        self._last_frame_index = frame.frame_index
                        self._process_times.append(finished_at)
                now = time.monotonic()
                if now - last_publish >= self._publish_interval_s:
                    last_publish = now
                    if self._on_state is not None and not self._stop_event.is_set() and self._stream.running:
                        self._on_state(self.snapshot())
        except Exception as exc:
            error_message = str(exc) or "Live detection failed."
            logger.warning("Live detection worker failed (%s).", error_message)
        finally:
            self._stream.remove_frame_sink(self._sink_name)
            with self._condition:
                self._pending = None
                self._exited.set()
                self._condition.notify_all()
            with self._output_ready:
                self._latest_output = None
                self._output_ready.notify_all()
            if self._on_exit is not None:
                self._on_exit(self, error_message)

    def wait_next_output(self, after: int) -> tuple[int, DetectionOutputFrame | None]:
        with self._output_ready:
            self._output_ready.wait_for(
                lambda: not self.running or self._output_revision > after,
                timeout=OUTPUT_WAIT_TIMEOUT_SECONDS,
            )
            output = self._latest_output if self.running and self._output_revision > after else None
            return self._output_revision, output

    def stop(self) -> None:
        self._stop_event.set()
        self._stream.remove_frame_sink(self._sink_name)
        with self._condition:
            self._pending = None
            self._condition.notify_all()
        with self._output_ready:
            self._latest_output = None
            self._output_ready.notify_all()
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=5.0)
