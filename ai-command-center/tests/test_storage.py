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


import pytest


@pytest.mark.parametrize("field_name", ["agent", "action", "objective", "status", "result"])
@pytest.mark.parametrize("invalid_value", [None, 42, ["invalid"]])
def test_save_rejects_non_string_fields(tmp_path, field_name, invalid_value):
    store = MissionStore(tmp_path / "state.sqlite3")
    values = {
        "agent": "research",
        "action": "prepare_report",
        "objective": "Review suppliers",
        "status": "completed",
        "result": "Report prepared",
    }
    values[field_name] = invalid_value
    with pytest.raises(TypeError, match=f"{field_name} must be a string"):
        store.save(**values)


@pytest.mark.parametrize("field_name", ["agent", "action", "objective", "status", "result"])
def test_save_rejects_blank_fields(tmp_path, field_name):
    store = MissionStore(tmp_path / "state.sqlite3")
    values = {
        "agent": "research",
        "action": "prepare_report",
        "objective": "Review suppliers",
        "status": "completed",
        "result": "Report prepared",
    }
    values[field_name] = "  "
    with pytest.raises(ValueError, match=f"{field_name} cannot be empty"):
        store.save(**values)


@pytest.mark.parametrize("limit", [True, 1.5, "5", None])
def test_recent_rejects_non_integer_limits(tmp_path, limit):
    store = MissionStore(tmp_path / "state.sqlite3")
    with pytest.raises(ValueError, match="integer"):
        store.recent(limit)


import pytest


@pytest.mark.parametrize("limit", [True, 1.5, "10", None])
def test_recent_rejects_non_integer_limit(tmp_path, limit):
    store = MissionStore(tmp_path / "state.sqlite3")
    with pytest.raises(ValueError, match="integer between 1 and 100"):
        store.recent(limit)
