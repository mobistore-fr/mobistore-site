import pytest

from command_center.orchestrator import Mission, validate_mission


def test_sensitive_mission_is_blocked_without_approval():
    result = validate_mission(
        Mission("commercial", "publish_listing", "Publish a product listing")
    )
    assert result.status == "approval_required"


def test_low_risk_mission_is_validated_without_execution():
    result = validate_mission(
        Mission("research", "prepare_report", "Research suppliers")
    )
    assert result.status == "validated"
    assert "no external action was executed" in result.message


def test_unknown_agent_is_rejected():
    with pytest.raises(KeyError):
        validate_mission(Mission("unknown", "prepare_report", "Do work"))


@pytest.mark.parametrize(
    "mission",
    [
        Mission("", "prepare_report", "Objective"),
        Mission("research", "", "Objective"),
        Mission("research", "prepare_report", " "),
    ],
)
def test_empty_mission_fields_are_rejected(mission):
    with pytest.raises(ValueError):
        validate_mission(mission)


def test_non_mission_input_is_rejected():
    with pytest.raises(TypeError):
        validate_mission(None)
