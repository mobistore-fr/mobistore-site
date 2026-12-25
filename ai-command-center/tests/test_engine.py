import json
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


def test_engine_audits_completed_missions(tmp_path):
    log = tmp_path / "audit" / "events.jsonl"
    result = MissionEngine(audit_path=log).run(
        Mission("research", "prepare_report", "Check suppliers")
    )
    event = json.loads(log.read_text(encoding="utf-8").strip())
    assert result.status == "completed"
    assert event["action"] == "prepare_report"
    assert event["status"] == "completed"


def test_engine_audits_blocked_missions(tmp_path):
    log = tmp_path / "events.jsonl"
    result = MissionEngine(audit_path=log).run(
        Mission("commercial", "publish_listing", "Publish product")
    )
    event = json.loads(log.read_text(encoding="utf-8").strip())
    assert result.status == "approval_required"
    assert event["status"] == "approval_required"


def test_engine_contains_handler_exceptions(tmp_path):
    engine = MissionEngine(audit_path=tmp_path / "events.jsonl")
    engine.register_handler("prepare_report", lambda mission: 1 / 0)
    result = engine.run(Mission("research", "prepare_report", "Cause test failure"))
    assert result.status == "failed"
    assert "ZeroDivisionError" in result.message


def test_audit_timestamp_cannot_be_overridden_by_event(tmp_path):
    from datetime import datetime
    from command_center.audit import record_event

    log = tmp_path / "events.jsonl"
    record_event(log, {"action": "prepare_report", "timestamp": "forged"})
    event = json.loads(log.read_text(encoding="utf-8").strip())
    assert event["timestamp"] != "forged"
    # The generated timestamp must be parseable as an ISO-8601 datetime.
    datetime.fromisoformat(event["timestamp"])


@pytest.mark.parametrize("handler_result", [None, 42, "", "   "])
def test_engine_rejects_invalid_handler_results(tmp_path, handler_result):
    engine = MissionEngine(audit_path=tmp_path / "events.jsonl")
    engine.register_handler("prepare_report", lambda mission: handler_result)
    result = engine.run(Mission("research", "prepare_report", "Validate handler output"))
    assert result.status == "failed"
    assert "Handler failed:" in result.message


@pytest.mark.parametrize("action", ["", "  ", None, 12])
def test_engine_rejects_invalid_handler_action_names(action):
    with pytest.raises(ValueError, match="non-empty string"):
        MissionEngine().register_handler(action, lambda mission: "ok")


def test_engine_rejects_non_callable_handlers():
    with pytest.raises(TypeError, match="callable"):
        MissionEngine().register_handler("prepare_report", "not callable")


def test_engine_exposes_only_registered_action_names():
    engine = MissionEngine()
    assert engine.available_actions == ("prepare_report",)
    engine.register_handler("prepare_report", lambda mission: "ready")
    assert engine.available_actions == ("prepare_report",)
    assert isinstance(engine.available_actions, tuple)
