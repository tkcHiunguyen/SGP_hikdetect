"""Bounded-queue FFmpeg MP4 video recorder with immediate temporary file cleanup."""

from __future__ import annotations

import logging
import math
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from ... import config
from .stream_runtime import Frame

logger = logging.getLogger("uvicorn.hik")

RECORDING_TMP_DIR = Path(__file__).resolve().parents[3] / "storage" / "recordings" / "tmp"
DEFAULT_RECORDING_FPS = 30.0
MIN_RECORDING_FPS = 1.0
MAX_RECORDING_FPS = 60.0
MAX_QUEUE_FRAMES = 8
MAX_QUEUE_BYTES = 64 * 1024 * 1024
MIN_FREE_DISK_BYTES = 128 * 1024 * 1024
STARTUP_TIMEOUT_SECONDS = 5.0
FLUSH_TIMEOUT_SECONDS = 10.0
MAX_TIMELINE_GAP_SECONDS = 5.0
READY_FILE_TTL_SECONDS = 600.0

FFMPEG_PIXEL_FORMATS = {
    "mono8": ("gray", 1),
    "rgb8": ("rgb24", 3),
    "bgr8": ("bgr24", 3),
}


def find_ffmpeg() -> str:
    """Resolve FFmpeg from FFMPEG_PATH, vendor/ffmpeg, imageio-ffmpeg, or system PATH."""
    bundled = Path(__file__).resolve().parents[3] / "vendor" / "ffmpeg" / "ffmpeg.exe"
    candidate = config.FFMPEG_PATH or (str(bundled) if bundled.is_file() else "")
    if not candidate:
        try:
            import imageio_ffmpeg

            candidate = imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError, RuntimeError):
            candidate = ""
    if not candidate:
        candidate = shutil.which("ffmpeg") or ""
    if not candidate or not Path(candidate).is_file():
        raise RuntimeError("FFmpeg is unavailable. Install imageio-ffmpeg, FFmpeg, or set FFMPEG_PATH.")
    return str(Path(candidate).resolve())


def choose_recording_fps(reported_fps: float | None) -> float:
    if reported_fps is None or not math.isfinite(reported_fps) or reported_fps <= 0:
        return DEFAULT_RECORDING_FPS
    return max(MIN_RECORDING_FPS, min(MAX_RECORDING_FPS, float(reported_fps)))


def sanitize_filename_part(value: str | None) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in (value or "").strip())
    return cleaned.strip("-")[:48] or "camera"


def build_download_filename(label: str | None, started_at: datetime | None = None) -> str:
    stamp = (started_at or datetime.now()).strftime("%Y%m%d-%H%M%S-%f")[:-3]
    return f"hik-record-{stamp}-{sanitize_filename_part(label)}.mp4"


class FFmpegMp4Writer:
    """Pipe raw Mono8/RGB8/BGR8 frames to an isolated FFmpeg H.264 fragmented MP4 encoder."""

    def __init__(self, path: Path, width: int, height: int, fps: float, pixel_format: str):
        if pixel_format not in FFMPEG_PIXEL_FORMATS:
            raise ValueError(f"Unsupported pixel format for recording: {pixel_format}")
        self.executable = find_ffmpeg()
        self.path = Path(path)
        self.width = width
        self.height = height
        self.fps = fps
        self.pixel_format = pixel_format
        self._input_format, self._channels = FFMPEG_PIXEL_FORMATS[pixel_format]
        self._expected_bytes = width * height * self._channels
        self._log = None
        self._process: subprocess.Popen | None = None

    def _detail(self) -> str:
        if self._log is None:
            return ""
        try:
            self._log.seek(0, os.SEEK_END)
            self._log.seek(max(0, self._log.tell() - 4000))
            return self._log.read().decode("utf-8", errors="replace").strip()
        except OSError:
            return ""

    def open(self) -> None:
        output_pix_fmt = "yuv420p" if self.width % 2 == 0 and self.height % 2 == 0 else "yuv444p"
        gop = str(max(1, round(self.fps * 2)))
        command = [
            self.executable, "-nostdin", "-hide_banner", "-loglevel", "error", "-n",
            "-f", "rawvideo", "-pixel_format", self._input_format,
            "-video_size", f"{self.width}x{self.height}", "-framerate", f"{self.fps:.6g}",
            "-i", "pipe:0", "-an", "-threads", "2", "-filter_threads", "1",
            "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
            "-crf", "20", "-g", gop, "-pix_fmt", output_pix_fmt,
            "-movflags", "+frag_keyframe+empty_moov+default_base_moof",
            str(self.path),
        ]
        self._log = tempfile.TemporaryFile()
        try:
            self._process = subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self._log,
                bufsize=0, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            self._log.close()
            self._log = None
            raise RuntimeError(f"Could not start FFmpeg: {exc}") from exc

    def write(self, pixels: bytes) -> None:
        if self._process is None or self._process.stdin is None:
            raise RuntimeError("FFmpeg writer is not open")
        if len(pixels) != self._expected_bytes:
            raise RuntimeError("Recording frame byte length does not match dimensions")
        view = memoryview(pixels)
        try:
            while view:
                written = self._process.stdin.write(view)
                if not written:
                    raise BrokenPipeError("FFmpeg closed its input pipe")
                view = view[written:]
        except (OSError, ValueError) as exc:
            raise RuntimeError("FFmpeg encoding failed: " + (self._detail() or str(exc))) from exc

    def abort(self) -> None:
        if self._process is not None and self._process.poll() is None:
            try:
                self._process.kill()
            except OSError:
                pass

    def close(self) -> None:
        try:
            if self._process is not None:
                if self._process.stdin is not None:
                    try:
                        self._process.stdin.close()
                    except OSError:
                        pass
                try:
                    code = self._process.wait(timeout=FLUSH_TIMEOUT_SECONDS)
                except subprocess.TimeoutExpired as exc:
                    self.abort()
                    self._process.wait(timeout=2)
                    raise RuntimeError("FFmpeg finalization timed out; file is not confirmed complete.") from exc
                if code:
                    raise RuntimeError("FFmpeg encoding failed: " + (self._detail() or f"exit code {code}"))
        finally:
            if self._log is not None:
                try:
                    self._log.close()
                except OSError:
                    pass
                self._log = None


