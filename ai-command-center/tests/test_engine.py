import pytest

from command_center.engine import MissionEngine
from command_center.orchestrator import Mission


def test_engine_runs_registered_safe_handler():
    result = MissionEngine().run(
        Mission("research", "prepare_report", "Compare supplier options")
    )
    assert result.status == "completed"
    assert "Compare supplier options" in result.message


def test_engine_does_not_run_sensitive_actions():
    result = MissionEngine().run(
        Mission("commercial", "publish_listing", "Publish product")
    )
    assert result.status == "approval_required"


def test_engine_rejects_sensitive_handler_registration():
    with pytest.raises(ValueError):
        MissionEngine().register_handler("make_purchase", lambda mission: "bought")
