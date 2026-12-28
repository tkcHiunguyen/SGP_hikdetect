"""Adjust exposure toward the mean gray of an acquired Mono8 image."""

import logging
from dataclasses import dataclass
from threading import Condition, Thread
from collections.abc import Callable

from .schemas import AppAutoExposureStatus, AutoExposureState

logger = logging.getLogger("uvicorn.hik")
SAMPLE_FRAME_INTERVAL = 10
GRAY_TOLERANCE = 5
MIN_EXPOSURE_US = 50.0
MAX_EXPOSURE_US = 10000.0


class AutoExposureWorker:
    """Process only the newest pending frame outside the camera acquisition thread."""

    def __init__(self, process: Callable[[object], None]):
        self._process = process
        self._ready = Condition()
        self._latest = None
        self._stopped = False
        self._worker = Thread(target=self._run, name="auto-exposure", daemon=True)

    def start(self) -> None:
        self._worker.start()

    def submit(self, frame: object) -> None:
        with self._ready:
            if self._stopped:
                return
            self._latest = frame
            self._ready.notify()

    def _run(self) -> None:
        while True:
            with self._ready:
                self._ready.wait_for(lambda: self._stopped or self._latest is not None)
                if self._stopped:
                    return
                frame = self._latest
                self._latest = None
            try:
                self._process(frame)
            except Exception as exc:
                logger.warning("Auto Exposure worker stopped processing a frame (%s).", exc)

    def stop(self) -> None:
        with self._ready:
            self._stopped = True
            self._latest = None
            self._ready.notify()
        if self._worker.ident is not None:
            self._worker.join()


@dataclass(slots=True)
class AutoExposure:
    enabled: bool = False
    target_gray: int = 110
    mean_gray: float | None = None
    exposure_us: float | None = None
    status: AutoExposureState = "off"
    frames: int = 0
    unchanged_write: tuple[float, float] | None = None

    def snapshot(self) -> AppAutoExposureStatus:
        return AppAutoExposureStatus(
            enabled=self.enabled, target_gray=self.target_gray, mean_gray=self.mean_gray,
            exposure_us=self.exposure_us, status=self.status,
        )

    def next_exposure(self, mean: float, current: float, minimum: float, maximum: float) -> tuple[float, AutoExposureState]:
        if abs(mean - self.target_gray) <= GRAY_TOLERANCE:
            return current, "stable"
        if mean < self.target_gray:
            if current >= maximum:
                return current, "limit"
            factor = min(1.10, self.target_gray / max(mean, 1.0))
        else:
            if current <= minimum:
                return current, "limit"
            factor = max(0.50 if mean >= self.target_gray + 40 else 0.85, self.target_gray / mean)
        return min(maximum, max(minimum, current * factor)), "adjusting"
