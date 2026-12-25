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


def test_queue_persists_pending_and_atomically_claims_oldest(tmp_path):
    store = MissionStore(tmp_path / "queue.sqlite3")
    first = store.enqueue(agent="research", action="prepare_report", objective="First")
    second = store.enqueue(agent="finance", action="prepare_report", objective="Second")

    claimed = store.claim_next()

    assert claimed["id"] == first
    assert claimed["status"] == "running"
    assert store.claim_next()["id"] == second
    assert store.claim_next() is None


def test_queue_finishes_only_running_items(tmp_path):
    store = MissionStore(tmp_path / "queue.sqlite3")
    queue_id = store.enqueue(agent="research", action="prepare_report", objective="Review")

    assert store.finish_queued(queue_id, status="completed", result="Done") is False
    store.claim_next()
    assert store.finish_queued(queue_id, status="completed", result="Done") is True
    assert store.queue_items(status="completed")[0]["result"] == "Done"
    assert store.finish_queued(queue_id, status="completed", result="Again") is False


def test_queue_rejects_invalid_status_and_id(tmp_path):
    store = MissionStore(tmp_path / "queue.sqlite3")
    queue_id = store.enqueue(agent="research", action="prepare_report", objective="Review")
    store.claim_next()
    with pytest.raises(ValueError, match="terminal queue status"):
        store.finish_queued(queue_id, status="pending", result="Not terminal")
    with pytest.raises(ValueError, match="positive integer"):
        store.finish_queued(True, status="completed", result="Invalid id")


def test_queue_filters_and_validates_limits(tmp_path):
    store = MissionStore(tmp_path / "queue.sqlite3")
    store.enqueue(agent="research", action="prepare_report", objective="Review")
    assert len(store.queue_items(status="pending")) == 1
    with pytest.raises(ValueError, match="invalid queue status"):
        store.queue_items(status="unknown")
    with pytest.raises(ValueError, match="integer"):
        store.queue_items(limit=True)


def test_queue_requeues_abandoned_running_items(tmp_path):
    import sqlite3

    store = MissionStore(tmp_path / "recovery.sqlite3")
    queue_id = store.enqueue(agent="research", action="prepare_report", objective="Recover")
    store.claim_next()
    with sqlite3.connect(store.path) as db:
        db.execute(
            "UPDATE mission_queue SET updated_at = ? WHERE id = ?",
            ("2000-01-01T00:00:00+00:00", queue_id),
        )

    assert store.requeue_stale(older_than_seconds=60) == 1
    assert store.queue_items(status="pending")[0]["id"] == queue_id
    assert store.claim_next()["id"] == queue_id


@pytest.mark.parametrize("age", [0, -1, True, 1.5])
def test_queue_recovery_rejects_invalid_age(tmp_path, age):
    store = MissionStore(tmp_path / "recovery-validation.sqlite3")
    with pytest.raises(ValueError, match="positive integer"):
        store.requeue_stale(older_than_seconds=age)


def test_store_persists_latest_structured_snapshot_per_source(tmp_path):
    store = MissionStore(tmp_path / "snapshots.sqlite3")
    store.save_snapshot(
        source="tasks", synced_at="2026-12-25T00:00:00+00:00",
        partial=False, row_count=2, payload='{"rows":[1,2]}',
    )
    store.save_snapshot(
        source="tasks", synced_at="2026-12-25T01:00:00+00:00",
        partial=True, row_count=3, payload='{"rows":[1,2,3]}',
    )
    store.save_snapshot(
        source="projects", synced_at="2026-12-25T01:00:00+00:00",
        partial=False, row_count=1, payload='{"rows":[1]}',
    )

    latest = store.latest_snapshots()

    assert set(latest) == {"tasks", "projects"}
    assert latest["tasks"]["row_count"] == 3
    assert latest["tasks"]["partial"] == 1
    assert latest["projects"]["row_count"] == 1


