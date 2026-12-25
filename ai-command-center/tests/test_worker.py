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
