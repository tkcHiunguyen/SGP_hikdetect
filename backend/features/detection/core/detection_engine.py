"""Minimal inspection engine calling placeholder paper-break and spot steps."""

from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter

import numpy as np

from .pipeline_steps import run_paper_break, run_spot_detection


@dataclass(frozen=True)
class ProcessingResult:
    image: np.ndarray
    elapsed_ms: float


class DetectEngine:
    def reset(self) -> None:
        """Reset live engine state before starting a new detection run."""

    def process(
        self,
        image: np.ndarray,
        *,
        roi: tuple[int, int, int, int] | None = None,
    ) -> ProcessingResult:
        del roi
        started = perf_counter()
        paper_image = run_paper_break(image)
        output_image = run_spot_detection(paper_image)
        elapsed_ms = (perf_counter() - started) * 1000
        return ProcessingResult(image=output_image, elapsed_ms=elapsed_ms)