@dataclass(frozen=True, slots=True)
class RecordingResult:
    recording_id: str
    path: Path
    filename: str
    device_id: str
    connection_id: str
    encoded_frames: int
    dropped_frames: int
    duration_seconds: float
    size_bytes: int | None
    error: str | None


class VideoRecorder:
    """Bounded worker thread that encodes camera frames off the acquisition loop."""

    def __init__(
        self,
        *,
        device_id: str,
        connection_id: str,
        path: Path,
        filename: str,
        width: int,
        height: int,
        pixel_format: str,
        fps: float,
        recording_id: str | None = None,
        writer_factory: Callable[[Path, int, int, float, str], FFmpegMp4Writer] = FFmpegMp4Writer,
        on_finish: Callable[[RecordingResult], None] | None = None,
        disk_usage_fn: Callable[[Path], object] = shutil.disk_usage,
    ):
        if pixel_format not in FFMPEG_PIXEL_FORMATS:
            raise ValueError(f"Unsupported pixel format for recording: {pixel_format}")
        if width < 1 or height < 1 or not math.isfinite(fps) or fps <= 0:
            raise ValueError("Invalid recording dimensions or frame rate")
        self.recording_id = recording_id or uuid4().hex
        self.device_id = device_id
        self.connection_id = connection_id
        self.path = Path(path).resolve()
        self.filename = filename
        self.width = width
        self.height = height
        self.pixel_format = pixel_format
        self.fps = float(fps)
        self._writer_factory = writer_factory
        self._on_finish = on_finish
        self._disk_usage = disk_usage_fn
        self._condition = threading.Condition()
        self._queue: deque[tuple[bytes, float]] = deque()
        self._pending_bytes = 0
        self._accepting = False
        self._stopping = False
        self._started = threading.Event()
        self._finished = threading.Event()
        self._capture_origin: float | None = None
        self._last_capture_seen: float | None = None
        self._last_admitted_index = -1
        self._encoded_frames = 0
        self._dropped_frames = 0
        self._error: str | None = None
        self._writer: FFmpegMp4Writer | None = None
        self._result: RecordingResult | None = None
        self._flush_watchdog: threading.Timer | None = None
        self._thread: threading.Thread | None = None

    @property
    def active(self) -> bool:
        with self._condition:
            return self._accepting and not self._error and not self._finished.is_set()

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("Recording cannot be restarted")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self._disk_usage(self.path.parent).free < MIN_FREE_DISK_BYTES:
            raise OSError("Insufficient free disk space to start recording.")
        self._accepting = True
        self._thread = threading.Thread(target=self._write_loop, name="camera-recorder", daemon=True)
        self._thread.start()
        if not self._started.wait(timeout=STARTUP_TIMEOUT_SECONDS):
            self.request_stop("Video encoder startup timed out.")
            raise RuntimeError("Video encoder startup timed out.")
        if self._error is not None:
            raise RuntimeError(self._error)

    def enqueue(self, frame: Frame, captured_at: float | None = None) -> bool:
        timestamp = time.monotonic() if captured_at is None else float(captured_at)
        with self._condition:
            if not self._accepting or self._error is not None:
                return False
            if not math.isfinite(timestamp) or (
                self._last_capture_seen is not None and timestamp < self._last_capture_seen
            ):
                self._fail_locked("Invalid frame timestamp; recording stopped.")
                return False
            if (frame.width, frame.height, frame.pixel_format) != (self.width, self.height, self.pixel_format):
                self._fail_locked("Camera frame size or pixel format changed; recording stopped.")
                return False
            self._last_capture_seen = timestamp
            if self._capture_origin is None:
                self._capture_origin = timestamp
            target = max(0, round((timestamp - self._capture_origin) * self.fps))
            if target <= self._last_admitted_index:
                return False
            payload = frame.pixels
            payload_size = len(payload)
            while self._queue and (
                len(self._queue) >= MAX_QUEUE_FRAMES or self._pending_bytes + payload_size > MAX_QUEUE_BYTES
            ):
                stale, _ = self._queue.popleft()
                self._pending_bytes -= len(stale)
                self._dropped_frames += 1
            if self._pending_bytes + payload_size > MAX_QUEUE_BYTES:
                self._dropped_frames += 1
                return False
            self._queue.append((payload, timestamp))
            self._pending_bytes += payload_size
            self._last_admitted_index = target
            self._condition.notify()
            return True

    def _fail_locked(self, message: str) -> None:
        self._error = self._error or message
        self._accepting = False
        self._stopping = True
        self._condition.notify_all()

    def request_stop(self, reason: str | None = None) -> None:
        with self._condition:
            if reason and self._error is None:
                self._error = reason
            self._accepting = False
            if not self._stopping and not self._finished.is_set():
                self._flush_watchdog = threading.Timer(FLUSH_TIMEOUT_SECONDS + 2.0, self._abort_flush)
                self._flush_watchdog.daemon = True
                self._flush_watchdog.start()
            self._stopping = True
            self._condition.notify_all()

    def _abort_flush(self) -> None:
        with self._condition:
            if self._finished.is_set():
                return
            self._error = self._error or "Recording finalization timed out; file is not confirmed complete."
            writer = self._writer
        if writer is not None:
            writer.abort()

    def stop(self, reason: str | None = None) -> RecordingResult:
        self.request_stop(reason)
        if self._thread is not None:
            self._thread.join(timeout=FLUSH_TIMEOUT_SECONDS + 3.0)
            if self._thread.is_alive():
                self._abort_flush()
                self._thread.join(timeout=2.0)
        if self._result is not None:
            return self._result
        return self._build_result(self._error or "Recording stopped unexpectedly.")

    def _build_result(self, error: str | None) -> RecordingResult:
        size_bytes = None
        if self._encoded_frames > 0 and self.path.is_file():
            try:
                size = self.path.stat().st_size
                if size > 0:
                    size_bytes = size
            except OSError:
                size_bytes = None
        duration = round(self._encoded_frames / self.fps, 2) if self._encoded_frames > 0 else 0.0
        return RecordingResult(
            recording_id=self.recording_id,
            path=self.path,
            filename=self.filename,
            device_id=self.device_id,
            connection_id=self.connection_id,
            encoded_frames=self._encoded_frames,
            dropped_frames=self._dropped_frames,
            duration_seconds=duration,
            size_bytes=size_bytes,
            error=error,
        )

    def _write_loop(self) -> None:
        writer: FFmpegMp4Writer | None = None
        previous: bytes | None = None
        first_capture: float | None = None
        try:
            writer = self._writer_factory(self.path, self.width, self.height, self.fps, self.pixel_format)
            writer.open()
            with self._condition:
                self._writer = writer
                self._accepting = not self._stopping
            self._started.set()
            while True:
                with self._condition:
                    self._condition.wait_for(lambda: bool(self._queue) or self._stopping)
                    if not self._queue:
                        break
                    pixels, captured_at = self._queue.popleft()
                    self._pending_bytes -= len(pixels)
                if self._disk_usage(self.path.parent).free < MIN_FREE_DISK_BYTES:
                    raise OSError("Disk space low; recording stopped.")
                if first_capture is None:
                    first_capture = self._capture_origin if self._capture_origin is not None else captured_at
                target = max(0, round((captured_at - first_capture) * self.fps))
                if target - self._encoded_frames > math.ceil(self.fps * MAX_TIMELINE_GAP_SECONDS):
                    raise RuntimeError("Camera frame gap exceeded 5 seconds; recording stopped.")
                if target < self._encoded_frames:
                    continue
                if previous is None:
                    previous = pixels
                while self._encoded_frames < target:
                    writer.write(previous)
                    self._encoded_frames += 1
                writer.write(pixels)
                self._encoded_frames += 1
                previous = pixels
            if previous is not None and self._error is None and first_capture is not None and self._last_capture_seen is not None:
                tail_target = round((self._last_capture_seen - first_capture) * self.fps) + 1
                if tail_target - self._encoded_frames <= math.ceil(self.fps * MAX_TIMELINE_GAP_SECONDS):
                    while self._encoded_frames < tail_target:
                        writer.write(previous)
                        self._encoded_frames += 1
        except Exception as exc:
            with self._condition:
                self._fail_locked(str(exc))
        finally:
            if writer is not None:
                try:
                    writer.close()
                except Exception as exc:
                    with self._condition:
                        self._error = self._error or str(exc)
            with self._condition:
                if self._flush_watchdog is not None:
                    self._flush_watchdog.cancel()
                    self._flush_watchdog = None
                if self._error is None and self._encoded_frames == 0:
                    self._error = "Recording contains no frames."
                if self._encoded_frames == 0:
                    self.path.unlink(missing_ok=True)
                self._queue.clear()
                self._pending_bytes = 0
                result = self._build_result(self._error)
                if result.size_bytes is None:
                    self.path.unlink(missing_ok=True)
                    if result.error is None:
                        result = self._build_result("Recording output file is missing or empty.")
                self._result = result
                self._finished.set()
            self._started.set()
            if self._on_finish is not None:
                try:
                    self._on_finish(result)
                except Exception as exc:
                    logger.warning("Recording finish callback failed (%s).", exc)


