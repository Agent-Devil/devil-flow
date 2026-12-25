"""Error classes. Every step failure is put in one of three classes, which decides what happens next.

transient  -> retried with exponential backoff and jitter; counts toward the connector's circuit breaker
data       -> never retried; the step waits for a person (bad GSTIN, totals that don't add up)
permanent  -> never retried; the case is blocked and the ops team is alerted (bad credentials, policy breach)

Any other exception raised by a step is treated as transient for read/write steps and permanent for
pure steps (a bug in a pure step will not fix itself by running again). Money steps never retry.
"""


class StepError(Exception):
    kind = "transient"
    unsure = False  # a change was asked for, it may have happened, and only a person can find out

    def __init__(self, message: str, **details):
        super().__init__(message)
        self.message = message
        self.details = details


class TransientError(StepError):
    kind = "transient"


class DataError(StepError):
    kind = "data"


class PermanentError(StepError):
    kind = "permanent"


class Suspend(Exception):
    """Raised (or returned) by a step that must wait for a person or an outside event."""

    def __init__(self, reason: str, **details):
        super().__init__(reason)
        self.reason = reason
        self.details = details


class TenantBreach(Exception):
    """Code working for one client tried to touch another client's data. Always a bug or an attack, never retried."""


class AccessDenied(Exception):
    """A logged-in person asked for something their role, or this approval, does not allow."""


class FlowInvalid(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("flow is not valid:\n- " + "\n- ".join(problems))
        self.problems = problems


class ApprovalError(Exception):
    """A decision that cannot be accepted: bad signature, wrong person, maker approving own work, too late."""
