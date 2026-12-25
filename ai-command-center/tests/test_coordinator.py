import pytest

from command_center.coordinator import MissionCoordinator
from command_center.engine import MissionEngine
from command_center.orchestrator import Mission
from command_center.storage import MissionStore


def test_coordinator_runs_and_persists_safe_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite3")
    coordinator = MissionCoordinator(MissionEngine(), store)

    result = coordinator.run(
        Mission("research", "prepare_report", "Assess supplier options")
    )

    assert result.status == "completed"
    history = coordinator.history()
    assert len(history) == 1
    assert history[0]["agent"] == "research"
    assert history[0]["action"] == "prepare_report"
    assert history[0]["status"] == "completed"


def test_coordinator_persists_blocked_sensitive_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite3")
    coordinator = MissionCoordinator(MissionEngine(), store)

    result = coordinator.run(
        Mission("commercial", "publish_listing", "Publish a product")
    )

    assert result.status == "approval_required"
    history = coordinator.history()
    assert len(history) == 1
    assert history[0]["status"] == "approval_required"


def test_coordinator_rejects_wrong_dependencies(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite3")
    with pytest.raises(TypeError, match="MissionEngine"):
        MissionCoordinator(object(), store)
    with pytest.raises(TypeError, match="MissionStore"):
        MissionCoordinator(MissionEngine(), object())


def test_coordinator_history_respects_store_limit(tmp_path):
    coordinator = MissionCoordinator(
        MissionEngine(), MissionStore(tmp_path / "missions.sqlite3")
    )
    for index in range(3):
        coordinator.run(
            Mission("research", "prepare_report", f"Report {index}")
        )
    assert len(coordinator.history(2)) == 2
    assert coordinator.history(1)[0]["objective"] == "Report 2"


def test_coordinator_runs_batch_in_order_and_persists_each_result(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite3")
    coordinator = MissionCoordinator(MissionEngine(), store)
    results = coordinator.run_many([
        Mission("research", "prepare_report", "First"),
        Mission("finance", "prepare_report", "Second"),
    ])

    assert [result.status for result in results] == ["completed", "completed"]
    assert [item["objective"] for item in coordinator.history()] == ["Second", "First"]


def test_coordinator_validates_batch_before_running_any_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite3")
    coordinator = MissionCoordinator(MissionEngine(), store)

    with pytest.raises(TypeError, match="all batch items"):
        coordinator.run_many([
            Mission("research", "prepare_report", "Valid"),
            object(),
        ])

    assert coordinator.history() == []


def test_coordinator_accepts_empty_batch(tmp_path):
    coordinator = MissionCoordinator(
        MissionEngine(), MissionStore(tmp_path / "missions.sqlite3")
    )
    assert coordinator.run_many([]) == []


def test_coordinator_processes_queued_safe_mission_and_records_history(tmp_path):
    store = MissionStore(tmp_path / "queue.sqlite3")
    coordinator = MissionCoordinator(MissionEngine(), store)
    queue_id = coordinator.enqueue(
        Mission("research", "prepare_report", "Review supplier options")
    )

    result = coordinator.process_next()

    assert result.status == "completed"
    assert coordinator.history()[0]["objective"] == "Review supplier options"
    assert store.queue_items(status="completed")[0]["id"] == queue_id


def test_coordinator_blocks_sensitive_queued_mission_without_side_effect(tmp_path):
    store = MissionStore(tmp_path / "queue.sqlite3")
    coordinator = MissionCoordinator(MissionEngine(), store)
    coordinator.enqueue(Mission("commercial", "make_purchase", "Buy stock"))

    result = coordinator.process_next()

    assert result.status == "approval_required"
    assert store.queue_items(status="approval_required")[0]["result"]
    assert coordinator.process_next() is None


def test_coordinator_does_not_execute_invalid_queue_mission(tmp_path):
    store = MissionStore(tmp_path / "queue.sqlite3")
    store.enqueue(agent="unknown", action="prepare_report", objective="Invalid agent")
    coordinator = MissionCoordinator(MissionEngine(), store)

    result = coordinator.process_next()

    assert result.status == "failed"
    assert "KeyError" in result.message
    assert store.queue_items(status="failed")
    assert coordinator.process_next() is None
