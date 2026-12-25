import json

from command_center.coordinator import MissionCoordinator
from command_center.engine import MissionEngine
from command_center.orchestrator import Mission
from command_center.storage import MissionStore
from command_center.worker import main, process_one


def test_worker_processes_one_pending_mission_and_audits(tmp_path):
    database = tmp_path / "worker.sqlite3"
    audit = tmp_path / "audit.jsonl"
    coordinator = MissionCoordinator(MissionEngine(), MissionStore(database))
    coordinator.enqueue(Mission("research", "prepare_report", "Worker task"))
    coordinator.enqueue(Mission("research", "prepare_report", "Leave for later"))

    result = process_one(str(database), str(audit))

    assert result["processed"] is True
    assert result["status"] == "completed"
    assert len(audit.read_text(encoding="utf-8").splitlines()) == 1
    assert len(MissionStore(database).queue_items(status="pending")) == 1


def test_worker_is_idle_when_queue_is_empty(tmp_path):
    result = process_one(str(tmp_path / "empty.sqlite3"))
    assert result == {
        "processed": False,
        "status": "idle",
        "message": "No pending mission.",
    }


def test_worker_cli_prints_json(tmp_path, capsys):
    database = tmp_path / "cli-worker.sqlite3"
    coordinator = MissionCoordinator(MissionEngine(), MissionStore(database))
    coordinator.enqueue(Mission("research", "prepare_report", "CLI worker"))

    code = main(["--database", str(database), "--audit-log", str(tmp_path / "audit.jsonl")])

    output = json.loads(capsys.readouterr().out)
    assert code == 0
    assert output["processed"] is True


def test_worker_polling_runs_requested_cycles_without_real_sleep(monkeypatch, capsys):
    import command_center.worker as worker

    calls = []
    monkeypatch.setattr(
        worker,
        "process_one",
        lambda database, audit_log: calls.append((database, audit_log)) or {
            "processed": False, "status": "idle", "message": "No pending mission."
        },
    )
    monkeypatch.setattr(worker.time, "sleep", lambda seconds: None)

    cycles = worker.run_polling(
        "queue.sqlite3", "audit.jsonl", poll_seconds=5, max_cycles=3
    )

    assert cycles == 3
    assert len(calls) == 3
    assert capsys.readouterr().out.count('"status": "idle"') == 3


def test_worker_polling_rejects_invalid_interval():
    import pytest
    from command_center.worker import run_polling

    with pytest.raises(ValueError, match="positive integer"):
        run_polling("queue.sqlite3", None, poll_seconds=0, max_cycles=1)
