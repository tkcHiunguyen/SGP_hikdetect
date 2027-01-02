"""One capture thread and a single replaceable frame per acquisition session."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from threading import Condition, Event, Lock, Thread
from time import monotonic_ns

logger = logging.getLogger("uvicorn.hik")
STARTUP_TIMEOUT_SECONDS = 1
FRAME_WAIT_TIMEOUT_SECONDS = 1


@dataclass(frozen=True, slots=True)
class Frame:
    frame_index: int
    captured_at_unix_ms: int
    width: int
    height: int
    pixel_format: str
    pixels: bytes
    fps: float | None = None
    exposure_us: float | None = None
    gain_db: float | None = None
    bandwidth_mbps: float | None = None


class StreamRuntime:
    def __init__(self, device_id: str, read: Callable[[Event], Frame | None]):
        self.device_id = device_id
        self.epoch = monotonic_ns() // 1000
        self._ready = Condition()
        self._sink_lock = Lock()
        self._frame_sinks: dict[str, Callable[[Frame], None]] = {}
        self._stopped = Event()
        self._first_read_done = Event()
        self._error: Exception | None = None
        self._latest: Frame | None = None
        self._revision = 0
        self._worker = Thread(target=self._capture, args=(read,), name="mvs-acquisition", daemon=True)

    @property
    def running(self) -> bool:
        return not self._stopped.is_set()

    def latest_frame(self) -> Frame | None:
        with self._ready:
            return self._latest if self.running else None

    def current_revision(self) -> int:
        with self._ready:
            return self._revision

    def add_frame_sink(self, name: str, sink: Callable[[Frame], None]) -> None:
        with self._sink_lock:
            self._frame_sinks[name] = sink

    def remove_frame_sink(self, name: str) -> None:
        with self._sink_lock:
            self._frame_sinks.pop(name, None)

    def set_frame_sink(self, sink: Callable[[Frame], None] | None) -> None:
        if sink is None:
            self.remove_frame_sink("default")
        else:
            self.add_frame_sink("default", sink)

    def start(self) -> None:
        self._worker.start()
        # A normal SDK no-data result also confirms the reader is working.
        if not self._first_read_done.wait(timeout=STARTUP_TIMEOUT_SECONDS):
            raise RuntimeError("Camera acquisition startup timed out")
        if self._error is not None:
            raise RuntimeError("Camera acquisition failed") from self._error
        if not self.running:
            raise RuntimeError("Camera acquisition stopped during startup")

    def _capture(self, read: Callable[[Event], Frame | None]) -> None:
        try:
            while self.running:
                frame = read(self._first_read_done)
                if frame is not None:
                    with self._ready:
                        self._latest = frame
                        self._revision += 1
                        self._ready.notify_all()
                    with self._sink_lock:
                        sinks = tuple(self._frame_sinks.items())
                    for sink_name, sink in sinks:
                        try:
                            sink(frame)
                        except Exception as exc:
                            logger.warning("Frame sink '%s' failed (%s).", sink_name, exc)
                if not self._first_read_done.is_set():
                    self._first_read_done.set()
        except Exception as exc:
            self._error = exc
            logger.error("Camera acquisition stopped (%s).", exc)
        finally:
            with self._ready:
                self._stopped.set()
                self._latest = None
                self._ready.notify_all()
            with self._sink_lock:
                self._frame_sinks.clear()
            self._first_read_done.set()

    def wait_next(self, after: int) -> tuple[int, Frame | None]:
        with self._ready:
            self._ready.wait_for(
                lambda: not self.running or self._revision > after,
                timeout=FRAME_WAIT_TIMEOUT_SECONDS,
            )
            frame = self._latest if self.running and self._revision > after else None
            return self._revision, frame

    def stop(self) -> None:
        self._stopped.set()
        # A read has a finite SDK timeout. Never destroy a handle still used by the worker.
        if self._worker.ident is not None:
            self._worker.join()
