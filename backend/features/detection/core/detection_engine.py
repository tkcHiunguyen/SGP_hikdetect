"""Inspection engine wired with placeholder paper-break and spot-detection steps."""

from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter

import numpy as np

from .pipeline_steps import run_paper_break, run_spot_detection
from .settings import DetectionSettings


@dataclass(frozen=True)
class ProcessingResult:
    image: np.ndarray
    metrics: dict
    paper_mask: np.ndarray | None
    elapsed_ms: float
    paper_flattened: np.ndarray | None = None
    defects: tuple[dict, ...] = ()
    spot_mask: np.ndarray | None = None
    spot_stages: tuple[tuple[str, np.ndarray], ...] = ()
    paper_resized: np.ndarray | None = None


class DetectEngine:
    def __init__(self) -> None:
        self._context = None
        self._frame_index: int | None = None
        self._last_result: ProcessingResult | None = None
        self._settings_key: tuple | None = None

    def process(
        self,
        image: np.ndarray,
        *,
        roi: tuple[int, int, int, int] | None = None,
        reference: dict | None = None,
        context: tuple | None = None,
        frame_index: int | None = None,
        settings: DetectionSettings | None = None,
        min_area: int = 20,
        max_area: int = 15000,
        max_spots: int = 10,
        live: bool = True,
        looped: bool = False,
    ) -> ProcessingResult:
        del reference
        active_settings = settings or DetectionSettings()
        settings_key = (active_settings, min_area, max_area, max_spots, live)
        should_reset = (
            context != self._context
            or settings_key != self._settings_key
            or (looped and frame_index != self._frame_index)
            or (self._frame_index is not None and frame_index is not None and frame_index < self._frame_index)
        )
        if should_reset:
            self._last_result = None
        self._settings_key = settings_key
        if (
            self._last_result is not None
            and context == self._context
            and frame_index is not None
            and frame_index == self._frame_index
        ):
            return self._last_result
        self._context, self._frame_index = context, frame_index

        started = perf_counter()
        paper_image = run_paper_break(image)
        paper_ms = (perf_counter() - started) * 1000

        spot_started = perf_counter()
        spot_image = run_spot_detection(paper_image)
        spot_ms = (perf_counter() - spot_started) * 1000

        metrics = dict(
            inspection_valid=True,
            inspection_state="INSPECTED",
            inspection_roi=list(roi) if roi is not None else None,
            paper_state="PAPER_PRESENT",
            paper_candidate=False,
            paper_allow_downstream=True,
            paper_method="placeholder",
            spot_method="placeholder",
            spot_engine_enabled=True,
            paper_elapsed_ms=paper_ms,
            spot_elapsed_ms=spot_ms,
            temporal_applied=False,
            temporal_confirmed=0,
            temporal_pending=0,
            accepted=0,
            spot_limit=max_spots,
        )
        result = ProcessingResult(
            image,
            metrics,
            paper_mask=None,
            elapsed_ms=(perf_counter() - started) * 1000,
            defects=(),
            spot_mask=None,
            spot_stages=(("paper_break", paper_image), ("spot_mask", spot_image)),
        )
        self._last_result = result
        return result
