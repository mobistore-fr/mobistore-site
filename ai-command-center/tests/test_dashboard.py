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
