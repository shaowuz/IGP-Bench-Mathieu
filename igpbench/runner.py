"""Scheduler exceptions recognized by the frozen offline evaluator."""
from __future__ import annotations

class RunnerError(RuntimeError):
    pass

class ResourceLimitReached(RunnerError):
    """A configured run budget (``ResourceLimits``) is exhausted.

    ``limit`` names the budget: ``run_wall_time``, ``input_tokens``,
    ``output_tokens`` or ``cpu_time``.  ``BenchmarkRunner.run`` treats it as
    the end of the agent's work, not as a failure: the run is evaluated and
    the reason is persisted.
    """

    def __init__(self, limit: str, message: str) -> None:
        super().__init__(message)
        self.limit = limit

class GracefulStopRequested(RunnerError):
    """A user or scheduler requested a scoreable early stop."""

    def __init__(self, signal_name: str = "manual") -> None:
        super().__init__(f"graceful stop requested by {signal_name}")
        self.signal_name = signal_name
