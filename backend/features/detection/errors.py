"""Domain exceptions for camera spot detection."""


class DetectionConflictError(RuntimeError):
    """Raised when detection cannot run for the requested camera session or state."""


class DetectionParameterError(ValueError):
    """Raised when detection ROI or frame format is invalid."""
