"""Inspection engine coordinating PaperBreakGuard and downstream spot detection."""

from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter

import numpy as np

from .paper_break import PaperBreakGuard, PaperBreakResult, PaperCheckSettings, PaperReferenceSample
from .pipeline_steps import run_spot_detection


@dataclass(frozen=True)
class ProcessingResult:
    image: np.ndarray
    elapsed_ms: float
    paper: PaperBreakResult | None = None


class DetectEngine:
    def __init__(self, paper_settings: PaperCheckSettings | None = None) -> None:
        self.paper_guard = PaperBreakGuard(paper_settings)

    def configure_paper(self, settings: PaperCheckSettings) -> bool:
        """Update PaperBreakGuard settings and return True if state was reset."""
        return self.paper_guard.configure(settings)

    def reset(self) -> None:
        """Reset live engine state before starting a new detection run."""
        self.paper_guard.reset()

    def process(
        self,
        image: np.ndarray,
        *,
        roi: tuple[int, int, int, int] | None = None,
        paper_reference: PaperReferenceSample | None = None,
        paper_settings: PaperCheckSettings | None = None,
    ) -> ProcessingResult:
        if paper_settings is not None:
            self.paper_guard.configure(paper_settings)
        started = perf_counter()
        paper = self.paper_guard.process(image, roi, paper_reference)
        output_image = run_spot_detection(image) if paper.allow_downstream else image
        elapsed_ms = (perf_counter() - started) * 1000
        return ProcessingResult(image=output_image, elapsed_ms=elapsed_ms, paper=paper)
