import pytest

from command_center import Mission, MissionCoordinator, MissionEngine, MissionStore
from command_center.dashboard import build_snapshot


def test_snapshot_summarizes_completed_and_blocked_missions(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite3")
    coordinator = MissionCoordinator(MissionEngine(), store)
    coordinator.run(Mission("research", "prepare_report", "Review supplier options"))
    coordinator.run(Mission("finance", "make_purchase", "Buy stock"))

    snapshot = build_snapshot(store)

    assert snapshot.total_runs == 2
    assert snapshot.completed_runs == 1
    assert snapshot.blocked_runs == 1
    assert snapshot.failed_runs == 0
    assert len(snapshot.recent_runs) == 2
    assert snapshot.recent_runs[0]["action"] == "make_purchase"


def test_snapshot_respects_recent_limit_without_mutating_store(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite3")
    coordinator = MissionCoordinator(MissionEngine(), store)
    for index in range(3):
        coordinator.run(Mission("research", "prepare_report", f"Report {index}"))

    snapshot = build_snapshot(store, recent_limit=2)

    assert snapshot.total_runs == 3
    assert len(snapshot.recent_runs) == 2
    assert store.count_by_status() == {"completed": 3}


def test_snapshot_rejects_non_store():
    with pytest.raises(TypeError, match="store must be a MissionStore"):
        build_snapshot(object())


def test_snapshot_propagates_invalid_history_limit(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite3")
    with pytest.raises(ValueError, match="limit must be an integer"):
        build_snapshot(store, recent_limit=0)


def test_dashboard_reports_pending_and_running_queue_counts(tmp_path):
    store = MissionStore(tmp_path / "queue-dashboard.sqlite3")
    store.enqueue(agent="research", action="prepare_report", objective="Pending")
    second = store.enqueue(agent="finance", action="prepare_report", objective="Running")
    claimed = store.claim_next()
    assert claimed["id"] == 1

    snapshot = build_snapshot(store)

    assert snapshot.pending_queue_items == 1
    assert snapshot.running_queue_items == 1
    assert snapshot.queue_counts_by_status == {"pending": 1, "running": 1}


def test_dashboard_exposes_notion_snapshot_metadata(tmp_path):
    store = MissionStore(tmp_path / "notion-dashboard.sqlite3")
    store.save_snapshot(
        source="tasks", synced_at="2026-12-25T01:00:00+00:00",
        partial=True, row_count=12, payload='{"rows":[]}',
    )

    snapshot = build_snapshot(store)

    assert snapshot.notion_snapshots["tasks"]["row_count"] == 12
    assert snapshot.notion_snapshots["tasks"]["partial"] == 1
