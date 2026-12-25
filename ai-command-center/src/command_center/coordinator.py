"""Application coordinator joining safe execution with durable mission history."""
from __future__ import annotations

from collections.abc import Iterable

from .engine import ExecutionResult, MissionEngine
from .orchestrator import Mission, MissionResult
from .storage import MissionStore


class MissionCoordinator:
    """Run missions through the policy-controlled engine and persist each outcome."""

    def __init__(self, engine: MissionEngine, store: MissionStore) -> None:
        if not isinstance(engine, MissionEngine):
            raise TypeError("engine must be a MissionEngine")
        if not isinstance(store, MissionStore):
            raise TypeError("store must be a MissionStore")
        self.engine = engine
        self.store = store

    def run(self, mission: Mission) -> ExecutionResult:
        try:
            result = self.engine.run(mission)
        except Exception as exc:
            message = f"Mission rejected: {type(exc).__name__}"
            checked = MissionResult("invalid", mission.agent, mission.action, message)
            result = ExecutionResult("failed", message, checked)
        self.store.save(
            agent=mission.agent,
            action=mission.action,
            objective=mission.objective,
            status=result.status,
            result=result.message,
        )
        return result

    def run_many(self, missions: Iterable[Mission]) -> list[ExecutionResult]:
        """Run a batch sequentially after validating its complete input shape."""
        batch = tuple(missions)
        if any(not isinstance(mission, Mission) for mission in batch):
            raise TypeError("all batch items must be Mission instances")
        return [self.run(mission) for mission in batch]

    def enqueue(self, mission: Mission) -> int:
        """Add a mission to the durable queue without executing it."""
        if not isinstance(mission, Mission):
            raise TypeError("mission must be a Mission instance")
        return self.store.enqueue(
            agent=mission.agent, action=mission.action, objective=mission.objective
        )

    def process_next(self) -> ExecutionResult | None:
        """Claim and execute at most one queued mission through the safe engine."""
        item = self.store.claim_next()
        if item is None:
            return None
        mission = Mission(item["agent"], item["action"], item["objective"])
        result = self.engine.run(mission)
        self.store.save(
            agent=mission.agent,
            action=mission.action,
            objective=mission.objective,
            status=result.status,
            result=result.message,
        )
        self.store.finish_queued(item["id"], status=result.status, result=result.message)
        return result

    def history(self, limit: int = 20) -> list[dict]:
        """Return newest mission outcomes first."""
        return self.store.recent(limit)
