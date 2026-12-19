class EduStampError(Exception):
    """Base application exception."""

    def __init__(self, message: str, code: str = "EDUSTAMP_ERROR"):
        super().__init__(message)
        self.message = message
        self.code = code


class ConfigurationRequirementError(EduStampError):
    """Raised when a required external AI provider, API key, or binary is missing."""

    def __init__(self, provider: str, requirement: str, stage: str):
        msg = (
            f"Configuration required for {stage} ({provider}): {requirement}. "
            "Configure this in Settings or environment variables (.env)."
        )
        super().__init__(msg, code="CONFIGURATION_REQUIRED")
        self.provider = provider
        self.requirement = requirement
        self.stage = stage


class MediaProcessingError(EduStampError):
    """Raised when FFmpeg, OpenCV, or PySceneDetect fails on a media file."""

    def __init__(self, message: str):
        super().__init__(message, code="MEDIA_PROCESSING_ERROR")


class ValidationError(EduStampError):
    """Raised when timeline or file validation fails."""

    def __init__(self, message: str):
        super().__init__(message, code="VALIDATION_ERROR")


class RateLimitError(EduStampError):
    """Raised when an external AI provider returns a rate-limit error."""

    def __init__(self, provider: str, retry_after: float = 10.0):
        super().__init__(
            f"Rate limit exceeded for provider '{provider}'. Retry after {retry_after}s.",
            code="RATE_LIMIT_EXCEEDED",
        )
        self.provider = provider
        self.retry_after = retry_after
