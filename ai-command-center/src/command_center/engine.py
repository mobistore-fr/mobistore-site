"""Safe mission engine with an explicit low-risk handler registry.

Sensitive and unknown actions are blocked. Every completed decision is written
to an optional append-only JSONL audit log.
"""
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .audit import record_event
from .orchestrator import Mission, MissionResult, validate_mission
from .policy import classify_action, RiskLevel

Handler = Callable[[Mission], str]


@dataclass(frozen=True)
class ExecutionResult:
    status: str
    message: str
    mission_result: MissionResult


def _prepare_report(mission: Mission) -> str:
    return f"Report task prepared: {mission.objective}"


class MissionEngine:
    def __init__(self, audit_path: str | Path | None = None) -> None:
        self._handlers: dict[str, Handler] = {
            "prepare_report": _prepare_report,
        }
        self._audit_path = audit_path

    @property
    def available_actions(self) -> tuple[str, ...]:
        """Return registered action names without exposing mutable handlers."""
        return tuple(sorted(self._handlers))

    def _audit(self, mission: Mission, status: str, message: str) -> None:
        if self._audit_path is not None:
            record_event(self._audit_path, {
                "agent": mission.agent,
                "action": mission.action,
                "objective": mission.objective,
                "status": status,
                "message": message,
            })

    def register_handler(self, action: str, handler: Handler) -> None:
        if not isinstance(action, str) or not action.strip():
            raise ValueError("Handler action must be a non-empty string")
        if not callable(handler):
            raise TypeError("Handler must be callable")
        if classify_action(action) is RiskLevel.SENSITIVE:
            raise ValueError("Sensitive or unreviewed actions cannot be registered in the safe engine")
        self._handlers[action] = handler

    def run(self, mission: Mission) -> ExecutionResult:
        checked = validate_mission(mission)
        if checked.status != "validated":
            self._audit(mission, checked.status, checked.message)
            return ExecutionResult(checked.status, checked.message, checked)
        if mission.action not in self._handlers:
            message = f"No safe handler is registered for action: {mission.action}"
            self._audit(mission, "unsupported", message)
            return ExecutionResult("unsupported", message, checked)
        try:
            message = self._handlers[mission.action](mission)
            if not isinstance(message, str):
                raise TypeError("Handler result must be a string")
            if not message.strip():
                raise ValueError("Handler result cannot be empty")
        except Exception as exc:
            message = f"Handler failed: {type(exc).__name__}"
            self._audit(mission, "failed", message)
            return ExecutionResult("failed", message, checked)
        self._audit(mission, "completed", message)
        return ExecutionResult("completed", message, checked)
