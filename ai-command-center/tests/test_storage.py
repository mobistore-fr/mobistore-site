from command_center.storage import MissionStore


def test_mission_store_persists_and_reads(tmp_path):
    store = MissionStore(tmp_path / "state.sqlite3")
    run_id = store.save(
        agent="research",
        action="prepare_report",
        objective="Review suppliers",
        status="completed",
        result="Report prepared",
    )
    rows = store.recent()
    assert rows[0]["id"] == run_id
    assert rows[0]["objective"] == "Review suppliers"
    assert rows[0]["status"] == "completed"


def test_recent_rejects_invalid_limit(tmp_path):
    store = MissionStore(tmp_path / "state.sqlite3")
    try:
        store.recent(0)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid limit should raise ValueError")
