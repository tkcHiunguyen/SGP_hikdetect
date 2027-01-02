"""Pipeline step helpers for paper-break and spot-detection stages."""

from __future__ import annotations

import numpy as np


def run_spot_detection(image: np.ndarray) -> np.ndarray:
    """Pass-through placeholder for the spot-detection step."""
    # Attach the spot-detection algorithm here.
    return image
