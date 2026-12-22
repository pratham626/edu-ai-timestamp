class EduStampError(Exception):
    """Base application exception."""

    def __init__(self, message: str, code: str = "EDUSTAMP_ERROR"):
        super().__init__(message)
        self.message = message
        self.code = code


class ConfigurationRequirementError(EduStampError):
    """Raised when a required local tool or binary (e.g. FFmpeg, faster-whisper) is missing."""

    def __init__(self, provider: str, requirement: str, stage: str):
        msg = (
            f"Local configuration required for {stage} ({provider}): {requirement}."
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


class LocalOnlyPolicyError(EduStampError):
    """Raised when any cloud AI provider or non-localhost AI endpoint is requested."""

    def __init__(self, message: str):
        super().__init__(message, code="LOCAL_ONLY_POLICY_VIOLATION")