@dataclass
class _ReadyFile:
    recording_id: str
    path: Path
    filename: str
    size_bytes: int
    downloads_in_flight: int = 0
    delete_when_done: bool = False
    timer: threading.Timer | None = None


class RecordingFileManager:
    """Own at most one temporary recording file and delete it immediately after download or discard."""

    def __init__(self, directory: Path = RECORDING_TMP_DIR, ttl_seconds: float = READY_FILE_TTL_SECONDS):
        self.directory = Path(directory)
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._current: _ReadyFile | None = None

    def cleanup_directory(self) -> None:
        """Remove any leftover temporary files on startup or shutdown."""
        with self._lock:
            self._clear_locked()
        if not self.directory.is_dir():
            return
        for entry in self.directory.iterdir():
            if entry.is_file():
                try:
                    entry.unlink(missing_ok=True)
                except OSError:
                    pass

    def _unlink(self, path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Could not delete temporary recording %s (%s).", path.name, exc)

    def _clear_locked(self) -> None:
        entry = self._current
        if entry is None:
            return
        if entry.timer is not None:
            entry.timer.cancel()
            entry.timer = None
        self._current = None
        if entry.downloads_in_flight > 0:
            entry.delete_when_done = True
        else:
            self._unlink(entry.path)

    def register(self, result: RecordingResult) -> bool:
        if result.size_bytes is None or not result.path.is_file():
            return False
        with self._lock:
            self._clear_locked()
            entry = _ReadyFile(
                recording_id=result.recording_id,
                path=result.path,
                filename=result.filename,
                size_bytes=result.size_bytes,
            )
            if self.ttl_seconds > 0:
                timer = threading.Timer(self.ttl_seconds, self.discard, args=(result.recording_id,))
                timer.daemon = True
                timer.start()
                entry.timer = timer
            self._current = entry
            return True

    def clear_previous(self) -> None:
        with self._lock:
            self._clear_locked()

    def has_file(self, recording_id: str | None) -> bool:
        if not recording_id:
            return False
        with self._lock:
            entry = self._current
            return entry is not None and entry.recording_id == recording_id and entry.path.is_file()

    def acquire_download(self, recording_id: str) -> tuple[Path, str, Callable[[], None]] | None:
        with self._lock:
            entry = self._current
            if entry is None or entry.recording_id != recording_id or not entry.path.is_file():
                return None
            if entry.timer is not None:
                entry.timer.cancel()
                entry.timer = None
            entry.downloads_in_flight += 1
            entry.delete_when_done = True
            self._current = None

            def finish() -> None:
                with self._lock:
                    entry.downloads_in_flight = max(0, entry.downloads_in_flight - 1)
                    should_delete = entry.downloads_in_flight == 0 and entry.delete_when_done
                if should_delete:
                    self._unlink(entry.path)

            return entry.path, entry.filename, finish

    def discard(self, recording_id: str) -> bool:
        with self._lock:
            entry = self._current
            if entry is None or entry.recording_id != recording_id:
                return False
            self._clear_locked()
            return True
