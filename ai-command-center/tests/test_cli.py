import json

from command_center.cli import build_status_payload, main
from command_center.coordinator import MissionCoordinator
from command_center.engine import MissionEngine
from command_center.orchestrator import Mission
from command_center.storage import MissionStore


def test_status_payload_reports_metrics_and_readiness(tmp_path):
    database = tmp_path / "status.sqlite3"
    coordinator = MissionCoordinator(MissionEngine(), MissionStore(database))
    coordinator.run(Mission("research", "prepare_report", "Prepare report"))
    coordinator.run(Mission("commercial", "publish_listing", "Publish listing"))

    payload = build_status_payload(str(database))

    assert payload["ready"] is True
    assert payload["metrics"] == {
        "total_runs": 2,
        "completed_runs": 1,
        "blocked_runs": 1,
        "failed_runs": 0,
        "pending_queue_items": 0,
        "running_queue_items": 0,
    }
    assert len(payload["recent_runs"]) == 2


def test_cli_prints_valid_json_and_accepts_database_path(tmp_path, capsys):
    database = tmp_path / "cli.sqlite3"

    exit_code = main(["--database", str(database)])

    output = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert output["ready"] is True
    assert output["metrics"]["total_runs"] == 0
