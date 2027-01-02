"""Domain exceptions for camera spot detection."""


class DetectionConflictError(RuntimeError):
    """Raised when detection cannot run for the requested camera session or state."""


class DetectionParameterError(ValueError):
    """Raised when detection ROI or frame format is invalid."""


class DetectionUnavailableError(RuntimeError):
    """Raised with a safe public message when a backing dependency (e.g. MySQL) is unavailable."""
