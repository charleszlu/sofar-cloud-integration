"""Custom exceptions for SofarCloud API client"""


class SofarCloudError(Exception):
    """Base exception for SofarCloud API errors"""

    def __init__(self, message: str, code: str = None, trace_id: str = None):
        super().__init__(message)
        self.code = code
        self.trace_id = trace_id


class AuthenticationError(SofarCloudError):
    """Raised when authentication fails"""

    pass


class DeviceNotFoundError(SofarCloudError):
    """Raised when a device is not found"""

    pass


class RateLimitError(SofarCloudError):
    """Raised when rate limit is exceeded (3 requests per second)"""

    pass


class DeviceOfflineError(SofarCloudError):
    """Raised when trying to interact with an offline device"""

    pass


class ValidationError(SofarCloudError):
    """Raised when request validation fails"""

    pass
