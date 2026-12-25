"""Deterministic mission validation foundation."""
from dataclasses import dataclass

from .agents import get_agent
from .policy import is_authorized


@dataclass(frozen=True)
class Mission:
    agent: str
    action: str
    objective: str


@dataclass(frozen=True)
class MissionResult:
    status: str
    agent: str
    action: str
    message: str


def validate_mission(mission: Mission, *, approved: bool = False) -> MissionResult:
    if not isinstance(mission, Mission):
        raise TypeError("mission must be a Mission instance")
    if not mission.agent.strip():
        raise ValueError("Mission agent cannot be empty")
    if not mission.action.strip():
        raise ValueError("Mission action cannot be empty")
    if not mission.objective.strip():
        raise ValueError("Mission objective cannot be empty")
    get_agent(mission.agent)
    if not is_authorized(mission.action, approved=approved):
        return MissionResult(
            "approval_required",
            mission.agent,
            mission.action,
            "Explicit approval required; nothing was executed.",
        )
    return MissionResult(
        "validated",
        mission.agent,
        mission.action,
        "Mission validated; no external action was executed.",
    )
