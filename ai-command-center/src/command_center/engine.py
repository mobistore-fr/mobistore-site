"""Safe mission engine with an explicit low-risk handler registry.

This engine never performs external or irreversible actions. Sensitive actions
remain blocked even when a mission has been approved; they require a separate,
purpose-built integration and confirmation flow.
"""
from collections.abc import Callable
from dataclasses import dataclass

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
    def __init__(self) -> None:
        self._handlers: dict[str, Handler] = {
            "prepare_report": _prepare_report,
        }

    def register_handler(self, action: str, handler: Handler) -> None:
        if classify_action(action) is RiskLevel.SENSITIVE:
            raise ValueError("Sensitive actions cannot be registered in the safe engine")
        self._handlers[action] = handler

    def run(self, mission: Mission) -> ExecutionResult:
        checked = validate_mission(mission)
        if checked.status != "validated":
            return ExecutionResult(checked.status, checked.message, checked)
        if mission.action not in self._handlers:
            return ExecutionResult(
                "unsupported",
                f"No safe handler is registered for action: {mission.action}",
                checked,
            )
        message = self._handlers[mission.action](mission)
        return ExecutionResult("completed", message, checked)
