"""Domain exceptions for camera spot detection."""


class DetectionConflictError(RuntimeError):
    """Raised when detection cannot run for the requested camera session or state."""


class DetectionParameterError(ValueError):
    """Raised when detection settings, ROI, or background reference are invalid."""


class DetectionNotFoundError(LookupError):
    """Raised when a requested detection result or artifact is unavailable."""
