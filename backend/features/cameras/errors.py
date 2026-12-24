"""Camera domain errors translated by the HTTP controller."""


class CameraNotFoundError(Exception):
    """The requested camera is absent from the latest discovery snapshot."""


class CameraConflictError(Exception):
    """The request conflicts with the current camera state."""


class CameraParameterError(Exception):
    """The requested value is outside the camera's current limits."""


class MvsCleanupError(RuntimeError):
    """MVS cleanup attempted every native release step but one or more failed."""


class RebootCleanupError(MvsCleanupError):
    """DeviceReset was accepted, but the SDK handle still needs releasing."""