def test_snapshot_store_validates_metadata(tmp_path):
    store = MissionStore(tmp_path / "snapshots-validation.sqlite3")
    with pytest.raises(TypeError, match="partial"):
        store.save_snapshot(
            source="tasks", synced_at="now", partial=1,
            row_count=1, payload="{}",
        )
    with pytest.raises(ValueError, match="row_count"):
        store.save_snapshot(
            source="tasks", synced_at="now", partial=False,
            row_count=-1, payload="{}",
        )



def test_conversation_history_is_persistent_and_isolated_by_session(tmp_path):
    store = MissionStore(tmp_path / "conversations.sqlite3")
    store.add_conversation_message(session_id="session-a", role="user", content="Bonjour")
    store.add_conversation_message(session_id="session-a", role="assistant", content="Bonjour !")
    store.add_conversation_message(session_id="session-b", role="user", content="Autre session")

    history = MissionStore(tmp_path / "conversations.sqlite3").conversation_history(
        session_id="session-a"
    )
    assert [item["role"] for item in history] == ["user", "assistant"]
    assert [item["content"] for item in history] == ["Bonjour", "Bonjour !"]


def test_conversation_history_returns_latest_messages_in_chronological_order(tmp_path):
    store = MissionStore(tmp_path / "conversations-window.sqlite3")
    for number in range(5):
        store.add_conversation_message(
            session_id="s", role="user", content=f"message-{number}"
        )
    history = store.conversation_history(session_id="s", limit=2)
    assert [item["content"] for item in history] == ["message-3", "message-4"]


@pytest.mark.parametrize("role", ["system", "developer", "tool", "", None])
def test_conversation_rejects_untrusted_roles(tmp_path, role):
    store = MissionStore(tmp_path / "conversations-validation.sqlite3")
    with pytest.raises(ValueError, match="role"):
        store.add_conversation_message(session_id="s", role=role, content="hello")


def test_conversation_rejects_invalid_session_and_oversized_content(tmp_path):
    store = MissionStore(tmp_path / "conversations-validation.sqlite3")
    with pytest.raises(ValueError, match="session_id"):
        store.conversation_history(session_id="")
    with pytest.raises(ValueError, match="20000"):
        store.add_conversation_message(
            session_id="s", role="user", content="x" * 20001
        )



def test_conversation_messages_are_isolated_by_owner(tmp_path):
    store = MissionStore(tmp_path / "owner-isolation.sqlite3")
    store.add_conversation_message(
        owner_id="owner-a", session_id="shared-session", role="user", content="private A"
    )
    store.add_conversation_message(
        owner_id="owner-b", session_id="shared-session", role="user", content="private B"
    )

    assert [m["content"] for m in store.conversation_history(
        owner_id="owner-a", session_id="shared-session"
    )] == ["private A"]
    assert [m["content"] for m in store.conversation_history(
        owner_id="owner-b", session_id="shared-session"
    )] == ["private B"]
    assert store.delete_conversation(
        owner_id="owner-a", session_id="shared-session"
    ) == 1
    assert [m["content"] for m in store.conversation_history(
        owner_id="owner-b", session_id="shared-session"
    )] == ["private B"]


def test_existing_conversation_database_migrates_to_local_owner(tmp_path):
    import sqlite3

    path = tmp_path / "legacy-conversations.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TABLE conversation_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
            content TEXT NOT NULL
        )""")
        db.execute(
            "INSERT INTO conversation_messages(session_id, created_at, role, content) VALUES (?, ?, ?, ?)",
            ("legacy-session", "2026-01-01T00:00:00+00:00", "user", "keep me"),
        )

    store = MissionStore(path)
    history = store.conversation_history(
        owner_id="local-owner", session_id="legacy-session"
    )
    assert len(history) == 1
    assert history[0]["content"] == "keep me"
    assert store.conversation_history(
        owner_id="someone-else", session_id="legacy-session"
    ) == []
