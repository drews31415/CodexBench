"""Exceptions raised by the scheduling library."""


class SchedError(Exception):
    """Base class for every scheduling error."""


class CronSyntaxError(SchedError, ValueError):
    """A cron expression or one of its fields cannot be parsed."""


class JobError(SchedError):
    """A job definition is invalid or refers to something unknown."""


class LockError(SchedError):
    """A lock operation was made by an owner that does not hold the lock."""


class BlackoutError(SchedError, ValueError):
    """A blackout window cannot be parsed."""
