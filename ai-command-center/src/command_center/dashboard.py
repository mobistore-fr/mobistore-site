"""Read-only operational snapshot for a command-center dashboard."""
from dataclasses import dataclass
from typing import Any

from .storage import MissionStore


@dataclass(frozen=True)
class CommandCenterSnapshot:
    """Consistent presentation model assembled from local mission history."""

    total_runs: int
    counts_by_status: dict[str, int]
    queue_counts_by_status: dict[str, int]
    notion_snapshots: dict[str, dict[str, Any]]
    recent_runs: tuple[dict[str, Any], ...]

    @property
    def pending_queue_items(self) -> int:
        return self.queue_counts_by_status.get("pending", 0)

    @property
    def running_queue_items(self) -> int:
        return self.queue_counts_by_status.get("running", 0)

    @property
    def completed_runs(self) -> int:
        return self.counts_by_status.get("completed", 0)

    @property
    def blocked_runs(self) -> int:
        return sum(
            count
            for status, count in self.counts_by_status.items()
            if status in {"approval_required", "unsupported"}
        )

    @property
    def failed_runs(self) -> int:
        return self.counts_by_status.get("failed", 0)


def build_snapshot(store: MissionStore, *, recent_limit: int = 20) -> CommandCenterSnapshot:
    """Build a read-only dashboard snapshot; never executes or changes missions."""
    if not isinstance(store, MissionStore):
        raise TypeError("store must be a MissionStore")
    counts = store.count_by_status()
    queue_counts = store.count_queue_by_status()
    snapshots = store.latest_snapshots()
    recent = store.recent(recent_limit)
    return CommandCenterSnapshot(
        total_runs=sum(counts.values()),
        counts_by_status=counts,
        queue_counts_by_status=queue_counts,
        notion_snapshots=snapshots,
        recent_runs=tuple(recent),
    )
