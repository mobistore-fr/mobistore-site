"""Application coordinator joining safe execution with durable mission history."""
from __future__ import annotations

from collections.abc import Iterable

from .engine import ExecutionResult, MissionEngine
from .orchestrator import Mission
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
        result = self.engine.run(mission)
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

    def history(self, limit: int = 20) -> list[dict]:
        """Return newest mission outcomes first."""
        return self.store.recent(limit)
