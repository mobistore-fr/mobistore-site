"""Deterministic mission validation foundation."""
from dataclasses import dataclass

from .agents import get_agent
from .policy import is_agent_authorized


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
    for field_name in ("agent", "action", "objective"):
        value = getattr(mission, field_name)
        if not isinstance(value, str):
            raise TypeError(f"Mission {field_name} must be a string")
        if not value.strip():
            raise ValueError(f"Mission {field_name} cannot be empty")
    get_agent(mission.agent)
    if not is_agent_authorized(mission.agent, mission.action, approved=approved):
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
