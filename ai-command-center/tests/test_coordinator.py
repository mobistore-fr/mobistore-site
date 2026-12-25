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
