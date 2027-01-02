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
from .core.paper_break import PaperCheckSettings, PaperReferenceSample, PaperState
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
        paper_reference: PaperReferenceSample | None = None,
        paper_settings: PaperCheckSettings | None = None,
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
        self._paper_reference = paper_reference
        self._pending_paper_settings = paper_settings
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
        self._started = False
        self._pending: Frame | None = None
        self._latest_output: DetectionOutputFrame | None = None
        self._output_revision = 0
        self._input_times: deque[float] = deque()
        self._process_times: deque[float] = deque()
        self._processed_frames = 0
        self._skipped_frames = 0
        self._last_elapsed_ms = 0.0
        self._last_frame_index: int | None = None
        active_cfg = paper_settings or engine.paper_guard.settings
        self._paper_state: PaperState | None = (
            "PAPER_CHECK_DISABLED"
            if not active_cfg.paper_check_enabled
            else ("PAPER_REFERENCE_REQUIRED" if paper_reference is None else None)
        )
        self._paper_accepted_ratio: float | None = None
        self._paper_accept_ratio: float | None = round(float(active_cfg.paper_accept_ratio), 4)
        self._paper_brightness_range: tuple[float, float] | None = None
        self._paper_confirm_frames: int | None = int(active_cfg.paper_confirm_frames)
        self._paper_release_frames: int | None = int(active_cfg.paper_release_frames)
        self._paper_flatten_applied: bool | None = False if not active_cfg.paper_check_enabled else None
        self._paper_allow_downstream: bool | None = (
            True
            if not active_cfg.paper_check_enabled
            else (False if paper_reference is None else None)
        )
        self._paper_candidate: bool | None = False if not active_cfg.paper_check_enabled else None
        self._paper_resize_shape: tuple[int, int] | None = None
        self._started_at = time.monotonic()
        self._thread = threading.Thread(target=self._run, name="detection-worker", daemon=True)

    def update_paper_settings(self, settings: PaperCheckSettings) -> None:
        """Schedule a thread-safe PaperBreakGuard settings update on the worker thread."""
        with self._condition:
            self._pending_paper_settings = settings
            self._condition.notify()

    @property
    def running(self) -> bool:
        return not self._stop_event.is_set() and not self._exited.is_set() and self._stream.running

    @property
    def alive(self) -> bool:
        """Return True while the worker thread has been started and has not fully exited."""
        return self._started and (not self._exited.is_set() or self._thread.is_alive())

    def start(self) -> None:
        self._started = True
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
            paper_state = self._paper_state if is_running else None
            paper_accepted_ratio = self._paper_accepted_ratio if is_running else None
            paper_accept_ratio = self._paper_accept_ratio if is_running else None
            paper_brightness_range = self._paper_brightness_range if is_running else None
            paper_confirm_frames = self._paper_confirm_frames if is_running else None
            paper_release_frames = self._paper_release_frames if is_running else None
            paper_flatten_applied = self._paper_flatten_applied if is_running else None
            paper_allow_downstream = self._paper_allow_downstream if is_running else None
            paper_candidate = self._paper_candidate if is_running else None
            paper_resize_shape = self._paper_resize_shape if is_running else None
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
            paper_state=paper_state,
            paper_accepted_ratio=paper_accepted_ratio,
            paper_accept_ratio=paper_accept_ratio,
            paper_brightness_range=paper_brightness_range,
            paper_confirm_frames=paper_confirm_frames,
            paper_release_frames=paper_release_frames,
            paper_flatten_applied=paper_flatten_applied,
            paper_allow_downstream=paper_allow_downstream,
            paper_candidate=paper_candidate,
            paper_resize_shape=paper_resize_shape,
            error=error,
        )

    def _run(self) -> None:
        error_message: str | None = None
        last_publish = time.monotonic()
        try:
            while not self._stop_event.is_set():
                with self._condition:
                    if (
                        self._pending is None
                        and self._pending_paper_settings is None
                        and self._stream.running
                        and not self._stop_event.is_set()
                    ):
                        self._condition.wait(timeout=min(WAIT_POLL_INTERVAL_SECONDS, self._publish_interval_s))
                    frame = self._pending
                    self._pending = None
                    pending_settings = self._pending_paper_settings
                    self._pending_paper_settings = None
                if self._stop_event.is_set() or not self._stream.running:
                    break
                state_changed = False
                if pending_settings is not None and frame is None:
                    changed = self._engine.configure_paper(pending_settings)
                    paper_cfg = self._engine.paper_guard.settings
                    with self._condition:
                        self._paper_accept_ratio = round(float(paper_cfg.paper_accept_ratio), 4)
                        self._paper_confirm_frames = int(paper_cfg.paper_confirm_frames)
                        self._paper_release_frames = int(paper_cfg.paper_release_frames)
                        if not paper_cfg.paper_check_enabled:
                            self._paper_state = "PAPER_CHECK_DISABLED"
                            self._paper_accepted_ratio = None
                            self._paper_brightness_range = None
                            self._paper_flatten_applied = False
                            self._paper_allow_downstream = True
                            self._paper_candidate = False
                            self._paper_resize_shape = None
                            state_changed = True
                        elif changed:
                            self._paper_state = (
                                "PAPER_REFERENCE_REQUIRED" if self._paper_reference is None else None
                            )
                            self._paper_accepted_ratio = None
                            self._paper_brightness_range = None
                            self._paper_flatten_applied = None
                            self._paper_allow_downstream = False if self._paper_reference is None else None
                            self._paper_candidate = None
                            self._paper_resize_shape = None
                            state_changed = True
                if frame is not None:
                    image = frame_to_image(frame)
                    result = self._engine.process(
                        image,
                        roi=self._roi_tuple,
                        paper_reference=self._paper_reference,
                        paper_settings=pending_settings,
                    )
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
                    paper = result.paper
                    with self._condition:
                        self._processed_frames += 1
                        self._last_elapsed_ms = elapsed_ms
                        self._last_frame_index = frame.frame_index
                        self._process_times.append(finished_at)
                        if paper is not None:
                            paper_cfg = self._engine.paper_guard.settings
                            state_changed = paper.state != self._paper_state
                            self._paper_state = paper.state
                            self._paper_accepted_ratio = (
                                round(float(paper.accepted_ratio), 4) if paper.mask is not None else None
                            )
                            self._paper_accept_ratio = round(float(paper_cfg.paper_accept_ratio), 4)
                            self._paper_brightness_range = (
                                (round(float(paper.brightness_range[0]), 2), round(float(paper.brightness_range[1]), 2))
                                if paper.brightness_range is not None
                                else None
                            )
                            self._paper_confirm_frames = int(paper_cfg.paper_confirm_frames)
                            self._paper_release_frames = int(paper_cfg.paper_release_frames)
                            self._paper_flatten_applied = paper.flattened is not None
                            self._paper_allow_downstream = paper.allow_downstream
                            self._paper_candidate = paper.candidate
                            self._paper_resize_shape = (
                                (int(paper.mask.shape[1]), int(paper.mask.shape[0]))
                                if paper.mask is not None
                                else None
                            )
                now = time.monotonic()
                if state_changed or now - last_publish >= self._publish_interval_s:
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
