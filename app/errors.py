"""Application errors, in application terms.

This module knows nothing about HTTP. The API layer maps each error to a status
code later, so a CLI can explain the same failures differently.
"""


class JobPilotError(Exception):
    """Base class for failures the application expects and can explain."""


class ConfigurationError(JobPilotError):
    """Local configuration is missing or rejected before any provider call."""


class ProviderUnavailableError(JobPilotError):
    """The configured model provider could not serve the request right now."""


class ApprovalPendingError(JobPilotError):
    """The thread is paused on a proposed write and needs a decision."""


class NoPendingApprovalError(JobPilotError):
    """A decision arrived for a thread that is not waiting for one."""


class ThreadNotFoundError(JobPilotError):
    """The thread id was never issued, or its checkpoint is gone."""


class ApplicationNotFoundError(JobPilotError):
    """No tracker row exists for this job id."""


class InvalidStatusError(JobPilotError):
    """The requested tracker status is not one of the allowed values."""


class MemoryNotFoundError(JobPilotError):
    """No stored fact exists for this key."""


class InvalidDecisionsError(JobPilotError):
    """The decision does not match the pending action."""


class UnauthorizedError(JobPilotError):
    """The caller did not present the configured API key."""


class DocumentRejectedError(JobPilotError):
    """The uploaded file is not plain text within the size limit."""


class RateLimitError(JobPilotError):
    """This client sent more requests than the per-minute budget allows."""


class UnknownToolError(JobPilotError):
    """A tool name is not in the READ or WRITE registry."""

    def __init__(self, name: str) -> None:
        """Store the rejected tool name without treating it as a secret."""
        # השם הוא מזהה כלי, לא סוד, ולכן מותר שיופיע בהודעה
        self.name = name
        super().__init__(f"unknown tool: {name}")
